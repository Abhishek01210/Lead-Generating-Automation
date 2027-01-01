import os, re, json, time, uuid, random
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from integrations import env
import integrations as api
import fit
import discovery as web
import providers, buyers, morning, sys
from itertools import zip_longest
from countries import DEFAULT, MARKETS, normalize, location_zone, LOCAL_ZONES

IST=ZoneInfo("Asia/Kolkata")
def now(): return datetime.now(IST)
def stamp(): return now().isoformat(timespec="seconds")
def day(): return stamp()[:10]
def uid(): return uuid.uuid4().hex[:12]
def fresh():
    return dict(settings=dict(countries=DEFAULT.copy(),osm=True,wiki=False,
        batch=50,cap=100,psi=True,paused=False,auto=True,follow=True,pitch="AI calling, workflow automation, websites and custom software"),
        contacts={},schedule_version=3,conversation_version=1,regions={},country_results=[],leads={},history=[],events=[],reports=[],suppress=[],alerts=[],seen=[],last_run="",last_report="",poll=0,offsets={},opportunities={})

def load():
    fid=env("STATE_ID")
    if fid:
        db=api.google("GET",api.DRIVE+fid+"?alt=media").json()
    else:
        path=Path(env("LOCAL_STATE","outreach.json"))
        db=json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    return migrate(db)

def migrate(db):
    base=fresh()
    old=db.get("settings",{})
    current=base["settings"]
    if old and "countries" not in old:
        # Retain existing records, but never use the former single-city filter.
        db["legacy_location"]={k:old[k] for k in ("country","city","bbox","types","qid","timezone","feed") if k in old}
    current.update({k:v for k,v in old.items() if k in current})
    if not db.get("schedule_version"):
        if current["cap"]==10: current["cap"]=100
        current["psi"]=True
    if not db.get("conversation_version"): current.update(auto=True,follow=True)
    current["countries"]=normalize(current["countries"])
    current["batch"]=min(current["batch"],50)
    recorded={}
    for h in db.get("history",[]):
        l=db.get("leads",{}).get(h["lead"])
        if l and h["direction"]=="Out" and h["kind"]=="Initial" and h["channel"]!="sms":
            l.setdefault(h["channel"]+"_sent",h["time"])
        if l and h["direction"]=="Out" and h["kind"]=="Follow-up":
            recorded[h["lead"]]=recorded.get(h["lead"],0)+1
            l["follow_count"]=max(recorded[h["lead"]],l.get("follow_count",0))
            l["last_follow"]=h["time"]
    data=base|db|{"settings":current,"schedule_version":3}
    if api.morning_mode() and not data.get("morning_initialized"):
        current.update(osm=True,paused=False,batch=50)
        data["morning_initialized"]=True
        old_alerts={buyers.jobs_api.alert(x) for x in data["opportunities"].values() if buyers.jobs_api.free_route(x)}
        data["alerts"]=[a for a in data["alerts"] if a not in old_alerts and not a.startswith(("No contact |","Buyer lead |"))]
    for field in ("was_queued","sms_counts","extra_batches","sms_ready","approved_contacts"): data.pop(field,None)
    data["alerts"]=[a for a in data["alerts"] if not a.startswith(("Manual SMS","Check textbee"))]
    excluded={x["url"] for x in data["opportunities"].values() if not buyers.jobs_api.free_route(x)}
    if excluded:
        data["alerts"]=[a for a in data["alerts"] if not any(url in a for url in excluded)]
        if data.get("morning",{}).get("items"):
            m=data["morning"]
            n=m["sent"]
            m["items"]=m["items"][:n]+[pair for pair in m["items"][n:] if pair[0]!="opportunities" or data["opportunities"][pair[1]]["url"] not in excluded]
    for l in data["leads"].values():
        if l.get("name") and db.get("schedule_version",0)<3:
            code=market_code(l.get("country",""))
            source=l.get("source","")
            old_default=(code in LOCAL_ZONES and l.get("timezone")==MARKETS[code][1] and
                         source.startswith(("Apollo / ","http://www.wikidata.org/","https://www.wikidata.org/")))
            if old_default or not l.get("timezone") or (code!="IN" and l["timezone"]=="Asia/Kolkata"):
                l["timezone"]=location_zone(code,l.get("city"),l.get("region"))
        if l.get("draft"):
            legacy="Reply STOP to opt out." in l["draft"]
            l["draft"]=re.sub(r"""(?i)\breply\s+(?:with\s+)?["']?stop["']?(?: to opt out)?[.!]?""","",l["draft"]).strip()
            if legacy and l.get("stage")=="Review" and not l.get("replied") and not l.get("email_sent") and not l.get("sms_sent"):
                l.update(stage="Research",status_site="Pending")
        if l.get("name"): l["maps_link"]=providers.maps_link(l)
        if l.get("email_sent") and l["email"]: data["contacts"].setdefault(l["email"].lower(),"sent")
        if l.get("stage")=="Sending":
            addr=l["email"] if l.get("channel")=="email" else number(l["phone"],l["country"])
            if addr: data["contacts"].setdefault(addr,"sending")
            l["stage"]="Check delivery"
        if l.get("stage") in ("Manual SMS","SMS queued") or (l.get("channel") in ("sms","whatsapp") and l.get("stage")=="Approved"):
            l["stage"]="Review" if l.get("email") else "Archived"
        if l.get("channel") in ("sms","whatsapp"): l["channel"]="email" if l.get("email_sent") or l.get("stage")=="Review" else "Archived"
        for k in list(l):
            if k.startswith("sms_") and k!="sms_sent": l.pop(k)
        if l.get("name") and l.get("fit_version")!=2 and l.get("stage") in ("Review","Approved") and not l.get("email_sent"):
            revised=fit.render(l)
            if l.get("held") or l.get("custom_draft"):
                revised.pop("draft")
                revised.pop("subject")
            l.update(revised)
    return data


