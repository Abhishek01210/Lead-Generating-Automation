"""One durable shortlist per IST workday. No outbound prospect calls."""
from datetime import timedelta
import re, network, time
from urllib.parse import urlsplit
import integrations as api
import job_sources

def active(t):
    return 1<=t.weekday()<=4 and 465<=t.hour*60+t.minute<525

def shortlist(e,db):
    pool=db["leads"].values()
    allowed=set(db["settings"]["countries"])
    blocked=set(db["suppress"])|set(db["contacts"])
    used=set()
    def identities(l):
        host=(urlsplit(l.get("website") or "").hostname or "").lower().removeprefix("www.")
        return {s for s in (l.get("email","").lower(),l.get("business_id") or l["id"],host,e.identity(l)) if s}
    for l in pool:
        if l.get("recommended") or l.get("email_sent") or l.get("replied") or l["stage"] in ("Closed","Handoff","Sent","Check delivery"):
            used.update(identities(l))
    candidates=[]
    for l in pool:
        if l["stage"] not in ("Review","Approved") or l.get("held") or l["country"] not in allowed: continue
        email=l["email"].lower()
        if email in blocked or not e.web.EMAIL.fullmatch(email) or e.keys(l)&set(db["suppress"]): continue
        if email.split("@")[-1] in ("example.com","example.net","example.org") or email.endswith(".invalid"): continue
        if re.match(r"no[-_.]?reply@|donotreply@",email): continue
        candidates.append(l)
    picks=[]
    for l in sorted(candidates,key=lambda l:(l["score"],l["created"]),reverse=True):
        ids=identities(l)
        if used&ids: continue
        used.update(ids)
        picks.append(l)
        if len(picks)==5: break
    return picks

def business(l,i):
    location=", ".join(filter(None,(l["city"],l["region"],l["country"])))
    parts=[f"{i}. {l['name']} | Service fit {l['score']}/100",l["industry"]+" | "+location,l["email"],l.get("phone"),
           l["website"] or l.get("maps_link"),l["description"][:200],l["audit"][:240],
           l.get("fit_reason",""),"Offer: "+l["service"],"Subject: "+l["subject"],"\n"+l["draft"][:1200]]
    return "\n".join(filter(None,parts))[:3200]

def platforms(db,now):
    counts={}
    floor=(now-timedelta(days=30)).isoformat()
    for x in sorted(db["opportunities"].values(),key=lambda x:(x["created"][:10],x["score"],x["created"]),reverse=True):
        if not job_sources.free_route(x): continue
        if x["created"]<floor or x.get("recommended") or x["stage"] not in ("Draft","Job"): continue
        key=x["channel"].casefold()
        if counts.get(key,0)>=2: continue
        counts[key]=counts.get(key,0)+1
        yield x

def run(e,db):
    t=e.now()
    if not active(t) or db["settings"]["paused"]: return
    day=e.day()
    state=db.get("morning",{})
    if state.get("date")!=day:
        state=db["morning"]=dict(date=day,selected=False,sent=0,started=e.stamp(),items=[])
    if state.get("done"): return
    # A failed or interrupted collection resumes the saved pool instead of fetching another batch.
    if not state.get("collected"):
        state["collected"]=True
        e.save(db)
        seconds=(t.replace(hour=8,minute=25,second=0,microsecond=0)-t).total_seconds()
        if seconds>0:
            with network.budget(seconds):
                e.buyers.poll(db,e.stamp(),e.error)
                e.discover(db,scheduled=True,brief=True)
    elif not state["selected"] and t.hour*60+t.minute<505:
        with network.budget((t.replace(hour=8,minute=25,second=0,microsecond=0)-t).total_seconds()):
            e.discover(db,research_only=True,scheduled=True,brief=True)
    if not state["selected"]:
        pending=any(l["stage"]=="Research" and l["country"] in db["settings"]["countries"] for l in db["leads"].values())
        if not pending or e.now()>=t.replace(hour=8,minute=25,second=0,microsecond=0):
            picks=shortlist(e,db)
            state["items"]=[["leads",l["id"]] for l in picks]+[["opportunities",x["id"]] for x in platforms(db,e.now())]
            state.update(selected=True,businesses=len(picks))
            e.event(db,"Morning shortlist",f"{len(picks)} businesses, {len(state['items'])-len(picks)} platform results")
    e.save(db)
    if state["selected"]:
        while state["sent"]<len(state["items"]) and active(e.now()):
            n=state["sent"]
            kind,key=state["items"][n]
            item=db[kind][key]
            if not item.get("recommended") and item["stage"] not in ("Closed","Handoff","Sent","Check delivery"):
                body=business(item,n+1) if kind=="leads" else job_sources.alert(item)
                try:
                    if api.notify(db,body)!="Telegram": break
                except Exception as ex:
                    e.error(db,"Telegram pending",ex)
                    break
                item["recommended"]=day
            state["sent"]+=1
            e.save(db)
        if state["sent"]==len(state["items"]):
            state["delivered"]=True
    if e.now().hour>=8 and db.get("last_report")!=day:
        e.report(db)
    if db["alerts"] and active(e.now()): e.flush(db)
    state["done"]=bool(state.get("delivered") and db["last_report"]==day and not db["alerts"])
    e.save(db)
    try:
        api.sync(db)
        db["last_sync"]=time.time()
    except Exception as ex:
        state["done"]=False
        e.error(db,"Morning backup",ex)
    e.save(db)

