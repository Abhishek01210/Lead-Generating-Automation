"""Public job sources. Only fetch known endpoints. No applications or outbound messages."""
import os,re,time,html
from datetime import datetime
from email.utils import parsedate_to_datetime
import network, discovery
from bs4 import BeautifulSoup

API={
 "Himalayas":("https://himalayas.app/jobs/api?limit=20","jobs"),
 "Arbeitnow":("https://www.arbeitnow.com/api/job-board-api","data"),
 "Working Nomads":("https://www.workingnomads.com/api/exposed_jobs/",""),
}
RSS={
     "Python.org":"https://www.python.org/jobs/feed/rss/"}
ATS={
 "Greenhouse":("https://boards-api.greenhouse.io/v1/boards/{}/jobs","jobs"),
 "Lever":("https://api.lever.co/v0/postings/{}?mode=json",""),
 "Ashby":("https://api.ashbyhq.com/posting-api/job-board/{}","jobs")}
ROLE=re.compile(r"\b(python|django|fastapi|flask|back[ -]?end|full[ -]?stack|web (?:development|design|engineer|developer)|software (?:developer|engineer|tester)|API (?:integration|engineer)|ai (?:automation|agent|developer|engineer|intern|voice)|automation|machine learning|ml engineer|LLMs?|RAG|voice ai|conversational ai|data engineer|quality assurance|QA (?:engineer|analyst|tester)|SDET|chatbot|n8n|zapier|wordpress|shopify|react(?:\.js)?|node\.?js|test engineer|integration engineer)\b",re.I)
def short(text,limit=135):
    text=html.unescape(str(text or ""))
    text=re.sub(r'(?i)(?:https?://|www\.)\S+|\S+@\S+','',text)
    text=" ".join(text.split()).strip(" |,-")
    return text if len(text)<=limit else text[:limit-3].rsplit(" ",1)[0]+"..."

def alert(x,reply=None):
    label=short(x["channel"],32)
    if reply:
        status={"Handoff":"Interested","Closed":"Declined","Clarification":"Question"}.get(x["stage"],"Reply")
        first=f"{label} | {status} - {short(x['title'],65)}"
        second=short(reply,120)
    else:
        first=f"{label} | {short(x['title'],110) or x['topic']}"
        second=x.get("details","")
        if not second:
            parts=re.split(r"(?<=[.?!])\s+|\n",x["description"])
            useful=next((v for v in parts if re.search(r"need|looking for|hiring|budget|seeking|remote|build|automate",v,re.I)),parts[0])
            second=short(useful,110)
            if not second or second.lower() in first.lower() or first.split(" | ",1)[1][:45].lower() in second.lower():
                second=x["topic"] if x["topic"].lower() not in first.lower() else ""
            if x["budget"] and x["budget"] not in first+second: second+=" "+x["budget"]
    return "\n".join(filter(None,[first,short(second,120),x["url"]]))

def recent(value):
    if not value: return True
    try:
        if str(value).isdigit():
            ts=float(value)
            if ts>1e12: ts/=1000
        else:
            try: ts=datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()
            except ValueError: ts=parsedate_to_datetime(value).timestamp()
        return ts>=time.time()-30*86400
    except (ValueError,TypeError,OverflowError,AttributeError): return True

def rows(label,url,key,org=""):
    if label in RSS:
        for r in discovery.feed(url):
            if ROLE.search(r["name"]) and recent(r.get("published")):
                yield dict(r,channel=label,job=True)
        return
    res=network.get(url,timeout=12,headers={"User-Agent":discovery.UA})
    res.raise_for_status()
    data=res.json()
    for j in (data.get(key,[]) if key else data):
        if not isinstance(j,dict) or any(j.get(k) is True for k in ("premium","is_premium","isPremium","requiresPayment")) or j.get("remote") is False or j.get("isListed") is False: continue
        def first(*names):
            return next((j.get(k) for k in names if j.get(k)),"")
        title=first("jobTitle","title","position","text")
        if not title or not ROLE.search(title) or not recent(first("pubDate","publication_date","created_at","epoch","date","publishedAt","createdAt","pub_date","updated_at")): continue
        if label=="Ashby" and j.get("isRemote") is False: continue
        if label=="Lever" and j.get("workplaceType")=="on-site": continue
        link=first("guid","url","absolute_url","hostedUrl","jobUrl","jobURL","link")
        if not str(link).startswith("https://"): link=first("url","jobUrl","link","applicationLink")
        if not str(link).startswith("https://"): continue
        loc=first("jobGeo","locationRestrictions","candidate_required_location","location","locations") or (j.get("categories") or {}).get("location","")
        if isinstance(loc,dict): loc=loc.get("name","")
        if isinstance(loc,list): loc=", ".join(str(i) for i in loc[:4])
        company=first("companyName","company_name","company") or org
        details=" | ".join(short(v,55) for v in (company,loc,first("employmentType","job_type")) if v)
        desc=first("descriptionPlain","jobExcerpt","descriptionPlainText","description","jobDescription")
        desc=BeautifulSoup(str(desc)[:2800],"html.parser").get_text(" ",strip=True)
        yield dict(name=html.unescape(title),description=desc[:600],source=link,channel=label,job=True,details=details)
def boards(db):
    if os.getenv("JOB_BOARDS","YES")!="YES": return
    for label,(url,key) in API.items():
        yield label,rows(label,url,key)
    for label,url in RSS.items(): yield label,rows(label,url,"")
    for label,(pattern,key) in ATS.items():
        names=[v.strip() for v in os.getenv(label.upper()+"_BOARDS","").split(",") if re.fullmatch("[a-zA-Z0-9_-]+",v.strip())]
        if names:
            org=names[db["buyer_cursor"]%len(names)]
            yield label,rows(label,pattern.format(org),key,org)


PAID=re.compile(r"(?i)\b(?:upwork|freelancer\.com|peopleperhour|contra\.com|weworkremotely|remotive|jobicy|remoteok|fiverr|guru\.com|flexjobs|solidgigs|bark\.com|truelancer|workana|toptal|thumbtack|taskrabbit|linkedin)\b")
FEE=re.compile(r"(?i)\b(?:pay (?:a |the )?(?:fee|deposit|to (?:apply|bid|contact|message))|(?:application|registration|processing|joining|training|proposal|membership|placement) fees?|(?:purchase|buy|requires?) (?:connects|credits|bids)|(?:premium|subscription|payment|deposit|paid membership) required|upgrade to (?:apply|contact|message)|members.only|premium.only|paid access|subscribe to (?:apply|contact|message))\b")
def free_route(x):
    from urllib.parse import unquote
    url=unquote(unquote(x.get("url") or x.get("source") or ""))
    label=(x.get("channel") or "").casefold().replace(" ","")
    text=" ".join(str(x.get(k) or "") for k in ("name","title","description","details"))
    return not (label in ("freelancer","contra","guru","bark") or PAID.search(label+" "+url+" "+text) or FEE.search(text))