def save(db):
    data=json.dumps(db,ensure_ascii=False).encode()
    if env("STATE_ID"): api.upload(env("STATE_ID"),data,"application/json")
    else:
        path=Path(env("LOCAL_STATE","outreach.json"))
        path.with_suffix(".tmp").write_bytes(data)
        path.with_suffix(".tmp").replace(path)

def event(db,action,note="",lead=""):
    db["events"].append(dict(time=stamp(),action=action,note=note,lead=lead))

def error(db,action,e):
    status=getattr(getattr(e,"response",None),"status_code","")
    event(db,"Error",f"{action} / {type(e).__name__} {status}")

def keys(l):
    return {x for x in (l["email"].lower(),l["phone"],*l.get("emails",[]),*l.get("phones",[])) if x}

def clean_phone(p):
    digits=re.sub(r"\D","",str(p))
    return ("+" if str(p).strip().startswith("+") else "")+digits if 7<=len(digits)<=15 else ""

def number(value,country):
    raw=clean_phone(value)
    if not raw: return ""
    if raw.startswith("+"): return raw
    if raw.startswith("00"): return "+"+raw[2:]
    prefix=dict(US="1",CA="1",GB="44",CH="41",AU="61",DE="49",NL="31",IE="353",LU="352",
        FR="33",SG="65",AT="43",BE="32",FI="358",KW="965",BH="973",OM="968",AE="971",IN="91").get(country.upper())
    if not prefix: return raw
    if prefix=="1" and len(raw)==11 and raw.startswith("1"): return "+"+raw
    return "+"+prefix+raw.lstrip("0")

def identity(l):
    return re.sub(r"\W","",l["name"].lower())+"|"+l["city"].lower()+"|"+l["country"].lower()

def market_code(country):
    try: return normalize([country])[0]
    except ValueError: return country.strip().upper()

