"""Buyer searches, evidence-based drafts and opt-in social connectors."""
import os, re, time, hashlib
from datetime import datetime
from urllib.parse import quote_plus, urlsplit, parse_qs
from bs4 import BeautifulSoup
import network, discovery, job_sources as jobs_api
from itertools import zip_longest
from countries import NAMES
env=os.getenv
SERVICES={
 "AI calling":(r"voice (?:bot|agent|ai)|ai (?:phone|reception|call|voice)|vapi|retell|missed calls|phone bot|answer calls|call handling","set up a voice agent to answer enquiries and book appointments","What happens when a caller needs a person?"),
 "Workflow automation":(r"automat\w*|zapier|make\.com|n8n|manual (?:entry|work)|copy.past\w*|data entry|crm sync|lead follow.up|repetitive tasks","connect your tools and automate one repetitive step first","Which two tools do you use today?"),
 "AI assistants":(r"chat.?bot|ai (?:assistant|agent)|rag\b|llm|knowledge base|customer support bot","build a chatbot that answers from your own documents and escalates uncertain questions","What should it use as its source of truth?"),
 "Website development":(r"web ?site|web design|wordpress|shopify|landing page|wix|webflow|squarespace|e.?commerce|online store|web dev|site redesign|booking page|booking system|redesign|site builder","build a mobile-friendly page that turns visitors into enquiries","Do you have an existing site I could look at?"),
 "Software and code":(r"python|software|developer|programmer|coder|api\b|integration|dashboard|web app|mobile app|custom app|saas|mvp\b|script|backend|frontend|full.stack|react\b|bug fix|debug|database|portal|testing|qa engineer","deliver a working first feature and test it with your actual workflow","Which feature would you want working first?"),
 "Agency partnership":(r"white.label|subcontract|overflow|delivery partner|development partner|agency partner|partner program|partner with us|outsourc\w*","handle overflow development under your agency brand, starting with one small milestone","What work is waiting in your backlog?")
}
NEED=r"\b(need(?:ed|ing|s)?|looking for|in search of|looking to|seeking|become a partner|partner with us|accepting proposals|looking to outsource|looking to commission|commissioning|recruiting|requesting|can anyone|required|struggling with|any suggestions|who builds|is there a|searching|looking to pay|recommendations for|trying to find|building a team|need help with|hiring|hire|wanted|recommend\w*|searching for|anyone (?:know|able|can|here)|who can|can (?:someone|anybody|you)|help (?:us|me|with)|struggl\w*|tired of|want(?:ing)? (?:a|to)|quote|budget|proposal|rfp|contractor|freelancer required|paid gig|paying|partner with|how much|request for|outsourc\w*|busco|necesito|cherche|recherche|suche|gesucht|gezocht)\b"
SELLER=r"\b(for hire|looking for (?:work|clients|a job|opportunities)|hire me|offering my|available for (?:work|hire)|we offer|i offer|my services|we build|i build|course|tutorial|position filled|no longer looking|closed to applications)\b"
TERMS=["website","AI receptionist","Python developer","workflow automation","n8n","software developer","voice agent","chatbot","CRM integration","white label developer","web design","Zapier","mobile app","AI agent","WordPress","MVP","Shopify","API integration","booking system","dashboard","custom software","RAG chatbot","QA engineer"]
PREFIX=["looking for","need","hiring","seeking","can someone build","recommend","budget for","help with","developer wanted","outsource"]
def query(db):
    n=db.get("buyer_cursor",0)
    term=TERMS[n%len(TERMS)]
    return PREFIX[(n//len(TERMS))%len(PREFIX)]+" "+term
def links(db):
    q=quote_plus(query(db))
    return {"Reddit":"https://www.reddit.com/search/?sort=new&q="+q,
            "Facebook Groups":"https://www.facebook.com/search/groups/?q="+q,
            "Agency partners":"https://www.google.com/search?q="+quote_plus('agency "white label" "partner" '+TERMS[db.get("buyer_cursor",0)%len(TERMS)])}
def analyze(text):
    t=" ".join(text.lower().split())
    if re.search(SELLER,t): return
    if not re.search(NEED,t) and not re.search(r"partner program|agency partnership|subcontractors welcome|accepting partners|request for proposals",t): return
    topics=[k for k,(pattern,*_) in SERVICES.items() if re.search(pattern,t)]
    if not topics: return
    if "Agency partnership" in topics: topics.insert(0,topics.pop(topics.index("Agency partnership")))
    budget=re.search(r"(?:[$£€₹]|usd |eur |gbp )\s*[\d,.]+[kK]?",text,re.I)
    score=50+15*bool(budget)+15*bool(re.search(r"urgent|asap|this week|deadline|immediately",t))+10*(len(topics)>1)+10*bool(re.search("hiring|paid|quote|proposal",t))
    return topics[0],score,budget[0] if budget else ""
def clean(link):
    if not link or len(link)>2000: return ""
    try:
        u=urlsplit(link)
        if u.scheme!="https" or not u.hostname or u.username or any(c.isspace() for c in link): return ""
        if u.hostname in ("www.google.com","google.com") and u.path=="/url":
            return clean(parse_qs(u.query).get("url",[""])[0])
        return link.split("#")[0]
    except ValueError: return ""
def match(row):
    title=row.get("name") or ""
    text=row.get("description") or ""
    if not row.get("job"):
        result=analyze(title+" "+text)
        if result: return result
    if row.get("job") or (jobs_api.ROLE.search(title) and re.search(r"\b(hiring|opening|vacancy|contract|remote|job|internship|freelance)\b",title,re.I) and not re.search(SELLER,title,re.I)):
        return ("Job opening",75+10*bool(re.search("python|automation|backend|ai ",title,re.I)),"")
    return None

def record(db,row,stamp,notify=True):
    if not jobs_api.free_route(row): return
    url=clean(row.get("source"))
    if not url or not jobs_api.recent(row.get("published")): return
    if not row.get("native") and not row.get("job"):
        u=urlsplit(url)
        if u.hostname in ("www.reddit.com","reddit.com","old.reddit.com"):
            url="https://www.reddit.com"+u.path
        elif "utm_" in u.query: url=url.split("?")[0]
    title=" ".join((row.get("name") or "").split())[:200]
    text=" ".join((row.get("description") or "").split())[:1600]
    result=match(row)
    if not result: return
    k=hashlib.sha256(url.rstrip("/").encode()).hexdigest()[:20]
    pool=db.setdefault("opportunities",{})
    if k in pool:
        if row.get("native")=="reddit" and pool[k]["stage"]=="Draft" and not pool[k].get("native"):
            pool[k].update({f:row[f] for f in ("native","parent","author","community","received","channel")})
            pool[k].update(title=title,description=text,draft="Automated response from Abhishek. "+pool[k]["draft"])
        return
    topic,score,budget=result
    host=urlsplit(url).hostname
    channel=row.get("channel") or host
    _,offer,question=SERVICES.get(topic,SERVICES["Software and code"])
    draft=f"Hi, I can {offer}. Projects start at $50 depending on scope. {question} - Abhishek"
    details=title+" "+text
    for phrase,idea in (
        (r"missed calls|after.hours","capture missed calls and send your team a callback summary"),
        (r"appointment|booking","connect appointment requests to your calendar and confirm bookings"),
        (r"shopify|online store","build a mobile product page and test the checkout flow"),
        (r"crm|hubspot","send each new enquiry to your CRM with a follow-up task"),
        (r"invoice","turn invoice details into draft records for review"),
        (r"n8n","build and test the first n8n workflow with error alerts"),
        (r"spreadsheet|google sheets","sync new records into a sheet and flag duplicate entries"),
        (r"wordpress","improve the WordPress enquiry flow and test it on mobile")):
        if re.search(phrase,details,re.I) and topic!="Agency partnership":
            draft=draft.replace(offer,idea)
            break
    if row.get("native")=="reddit": draft="Automated response from Abhishek. "+draft
    item=dict(id=k,created=stamp,title=title,description=text,url=url,channel=channel,topic=topic,score=score,budget=budget,
              draft=draft,stage="Draft",history=[],seen=[],answered=False)
    for field in ("native","parent","author","community","received","recipient","thread"):
        if row.get(field): item[field]=row[field]
    item["details"]=row.get("details","")
    if row.get("job") or (topic=="Job opening" and not row.get("native")):
        item.update(stage="Job",draft="")
    pool[k]=item
    if notify: db["alerts"].append(jobs_api.alert(item))
    return item

_cached=""
_expiry=0
def reddit_access():
    global _cached,_expiry
    if not env("REDDIT_REFRESH_TOKEN"): return os.environ["REDDIT_TOKEN"]
    if _cached and time.time()<_expiry: return _cached
    r=network.post("https://www.reddit.com/api/v1/access_token",auth=(os.environ["REDDIT_CLIENT_ID"],os.environ["REDDIT_CLIENT_SECRET"]),
                   headers={"User-Agent":os.environ["REDDIT_AGENT"]},data={"grant_type":"refresh_token","refresh_token":env("REDDIT_REFRESH_TOKEN")},timeout=15)
    r.raise_for_status()
    token=r.json()
    _cached=token["access_token"]
    _expiry=time.time()+int(token["expires_in"])-120
    return _cached
def reddit(method,path,**kwargs):
    headers={"Authorization":"Bearer "+reddit_access(),"User-Agent":os.environ["REDDIT_AGENT"]}
    r=network.request(method,"https://oauth.reddit.com/"+path,headers=headers,timeout=15,**kwargs)
    r.raise_for_status()
    return r.json()
def reddit_rows(term):
    data=reddit("GET","search",params={"q":term,"sort":"new","t":"week","limit":25,"type":"link","raw_json":1})
    for hit in data["data"]["children"]:
        x=hit["data"]
        if x.get("locked") or x.get("archived") or x.get("over_18") or x.get("author") in (None,"[deleted]"): continue
        body=x.get("selftext","")
        yield dict(name=x["title"],description=body,source="https://www.reddit.com"+x["permalink"],channel="Reddit",
                   native="reddit",author=x["author"],parent=x["name"],community=x["subreddit"].lower(),received=x["created_utc"])
def brave(q,channel):
    r=network.get("https://api.search.brave.com/res/v1/web/search",headers={"X-Subscription-Token":env("BRAVE_KEY")},
                  params={"q":q,"count":10,"freshness":"pm","text_decorations":0},timeout=15)
    r.raise_for_status()
    for x in r.json().get("web",{}).get("results",[]):
        yield dict(name=x["title"],description=x.get("description",""),source=x["url"],channel=channel)
def hn(term):
    r=network.get("https://hn.algolia.com/api/v1/search_by_date",params={"query":term,"hitsPerPage":30,"numericFilters":"created_at_i>"+str(int(time.time())-30*86400)},timeout=12)
    r.raise_for_status()
    for x in r.json()["hits"]:
        body=BeautifulSoup(x.get("comment_text") or x.get("story_text") or "","html.parser").get_text(" ",strip=True)
        yield dict(name=x.get("title") or body[:140],description=body,source="https://news.ycombinator.com/item?id="+x["objectID"],channel="Hacker News")
def hiring(n):
    posts=network.get("https://hn.algolia.com/api/v1/search_by_date",params={"tags":"story,author_whoishiring","hitsPerPage":10},timeout=12)
    posts.raise_for_status()
    for post in posts.json()["hits"]:
        title=(post.get("title") or "").lower()
        if ("seeking freelancer" if n%2 else "who is hiring") not in title: continue
        if not jobs_api.recent(post.get("created_at_i")): continue
        r=network.get("https://hn.algolia.com/api/v1/search_by_date",params={"tags":"comment,story_"+post["objectID"],"hitsPerPage":100},timeout=12)
        r.raise_for_status()
        for item in r.json()["hits"]:
            if str(item.get("parent_id"))!=post["objectID"]: continue
            text=BeautifulSoup(item.get("comment_text") or "","html.parser").get_text(" ",strip=True)
            if re.match(r"seeking work|looking for (?:a )?job",text,re.I) or not jobs_api.ROLE.search(text[:1000]): continue
            if n%2 and not re.search("seeking freelancer|hiring|looking for",text,re.I): continue
            yield dict(name=text[:150],description=text,source="https://news.ycombinator.com/item?id="+item["objectID"],channel="Hacker News",job=True,details=jobs_api.ROLE.search(text[:1000])[0])
        break

def scan(db,limit,stamp,error,brief=False):
    if limit<=0: return 0
    n=db.get("buyer_cursor",0)
    term=TERMS[n%len(TERMS)]
    phrase=query(db)
    db["buyer_cursor"]=n+1
    jobs=[]
    if env("HN_ENABLED","YES")=="YES":
        jobs.append(("Hacker News",hn(term)))
        jobs.append(("Hacker News hiring",hiring(n)))
    jobs.extend(jobs_api.boards(db))
    for url in env("BUYER_FEEDS","").split("|")[:6]:
        if url.startswith("https://"): jobs.append(("Feed",discovery.feed(url)))
    if env("REDDIT_TOKEN") or env("REDDIT_REFRESH_TOKEN"): jobs.extend([("Reddit",reddit_rows(phrase)),("Reddit hiring",reddit_rows('("hiring" OR "paid" OR "seeking") AND ("Python" OR "automation" OR "web developer" OR "AI agent" OR "backend")'))])
    if env("BRAVE_KEY"):
        month=stamp[:7]
        usage=db.setdefault("web_queries",{})
        country=NAMES[db["settings"]["countries"][n%len(db["settings"]["countries"])]]
        searches=[("Facebook Groups","site:facebook.com/groups/ "+phrase),
                  ("Reddit","site:reddit.com/r/ "+phrase),("Agency partnerships",'agency ("white label" OR "outsourcing" OR "delivery partner") '+term)]
        extra=[("Wellfound","wellfound.com/jobs/"),("YC Jobs","ycombinator.com/companies/"),("n8n Community","community.n8n.io/t/"),("Make Community","community.make.com/t/"),("Zapier Community","community.zapier.com/"),("Indie Hackers","indiehackers.com/post/"),("Webflow Forum","discourse.webflow.com/t/"),("WordPress Jobs","jobs.wordpress.net/job/"),("Bubble Forum","forum.bubble.io/t/"),("Shopify Community","community.shopify.com/")]
        start=n*2%len(extra)
        for name,site in (extra if brief else (extra+extra)[start:start+2]):
            searches.append((name,"site:"+site+" hiring "+term))
        for label,q in searches[n%len(searches):]+searches[:n%len(searches)]:
            if usage.get(month,0)>=int(env("BRAVE_CALLS") or "0"): break
            usage[month]=usage.get(month,0)+1
            jobs.append((label,brave(q+" "+country,label)))
    groups=[]
    started=time.monotonic()
    for label,job in jobs:
        if brief and time.monotonic()-started>140: break
        rows=[]
        try:
            for x in job:
                result=match(x)
                if result: rows.append((result[1],x))
        except Exception as ex: error(db,label+" buyer search",ex)
        if rows: groups.append(sorted(rows,key=lambda v:-v[0]))
    count=0
    counts={}
    for group in zip_longest(*groups):
        for pair in group:
            if count>=limit: return count
            if not pair: continue
            label=pair[1].get("channel") or urlsplit(pair[1].get("source","")).hostname
            if brief and counts.get(label,0)>=2: continue
            if record(db,pair[1],stamp,notify=not brief):
                counts[label]=counts.get(label,0)+1
                count+=1
    return count


def response(db,x,text,mid,stamp,parent=None):
    if mid in x["seen"] or x["stage"]=="Closed": return
    x["seen"].append(mid)
    x["history"].append("In: "+text[:2000])
    x.pop("next",None)
    t=text.lower().replace("’","'")
    if re.search(r"\b(stop|unsubscribe me|no[, ]+thank you|nope|not now|not a fit|not looking|not needed|leave us alone|not for me|unsubscribe|no thanks|not interested|not for us|do not|don't|remove me|leave me|no thank you|decline|no need|never contact|not a fit|already found|no more)\b",t) or t.strip(" .!?")=="no":
        x["stage"]="Closed"
        if x.get("author"): db.setdefault("social_blocks",{})[x["channel"]+":"+x["author"]]=True
    elif x["stage"]=="Handoff" or re.search(r"\b(yes|interested|let's talk|sounds good|call me|quote|price|pricing|how much|proposal|demo|portfolio|send details|schedule|book a call|let us talk)\b",t):
        x["stage"]="Handoff"
    elif not x["answered"] and db["settings"]["auto"] and re.search(r"too expensive|smaller|cheaper|how (does|would)|more info|what do you mean|can you explain|tell me more|not sure|maybe[?.! ]*$|what is included|how long",t):
        x["next"]=("Could we start with one small feature? I can outline the scope before you commit." if re.search("expensive|smaller|cheaper",t)
                   else "I can "+SERVICES.get(x["topic"],SERVICES["Software and code"])[1]+". "+SERVICES.get(x["topic"],SERVICES["Software and code"])[2])
        x["stage"]="Clarification"
        if parent: x["parent"]=parent
    else: x["stage"]="Review"
    db["events"].append(dict(time=stamp,action="Reply",note={"Closed":"Declined","Handoff":"Positive","Clarification":"Question"}.get(x["stage"],"Review"),lead=x["id"]))
    notice=jobs_api.alert(x,text)
    if x.get("native")=="reddit" and re.fullmatch(r"t1_[a-z0-9]+",mid):
        notice=notice.rsplit("\n",1)[0]+"\n"+x["url"].split("?")[0].rstrip("/")+"/"+mid[3:]+"/"
    db["alerts"].insert(0,notice)
def update(db,p,stamp):
    action=p["operation"]
    if action=="add":
        if not record(db,dict(name=p["title"],description=p["text"],source=p["url"]),stamp):
            raise ValueError("Use a distinct HTTPS post with a buyer request and service.")
        return
    x=db["opportunities"][p["key"]]
    if action=="close": x["stage"]="Closed"
    elif action=="reply" and p["text"].strip():
        response(db,x,p["text"].strip()[:2000],hashlib.sha256(p["text"].encode()).hexdigest(),stamp)
    elif action=="sent" and x["stage"] in ("Draft","Clarification","Check delivery"):
        mark(x,p.get("text","").strip() or x.get("next",x["draft"]))
    else: raise ValueError("Invalid action")
def mark(x,text):
    if x.get("next"): x["answered"]=True
    x.pop("next",None)
    x["history"].append("Out: "+text[:2000])
    x["stage"]="Sent"

def graph(method,path,**kw):
    page=os.environ["FB_PAGE_ID"]
    if not page.isdigit(): raise ValueError("Page ID")
    r=network.request(method,"https://graph.facebook.com/v27.0/"+page+"/"+path,
                      headers={"Authorization":"Bearer "+os.environ["FB_PAGE_TOKEN"]},timeout=18,**kw)
    r.raise_for_status()
    return r.json()
def messenger(db,stamp):
    conversations=graph("GET","conversations",params={"platform":"messenger","fields":"id,messages.limit(12){id,from,message,created_time}","limit":40})
    for c in conversations["data"]:
        url="https://www.facebook.com/messages/t/"+c["id"]
        x=next((x for x in db["opportunities"].values() if x.get("thread")==c["id"]),None)
        for m in reversed(c.get("messages",{}).get("data",[])):
            text=m.get("message","")
            ts=datetime.fromisoformat(m["created_time"].replace("Z","+00:00")).timestamp()
            if not text or time.time()-ts>=86400: continue
            sender=m["from"]["id"]
            if sender==env("FB_PAGE_ID"):
                if x and x["stage"] in ("Draft","Clarification") and ts>=x["received"]: x["stage"]="Review"
                continue
            if x is None:
                x=record(db,dict(name=text[:160],description=text,source=url,channel="Messenger",author=m["from"].get("name",sender),
                        native="facebook",recipient=sender,thread=c["id"],received=ts),stamp,notify=env("SCHEDULE_MODE","MORNING")=="OVERNIGHT")
                if x:
                    x["seen"].append(m["id"])
                    x["history"].append("In: "+text[:2000])
                    if re.search(r"quote|price|how much|interested|proposal|demo",text,re.I): x["stage"]="Handoff"
            elif m["id"] not in x["seen"] and sender==x.get("recipient") and ts>=x["received"]:
                x["received"]=ts
                response(db,x,text,m["id"],stamp)
def poll(db,stamp,error):
    db["social_ready"]=[]
    if env("FB_PAGE_TOKEN"):
        try:
            messenger(db,stamp)
            db["social_ready"].append("facebook")
        except Exception as ex: error(db,"Messenger inbox",ex)
    if env("REDDIT_TOKEN") or env("REDDIT_REFRESH_TOKEN"):
        try:
            inbox=reddit("GET","message/inbox",params={"limit":100,"raw_json":1})
            for hit in reversed(inbox["data"]["children"]):
                m=hit["data"]
                if not m.get("parent_id"): continue
                for x in db["opportunities"].values():
                    if x.get("native")=="reddit" and x.get("author")==m.get("author") and m["parent_id"] in x.get("comments",[]):
                        response(db,x,m["body"],m["name"],stamp,m["name"])
            db["social_ready"].append("reddit")
        except Exception as ex: error(db,"Reddit inbox",ex)
def deliver(db,stamp,save,error):
    if env("SOCIAL_SEND")!="YES" or env("LIVE_SEND")!="YES" or db["settings"]["paused"] or time.time()<db.get("next_slot",0): return
    for x in db["opportunities"].values():
        provider=x.get("native")
        if not jobs_api.free_route(x): continue
        if provider not in db.get("social_ready",[]) or x["stage"] not in ("Draft","Clarification"): continue
        if x["stage"]=="Clarification" and not db["settings"]["auto"]: continue
        who=x["channel"]+":"+x["author"]
        if who in db.get("social_blocks",{}): continue
        if not 0<=time.time()-x["received"]<23.9*3600: continue
        if provider=="reddit":
            if x["community"] not in env("REDDIT_ALLOWED","").lower().split(","): continue
            t=x["title"]+" "+x["description"]
            if not re.search(r"\b(?:reply|comment|post) (?:here |below )?(?:with )?(?:your )?(?:offers?|proposals?|quotes?|rates?)\b",t,re.I): continue
            if re.search(r"no bots|no ai|do not|don't|no comments|no agencies|closed|filled",t,re.I): continue
            if x["stage"]=="Draft" and who in db.get("social_contacted",{}): continue
        elif provider!="facebook": continue
        body=x.get("next",x["draft"])
        x["stage"]="Check delivery"
        db.setdefault("social_contacted",{})[who]=stamp
        db["next_slot"]=time.time()+120
        save(db)
        try:
            if provider=="reddit":
                r=reddit("POST","api/comment",data={"api_type":"json","thing_id":x["parent"],"text":body})["json"]
                if r["errors"]: raise RuntimeError("Reddit declined")
                x.setdefault("comments",[]).append(r["data"]["things"][0]["data"]["name"])
            else:
                graph("POST","messages",json={"recipient":{"id":x["recipient"]},"messaging_type":"RESPONSE","message":{"text":body}})["message_id"]
            mark(x,body)
            db["events"].append(dict(time=stamp,action="Sent",note="social",lead=x["id"]))
        except Exception as ex: error(db,"Check social delivery",ex)
        save(db)
        return