def add(db,row):
    fields="name industry city region country website email phone description address social timezone source".split()
    l={k:str(row.get(k) or "").strip()[:1000] for k in fields}
    if not l["name"]: return
    l["country"]=market_code(l["country"])
    emails=sorted(set(web.EMAIL.findall(l["email"].lower())))
    phones=sorted(set(filter(None,map(lambda v:number(v,l["country"]),re.split("[;,]",l["phone"])))))
    if l["website"] and "://" not in l["website"]: l["website"]="https://"+l["website"]
    l.update(id=uid(),created=stamp(),emails=emails,phones=phones,email=next(iter(emails),""),phone=next(iter(phones),""),
        stage="Research",timezone=l["timezone"] or location_zone(l["country"],l["city"],l["region"]),status_site="Pending",audit="",draft="",score=0,
        channel="email",permission="",thread="",followed=False,answered=False,service="",subject="",next_at=0)
    l["maps_link"]=providers.maps_link(l)
    if not emails: l["originally_missing_email"]=True
    matched=None
    for old in db["leads"].values():
        if old["country"] and l["country"] and old["country"].upper()!=l["country"].upper(): continue
        same_source=l["source"].startswith("https://www.openstreetmap.org/") and l["source"] in old["source"].split(" | ")
        if (same_source or keys(old)&keys(l) or (l["city"] and identity(old)==identity(l) and old.get("address")==l["address"]) or (l["website"] and l["website"].rstrip("/")==old["website"].rstrip("/"))):
            if old["stage"] in ("Closed","Handoff"): return
            if (old["stage"]=="Approved" and old["email"] and not old.get("email_sent")
                and not old["phone"] and emails==[old["email"]] and phones
                and not keys(l)&set(db["suppress"]) and not set(phones)&set(db["contacts"])):
                merge(old,[],phones)
                if l["source"] and l["source"] not in old["source"]: old["source"]+=" | "+l["source"]
                event(db,"Merged",l["name"],old["id"])
                return
            if complete(old) or old["stage"] in ("Sent","Sending","Check delivery","Approved"):
                matched=old
                continue
            merge(old,emails,phones)
            if not old.get("timezone") and l["timezone"]: old["timezone"]=l["timezone"]
            if not old["website"] and l["website"] and old["stage"] in ("Research","Review"):
                old.update(website=l["website"],stage="Research",status_site="Pending")
            if l["source"] and l["source"] not in old["source"]: old["source"]+=" | "+l["source"]
            event(db,"Merged",l["name"],old["id"])
            return
    if keys(l)&set(db["suppress"]): l["stage"]="Closed"
    used=set(db["contacts"])
    if matched:
        l["business_id"]=matched.get("business_id",matched["id"])
        used.update([matched["email"],matched["phone"]])
        l["existing_email"]=bool(matched.get("email_sent") or matched.get("existing_email"))
    if emails or phones:
        l["email"]=next((x for x in emails if x not in used),"")
        l["phone"]=next((x for x in phones if x not in used),"")
        if not l["phone"] and not l["email"]: return
        l["channel"]="email"
    elif matched: return
    db["leads"][l["id"]]=l
    event(db,"Found",l["name"],l["id"])
    return l

def merge(l,emails,phones):
    l["emails"]=sorted(set(l["emails"])|{e.lower() for e in emails if web.EMAIL.fullmatch(e)})
    l["phones"]=sorted(set(l["phones"])|set(filter(None,map(lambda x:number(x,l["country"]),phones))))
    l["email"]=l["email"] or next(iter(l["emails"]),"")
    l["phone"]=l["phone"] or next(iter(l["phones"]),"")

def draft(db,l,ai=True):
    copy=""
    if ai:
        try:
            facts=fit.assess(l)
            copy=api.proposal_ai(dict(business=l["name"],industry=l["industry"],service=facts["service"],
                observations=l["audit"][:600],plan=facts["base"],channel="email",profile=env("PROFILE_FACTS","")[:600]))
        except Exception as ex: error(db,"AI fallback",ex)
    l.update(fit.render(l,copy or ""),stage="Review")

def complete(l):
    return bool(l.get("email_sent") or (not l["email"] and l.get("sms_sent")))

def outstanding(db,l):
    return (not complete(l) and l["stage"] not in ("Closed","Handoff","Duplicate")
            and not keys(l)&set(db["suppress"]))

def eligible(db):
    for l in db["leads"].values():
        if l["stage"]!="Review" or l.get("held") or not outstanding(db,l) or l.get("replied"): continue
        if not l.get("draft") or not l.get("subject") or not web.EMAIL.fullmatch(l["email"]) or l["email"] in db["contacts"]: continue
        l.update(stage="Approved",channel="email")
        event(db,"Queued",l["email"],l["id"])

def discover(db,research_only=False,scheduled=False,brief=False):
    began=time.monotonic()
    s=db["settings"]
    codes=normalize(s["countries"])
    total=min(50,s["batch"])
    if not research_only:
        db["country_results"]=[]
        if s["osm"]:
            added=buyers.scan(db,max(0,total-15),stamp(),error,brief=True) if brief else buyers.scan(db,total,stamp(),error)
            total-=added
            event(db,"Buyer searches",str(added))
    results=db["country_results"]
    if s["osm"] and not research_only and total:
        # Keep a total research budget, sharing any remainder across successive runs.
        extra=db["offsets"].get("first_country",0)%len(codes)
        order=codes[extra:]+codes[:extra]
        db["offsets"]["first_country"]=(extra+total%len(codes))%len(codes)
        last_request=0
        started=time.monotonic()
        for i,code in enumerate(order):
            count=total//len(codes)+int(i<total%len(codes))
            if not count: break
            state=db["regions"].setdefault(code,{})
            if scheduled and (not active_day() or (i and time.monotonic()-started>=(160 if brief else 90))):
                db["offsets"]["first_country"]=(extra+i)%len(codes)
                break
            if len(state.get("queue",[]))<count*4:
                if last_request:
                    time.sleep(max(0,1.5-(time.monotonic()-last_request)))
                last_request=time.monotonic()
            rows,issue=web.country_batch(code,state,count,s["wiki"])
            extra_rows=providers.extra(db,code,count,day()[:7],error)
            if extra_rows:
                sources=[rows]+extra_rows
                k=state.get("visits",0)%len(sources)
                sources=sources[k:]+sources[:k]
                mixed=[r for group in zip_longest(*sources) for r in group if r]
                rows=mixed[:count]
                state["queue"]=(mixed[count:]+state["queue"])[:200]
            added=0
            for row in rows[:count]:
                if row.get("country")!=code: continue
                if add(db,row): added+=1
            results.append(dict(code=code,new=added,checked=len(rows),issue=issue,time=stamp()))
            event(db,"Country search",f"{code} / {added} new from {len(rows)} checked")
            if issue: event(db,"Error",code+" / "+issue)
            if (i+1)%4==0: save(db)
        # Use reserves from other selected countries when a search returns too few.
        remaining=total-sum(r["new"] for r in results)
        while remaining>0 and len(results)==len(order) and any(db["regions"][r["code"]].get("queue") for r in results):
            for result in results:
                queue=db["regions"][result["code"]].setdefault("queue",[])
                if not queue or not remaining: continue
                row=queue.pop(0)
                result["checked"]+=1
                if row.get("country")==result["code"] and add(db,row):
                    result["new"]+=1
                    remaining-=1
    save(db)
    pending=[l for l in db["leads"].values() if l["stage"]=="Research"]
    pending.sort(key=lambda l:(l["country"] not in codes,not bool(l.get("email")),not bool(l.get("website"))))
    web.allowed.cache_clear()
    research_start=time.monotonic()
    for i,l in enumerate(pending[:s["batch"]]):
        if brief:
            if time.monotonic()-began>=380 or now().hour*60+now().minute>=505: break
        elif scheduled and i and time.monotonic()-research_start>=50: break
        if scheduled and not active_day(): break
        try:
            out=web.audit(l,s["psi"])
            if out: merge(l,*out)
        except Exception as e:
            l.update(status_site="Unverified",audit="Could not inspect website")
            error(db,"Audit "+l["id"],e)
        try: merge(l,providers.hunter(db,l,day()[:7]),[])
        except Exception as ex: error(db,"Hunter",ex)
        if keys(l)&set(db["suppress"]): l["stage"]="Closed"
        else:
            l["email"]=next((x for x in l["emails"] if x not in db["contacts"]),"")
            l["phone"]=next((x for x in l["phones"] if x not in db["contacts"]),"")
            if not l["email"] and not l["phone"] and (l["emails"] or l["phones"]):
                l["stage"]="Duplicate"
                continue
            l["channel"]="email"
            draft(db,l)
        event(db,"Audited" if l["status_site"]=="Checked" else "Reviewed",l["status_site"],l["id"])
        if i%5==0: save(db)
    eligible(db)
    for item in db["leads"].values():
        if not brief and item["stage"]=="Review" and not item["email"] and not item["phone"] and not item.get("notified_link"):
            item["notified_link"]=api.reference(item)
            db["alerts"].append("No contact | "+item["name"]+"\n"+item["notified_link"])
    if not research_only:
        db["last_run"]=day()
        db["searched_at"]=time.time()
        event(db,"Discovery complete")

def classify(text):
    t=re.split(r"\n(?:On .+wrote:|>|From:|-----Original Message)",text,flags=re.I)[0].strip().lower().replace("’","'")
    if re.search(r"\b(stop|unsubscribe|remove me|do not contact|don't (?:email|contact)|opt out|not interested|no thanks|no thank you|not a fit|no need|no longer interested)\b",t) or t.rstrip(".! ")=="no": return "Declined"
    if re.search(r"out of (the )?office|automatic reply|on vacation",t): return "Away"
    if re.search(r"\b(no|not) (thanks|interested|for us)|please don't|don't need|do not need|leave me alone|no more emails",t): return "Declined"
    if re.search(r"cheaper option|smaller scope|less expensive option|more affordable option",t) and "?" in t: return "Alternative"
    if re.search(r"not now|too expensive|no budget|not sure|maybe later|can't afford|already have",t): return "Objection"
    if re.search(r"\b(price|prices|pricing|quote|cost|how much|interested|demo|schedule|meeting|call me|sounds good|yes|proposal|send details|let's talk|portfolio)\b",t): return "Positive"
    if re.search(r"(how does (it|this) work|what do you mean|what does (it|this) do)\?",t): return "Question"
    return "Review"

def close(db,l):
    db["suppress"]=sorted(set(db["suppress"])|keys(l))
    for other in db["leads"].values():
        if other is l or keys(l)&keys(other): other["stage"]="Closed"

def history(db,l,direction,body,kind):
    db["history"].append(dict(time=stamp(),lead=l["id"],channel=l["channel"],direction=direction,kind=kind,body=body))

def receive(db,l,body,mid,ref="",auto=False):
    if mid in db["seen"]: return
    db["seen"].append(mid)
    kind="Away" if auto else classify(body)
    history(db,l,"In",body,kind)
    l.update(ref=ref,reply=body,replied=True)
    if kind=="Declined": close(db,l)
    elif l["stage"] not in ("Closed","Handoff"):
        l["stage"]={"Positive":"Handoff","Question":"Question","Alternative":"Alternative","Away":"Away"}.get(kind,"Needs review")
        if kind in ("Question","Alternative") and l["answered"]: l["stage"]="Needs review"
    event(db,"Reply",kind,l["id"])
    rows=[m for m in db["history"] if m["lead"]==l["id"]]
    summary="\n".join(f"• {m['direction']} ({m['kind']}) — {' '.join(m['body'].split())[:180]}" for m in rows)
    sent="\n".join(m["body"] for m in rows if m["direction"]=="Out")
    db["alerts"].append(f"{kind} | {l['name']}\n• {l['email']} {l['phone']}\n• {l['industry']} {l['description']}\n• {l['website']} {l['audit']}\n• Offer: {l['service']}\n• Status: {l['stage']}\n{summary}\nSent:\n{sent}\nExact reply:\n{body}\n{env('DASHBOARD_URL','')}#lead/{l['id']}")

def poll(db):
    threads={l["thread"]:l for l in db["leads"].values() if l["thread"]}
    if not threads: return
    ts=int(time.time())
    for x in reversed(list(api.inbox(db["poll"] or ts-7*86400))):
        l=threads.get(x["threadId"])
        if l and x["id"] not in db["seen"]:
            sender,body,ref,auto=api.read_mail(x["id"])
            if sender==l["email"]:
                l["channel"]="email"
                receive(db,l,body,x["id"],ref,auto)
            elif "mailer-daemon" in sender or "postmaster" in sender:
                l.pop("email_sent",None)
                l.update(stage="Check delivery",permission="")
                db["seen"].append(x["id"])
                event(db,"Bounce",sender,l["id"])
    db["poll"]=ts-300

def session_start(t):
    t=t.astimezone(IST)
    if not 1<=t.weekday()<=4: return None
    start=t.replace(hour=17,minute=30,second=0,microsecond=0)
    if t<start: start-=timedelta(days=1)
    return start if t<start+timedelta(hours=15) else None

def email_session(db):
    if not api.email_enabled(): return None
    t=now()
    start=session_start(t)
    if start is None: return None
    key=start.date().isoformat()
    plan=db.get("email_session",{})
    if plan.get("start")==key and 5<=plan.get("target",0)<=10: return plan
    # Include sends from an older installation upgraded during this session.
    previous=[datetime.fromisoformat(ev["time"]).timestamp() for ev in db["events"]
              if ev["action"]=="Sent" and ev["note"]=="email" and start.isoformat(timespec="seconds")<=ev["time"]<=t.isoformat(timespec="seconds")]
    target=random.randint(5,10)
    gap=max(300,54000/target)
    plan=dict(start=key,target=target,gap=gap,used=len(previous),sent=len(previous),
              due=max(previous)+gap if previous else start.timestamp())
    if db.get("email_session",{}).get("start")==key:
        old=db["email_session"]
        for k in ("sent","used","due"): plan[k]=max(plan[k],old.get(k,0))
    db["email_session"]=plan
    return plan

def email_ready(db):
    plan=email_session(db)
    return bool(plan and plan["used"]<plan["target"] and now().timestamp()>=plan["due"])

def reserve_email(db):
    if not email_ready(db): return False
    plan=db["email_session"]
    plan["used"]+=1
    plan["due"]=now().timestamp()+plan["gap"]
    return True

def email_result(db,success):
    plan=db["email_session"]
    if success: plan["sent"]+=1
    # Even a slow response or a provider retry must not compress the gap.
    plan["due"]=max(plan["due"],now().timestamp()+300)

def send(db,l,kind,body):
    if not window(l,l["channel"]) or kind!="Initial" or env("LIVE_SEND")!="YES" or db["settings"]["paused"] or keys(l)&set(db["suppress"]): return False
    channel=l["channel"]
    dest=l["email"].lower()
    if channel!="email" or not web.EMAIL.fullmatch(dest) or dest in db["contacts"] or l.get("email_sent"): return False
    if dest.split("@")[-1] in ("example.org","example.com","example.net") or not reserve_email(db): return False
    db["contacts"][dest]="sending"
    l["stage"]="Sending"
    save(db)
    try:
        if channel=="email":
            l["thread"]=api.gmail_send(dest,l["subject"],body,l["thread"],l.get("ref",""))["threadId"]
            email_result(db,True)
            l["email_sent"]=stamp()
            db["contacts"][dest]="sent"
            l["stage"]="Sent"
    except Exception as ex:
        email_result(db,False)
        l["stage"]="Check delivery"
        error(db,"Send "+l["id"],ex)
        save(db)
        return False
    l["sent_at"]=time.time()
    history(db,l,"Out",body,kind)
    event(db,"Sent",channel,l["id"])
    save(db)
    return True

def conversation(db,l):
    if keys(l)&set(db["suppress"]): return
    if l.get("channel")!="email" or not l.get("thread"): return
    if l["stage"] in ("Question","Alternative") and db["settings"]["auto"] and not l["answered"]:
        if l["stage"]=="Alternative":
            text="We could start with one essential feature and leave the rest for later. Pricing starts at $50 depending on scope. Which feature matters most?"
        elif l["service"]=="Website development":
            text="Customers could request a booking or quote on your website. You would receive their details by email. Would a sample layout help?"
        else:
            text="For example, a new enquiry could create a task, assign it to your team and schedule a reminder. Would a short example help?"
        return "Answer",l["channel"],text
    if l["stage"]!="Sent" or l.get("follow_count",int(l["followed"]))>=3 or l["answered"] or not db["settings"]["follow"]: return
    if l.get("replied") or "reply" in l: return
    channel="email"
    sent=l.get(channel+"_sent")
    if not sent: return
    last=l.get("last_follow") or sent
    due=datetime.fromisoformat(last)+timedelta(days=7)
    if now()<due: return
    messages=["Would a short example of "+l["service"].lower()[:32]+" help you decide if this is useful?",
              "Would it help to start with one small feature? I can outline a first step and a rough cost.",
              "One last check: would you like a brief outline, or should I leave it here?"]
    return "Follow-up",channel,messages[l.get("follow_count",int(l["followed"]))]+" Abhishek"

def send_conversation(db,l,job):
    kind,channel,body=job
    if channel!="email" or not l.get("thread") or not reserve_email(db): return False
    # Reserve before calling the provider so a timeout cannot duplicate a send.
    if kind=="Answer": l["answered"]=True
    else:
        l["follow_count"]=l.get("follow_count",int(l["followed"]))+1
        l["followed"]=True
        l["last_follow"]=stamp()
    l["channel"]=channel
    db["next_slot"]=time.time()+120
    save(db)
    try:
        if channel=="email":
            api.gmail_send(l["email"],l["subject"],body,l["thread"],l.get("ref",""))
            email_result(db,True)
        l["stage"]="Sent"
        history(db,l,"Out",body,kind)
        event(db,"Sent",channel,l["id"])
    except Exception as ex:
        l["stage"]="Check delivery"
        if channel=="email": email_result(db,False)
        error(db,kind+" "+l["id"],ex)
    db["next_slot"]=time.time()+120
    save(db)
    return True

def active_day():
    return 1<=now().weekday()<=4

def window(l,channel):
    t=now()
    try: local=t.astimezone(ZoneInfo(l.get("timezone","")))
    except (KeyError,TypeError,ValueError): return False
    if not 1<=t.weekday()<=4 or not 1<=local.weekday()<=4: return False
    return (7<=local.hour<9 or 18<=local.hour<20) if channel=="email" else False

def available(db):
    return db["settings"]["cap"]-sum(ev["time"][:10]==day() and ev["action"]=="Sent" for ev in db["events"])

def queued(l):
    return l["stage"]=="Approved" and bool(l.get("email"))

def email_parked(db,l):
    return not api.email_enabled() and queued(l)

def pending_reason(db,l):
    """Only initial outreach holds up discovery. Future follow-ups run independently."""
    stage=l["stage"]
    if stage in ("Closed","Handoff","Duplicate") or l.get("replied") or keys(l)&set(db["suppress"]): return ""
    if stage=="Research": return "Research pending"
    if stage in ("Check delivery","Sending"): return stage
    if not l.get("email"): return ""
    if email_parked(db,l): return ""
    if not queued(l) and (stage!="Review" or complete(l) or not (l["email"] or l["phone"])): return ""
    if not l.get("timezone"): return "Recipient time zone needed"
    if stage=="Review": return "On hold" if l.get("held") else "Review email"
    return "Queued for first contact"

def waiting(db):
    return any(pending_reason(db,l) for l in db["leads"].values())

def dispatch(db):
    if not active_day() or time.time()<db.get("next_slot",0) or env("LIVE_SEND")!="YES" or db["settings"]["paused"]: return
    if available(db)<=0: return
    mail_open=email_ready(db)
    for l in sorted(db["leads"].values(),key=lambda x:x["stage"]=="Sent"):
        job=conversation(db,l)
        if job and (job[1]!="email" or mail_open) and window(l,job[1]) and send_conversation(db,l,job): return
    if not mail_open: return
    for l in sorted(db["leads"].values(),key=lambda l:-l["score"]):
        if not queued(l) or keys(l)&set(db["suppress"]): continue
        if l.get("email_sent") or l["email"] in db["contacts"]:
            l["stage"]="Sent" if complete(l) else "Duplicate"
            continue
        if not window(l,"email"): continue
        l["channel"]="email"
        db["next_slot"]=time.time()+120
        if send(db,l,"Initial",l["draft"]) or l["stage"]=="Check delivery":
            db["next_slot"]=time.time()+120
            save(db)
            return
        l["stage"]="Review"
        l["held"]=True
        db["next_slot"]=0

def report(db):
    start=db.get("report_cursor") or (now()-timedelta(hours=24)).isoformat(timespec="seconds")
    events=[x for x in db["events"] if x["time"]>=start]
    leads=[x for x in db["leads"].values() if x["created"]>=start]
    db["report_cursor"]=stamp()
    row=dict(date=day(),unique=len(leads),emails=sum(len(x["emails"]) for x in leads),phones=sum(len(x["phones"]) for x in leads))
    for action in ("Merged","Audited","Reviewed","Sent","Reply","Bounce","Error"):
        row[action]=sum(e["action"]==action for e in events)
    for k in ("email","social","Positive","Declined","Question","Alternative","Objection","Away","Review"):
        row[k]=sum(e["note"]==k and e["action"] in ("Sent","Reply") for e in events)
    row["pending"]=sum(bool(queued(l)) or l["stage"] in ("Review","Needs review","Research") for l in db["leads"].values())
    plan=db.get("email_session") if api.email_enabled() else None
    if plan:
        row.update(session_start=plan["start"],session_target=plan["target"],session_sent=plan["sent"])
    row["opportunities"]=sum(x["created"]>=start for x in db["opportunities"].values())
    db["reports"].append(row)
    db["alerts"].insert(0,"Daily report • 8 AM IST\n"+"\n".join(f"• {k} — {v}" for k,v in row.items()))
    db["last_report"]=day()

def flush(db):
    while db["alerts"]:
        try: channel=api.notify(db,db["alerts"][0])
        except Exception as e:
            error(db,"Alert pending",e)
            break
        if channel=="Dashboard": break
        db["alerts"].pop(0)
        event(db,"Alert",channel)
        save(db)

def run(db,action):
    scheduled=action=="tick"
    if not active_day() and action!="sync": return
    if scheduled and api.morning_mode():
        return morning.run(sys.modules[__name__],db)
    active=not db["settings"]["paused"]
    if action in ("tick","send"): email_session(db)
    if action in ("tick","poll","send","discover") and waiting(db):
        db["empty_search_retry"]=0
        db["batch_in_progress"]=True
    if action in ("tick","poll","send"):
        if scheduled or action=="poll":
            buyers.poll(db,stamp(),error)
        if active and scheduled and active_day() and available(db)>0:
            buyers.deliver(db,stamp(),save,error)
        try: poll(db)
        except Exception as ex:
            error(db,"Inbox unavailable",ex)
            if api.email_enabled(): active=False
        eligible(db)
        save(db)
        flush(db)
    if action=="report" or (scheduled and now().hour>=8 and db["last_report"]!=day()):
        report(db)
        save(db)
        flush(db)
    if active and action in ("tick","send"):
        dispatch(db)
        save(db)
        flush(db)
    manual_search=action=="discover"
    if active_day() and (manual_search or (active and action in ("tick","send"))):
        research=any(l["stage"]=="Research" for l in db["leads"].values())
        if research and (scheduled or manual_search):
            discover(db,research_only=True,scheduled=scheduled)
        elif not waiting(db) and db["settings"]["osm"]:
            # A newly emptied queue always takes precedence over the empty-result backoff.
            retry_at=db.get("empty_search_retry",0)
            if manual_search or db.get("batch_in_progress") or (available(db)>0 and time.time()>=retry_at):
                discover(db,scheduled=not manual_search,brief=True) if api.morning_mode() else discover(db,scheduled=not manual_search)
                db["batch_in_progress"]=waiting(db)
                db["empty_search_retry"]=0 if db["batch_in_progress"] else time.time()+3600
        elif manual_search:
            event(db,"Discovery deferred","Finish current outreach first")
        if waiting(db): db["empty_search_retry"]=0
        flush(db)
    save(db)
    if action in ("sync","discover","report") or scheduled and int(time.time()//600)!=int(db.get("last_sync",0)//600):
        try:
            if not env("XLSX_ID"): Path("Outreach.xlsx").write_bytes(api.excel(db))
            api.sync(db)
            db["last_sync"]=time.time()
            event(db,"Backup complete")
        except Exception as ex: error(db,"Backup",ex)
        save(db)
