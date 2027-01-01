"""Bounded, public-only discovery and website observations."""
import csv, io, ipaddress, re, socket, time, os, json
from urllib.parse import urlsplit, urljoin, unquote
from urllib.robotparser import RobotFileParser
from functools import lru_cache
import network as httpx
from countries import MARKETS, NAMES, itinerary, split, zone
from bs4 import BeautifulSoup
from xml.etree import ElementTree
from datetime import datetime
from zoneinfo import ZoneInfo

EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", re.ASCII)
def user_agent():
    contact = os.getenv("CONTACT_URL", "").strip()
    if contact and contact.isascii() and contact.isprintable():
        return "OutreachResearch/1.0 " + contact
    return "OutreachResearch/1.0"

UA = user_agent()
def public(url):
    u=urlsplit(url)
    if u.scheme not in ("http","https") or not u.hostname or u.username is not None or u.port not in (None,80,443) or "\\" in url:
        raise ValueError("Invalid URL")
    ips=[ipaddress.ip_address(x[4][0]) for x in socket.getaddrinfo(u.hostname,u.port or 443,type=socket.SOCK_STREAM)]
    if not ips or any(not ip.is_global or ip.is_multicast for ip in ips):
        raise ValueError("Non-public host")
    return u, str(ips[0])

def fetch(url, robot=False, hops=4):
    for i in range(4):
        try: return _fetch(url,robot,hops)
        except httpx.httpx.HTTPStatusError as ex:
            if ex.response.status_code!=429 or i==3: raise
            httpx.backoff(ex.response,i)

def _fetch(url, robot=False, hops=4):
    httpx.check()
    u,ip=public(url)
    root=f"{u.scheme}://{u.netloc}"
    if not robot and not allowed(root).can_fetch("OutreachResearch",url):
        raise PermissionError("robots")
    # Pin the validated address for the connection, preserve the TLS name.
    target=httpx.URL(url).copy_with(host=ip)
    with httpx.Client(trust_env=False,timeout=7) as client:
        with client.stream("GET",target,headers={"Host":u.netloc,"User-Agent":UA},
                           extensions={"sni_hostname":u.hostname}) as r:
            if r.is_redirect and hops:
                return fetch(urljoin(url,r.headers["location"]),robot,hops-1)
            if robot and r.status_code in (404,410):
                return "",url
            r.raise_for_status()
            data=bytearray()
            for part in r.iter_bytes(16384):
                data.extend(part)
                if len(data)>2000000: raise ValueError("Page too large")
            return data.decode("utf-8","replace"),url

@lru_cache(maxsize=100)
def allowed(root):
    rules=RobotFileParser()
    rules.parse(fetch(root+"/robots.txt",True)[0].splitlines())
    return rules

def osm(tags,source,settings):
    get=lambda s:tags.get("contact:"+s) or tags.get(s,"")
    return dict(name=tags.get("name",""),industry=next((tags[k] for k in ("shop","office","amenity","craft","tourism","leisure","healthcare","industrial") if tags.get(k)),"business"),
        city=tags.get("addr:city",settings["city"]),country=tags.get("addr:country",settings["country"]),
        address=" ".join(tags.get("addr:"+k,"") for k in ("housenumber","street","postcode")).strip(),
        website=get("website") or get("url"),email=get("email"),phone=get("phone") or get("mobile"),
        social=get("facebook") or get("instagram"),description=tags.get("description",""),source=source,timezone=settings["timezone"])

def overpass(code,tile,page):
    if code not in MARKETS: raise ValueError("Invalid country")
    box=",".join(f"{float(x):.7f}" for x in tile)
    query=(
        '[out:json][timeout:25];'
        f'area["ISO3166-1"="{code}"]["admin_level"="2"]->.nation;'
        '.nation out ids;'
        f'nwr({box})(area.nation)["name"]'
        '[~"^(shop|office|amenity|craft|tourism|leisure|healthcare|industrial)$"~"."]'
        '[~"^(contact:)?(website|url|phone|mobile|email)$"~"."];'
        f'out center qt {page};'
    )
    r=httpx.post("https://overpass-api.de/api/interpreter",data={"data":query},headers={"User-Agent":UA},timeout=36)
    r.raise_for_status()
    data=r.json()
    items=data.get("elements",[])
    if data.get("remark") or not any(x.get("type")=="area" for x in items):
        raise RuntimeError("Incomplete country query")
    places=[x for x in items if x["type"] in ("node","way","relation")]
    rows=[]
    for x in places:
        tags=x.get("tags",{})
        country=tags.get("addr:country","").strip().upper()
        if country and country not in {code,NAMES[code].upper(),{"GB":"UK","US":"USA","AE":"UAE"}.get(code)}: continue
        center=x.get("center",x)
        lat,lon=center.get("lat"),center.get("lon")
        if lat is None or lon is None: continue
        row=osm(tags,"https://www.openstreetmap.org/%s/%s"%(x["type"],x["id"]),
                dict(city="",country=code,timezone=zone(code,lat,lon)))
        row.update(country=code,region=tags.get("addr:state") or tags.get("addr:province",""),
                   city=tags.get("addr:city") or tags.get("addr:town") or tags.get("addr:village",""),
                   timezone=tags.get("timezone",row["timezone"]))
        try: ZoneInfo(row["timezone"])
        except (KeyError,ValueError): row["timezone"]=zone(code,lat,lon)
        if row["name"] and (row["email"] or row["phone"] or row["website"]): rows.append(row)
    rows.sort(key=lambda r:(bool(r["email"]),bool(r["phone"]),bool(r["website"])),reverse=True)
    return rows,len(places)>=page

def wikidata(code,offset):
    # Only organizations with headquarters explicitly located in this country.
    country=MARKETS[code][2]
    q=('SELECT DISTINCT ?org ?orgLabel ?site ?hqLabel ?point WHERE { '
       '?hq wdt:P17 wd:'+country+'. ?org wdt:P159 ?hq; wdt:P856 ?site . OPTIONAL { ?hq wdt:P625 ?point . } '
       'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } '
       '} ORDER BY ?org LIMIT 40 OFFSET '+str(int(offset)))
    r=httpx.get("https://query.wikidata.org/sparql",params={"query":q,"format":"json"},headers={"User-Agent":UA},timeout=20)
    r.raise_for_status()
    rows=[]
    for x in r.json()["results"]["bindings"]:
        point=re.fullmatch(r"Point\(([-.0-9]+)\s+([-.0-9]+)\)",x.get("point",{}).get("value",""))
        tz=zone(code,point[2],point[1]) if point else ""
        rows.append(dict(name=x["orgLabel"]["value"],website=x["site"]["value"],city=x.get("hqLabel",{}).get("value",""),
                         country=code,timezone=tz,source=x["org"]["value"],industry="organization"))
    return rows

def country_batch(code,state,limit,allow_wiki):
    """One new area per visit, interleaving region rotation and dense subtiles."""
    tiles=itinerary(code)
    backlog=state.setdefault("queue",[])
    pending=state.setdefault("subtiles",[])
    cursor=state.get("cursor",0)
    visits=state.get("visits",0)
    state["visits"]=visits+1
    issue=""
    # Sample fresh areas on each visit. A small reserve fills empty rural tiles.
    if len(backlog)<limit*4:
        sub=bool(pending and visits%3==2)
        tile=pending.pop(0) if sub else tiles[cursor%len(tiles)]
        try:
            rows,full=overpass(code,tile,max(12,2*limit))
            if full and tile[2]-tile[0]>.005: pending.extend(split(tile))
            backlog[:0]=rows[:limit]
            if len(backlog)<limit*3:
                backlog.extend(rows[limit:limit+limit*3-len(backlog)])
            if not sub: state["cursor"]=cursor+1
            state.pop("failures",None)
        except Exception as ex:
            issue=type(ex).__name__+" "+str(getattr(getattr(ex,"response",None),"status_code",""))
            if sub: pending.append(tile)
            else:
                state["failures"]=state.get("failures",0)+1
                if state["failures"]>=2:
                    state["cursor"]=cursor+1
                    state["failures"]=0
                    if tile[2]-tile[0]>.01: pending.extend(split(tile))
        if allow_wiki and not backlog:
            offset=state.get("wiki",0)
            try:
                rows=wikidata(code,offset)
                state["wiki"]=offset+len(rows) if len(rows)==40 else 0
                backlog.extend(rows)
            except Exception as ex: issue+=" Wikidata "+type(ex).__name__
    result=backlog[:limit]
    del backlog[:limit]
    return result,issue.strip()

def feed(url):
    data=fetch(url)[0]
    if "<!DOCTYPE" in data.upper() or "\x00" in data: raise ValueError("Unexpected feed")
    root=ElementTree.fromstring(data)
    for item in root.findall(".//item")+root.findall(".//{*}entry"):
        title=item.findtext("{*}title") or ""
        desc=BeautifulSoup((item.findtext("{*}description") or item.findtext("{*}summary") or "")[:4000],"html.parser").get_text(" ",strip=True)
        if title or desc:
            link=item.find("{*}link")
            yield dict(name=title,published=item.findtext("{*}pubDate") or item.findtext("{*}published"),description=desc[:500],industry="Project request",source=(link.get("href") or link.text or url) if link is not None else url)

def read_csv(data):
    for row in csv.DictReader(io.StringIO(data.lstrip("\ufeff"))):
        yield {k:(row.get(k) or "").strip()[:1000] for k in "name industry city country website email phone address description source timezone region social".split()}

def contacts(soup):
    emails=set()
    phones=set()
    for link in soup.select("a[href]"):
        val=unquote(link["href"]).split("?")[0]
        if val.lower().startswith("mailto:"): emails.update(EMAIL.findall(val))
        if val.lower().startswith("tel:"): phones.add(val[4:].strip())
    text=soup.get_text(" ",strip=True)
    emails.update(EMAIL.findall(text))
    for script in soup.select('script[type="application/ld+json"]'):
        try: obj=json.loads(script.get_text())
        except ValueError: continue
        for v in obj if isinstance(obj,list) else [obj]:
            if isinstance(v,dict):
                emails.update(EMAIL.findall(str(v.get("email",""))))
                if v.get("telephone"): phones.add(str(v["telephone"]))
    return emails,phones

def audit(l,psi=False):
    if not l["website"]:
        l.update(status_site="No URL listed",audit="Check for an existing site before pitching a new one.")
        return
    started=time.monotonic()
    html,url=fetch(l["website"])
    l["load_ms"]=round((time.monotonic()-started)*1000)
    soup=BeautifulSoup(html,"html.parser")
    title=soup.title.get_text(strip=True)[:140] if soup.title else ""
    meta=soup.select_one('meta[name="description"]')
    desc=meta.get("content","")[:400] if meta else ""
    notes=[]
    if url.startswith("http:"): notes.append("Homepage loaded over HTTP")
    if not soup.select_one('meta[name="viewport"]'): notes.append("No mobile viewport tag in homepage HTML")
    if not title: notes.append("No homepage title in HTML")
    if not desc: notes.append("No homepage meta description in HTML")
    if soup.select("img:not([alt])"): notes.append("Some images lack alt attributes")
    headings=soup.select("h1")
    if len(headings)!=1: notes.append(f"{len(headings)} H1 headings")
    if not soup.select_one("link[rel~=canonical]"): notes.append("No canonical URL in HTML")
    if not soup.select_one("html[lang]"): notes.append("Missing document language")
    if not soup.select_one("script[type='application/ld+json']"): notes.append("No JSON-LD in HTML")
    if soup.select_one("form[action^='http:']"): notes.append("Form uses HTTP")
    if url.startswith("https:") and soup.select_one("[src^='http:']"): notes.append("Mixed-content reference")
    unlabeled=sum(not (i.get("aria-label") or i.get("aria-labelledby") or i.find_parent("label") or
                       (i.get("id") and soup.find("label",attrs={"for":i["id"]}))) for i in soup.select("input:not([type=hidden]):not([type=submit])"))
    if unlabeled: notes.append(f"{unlabeled} inputs without obvious labels")
    l["forms"]=len(soup.select("form"))
    l["booking_link"]=any(re.search("book|appointment|reserv",a.get_text(" ",strip=True),re.I) for a in soup.select("a,button"))
    l["internal_links_checked"]=0
    links=[urljoin(url,a["href"]) for a in soup.select("a[href]") if re.search("contact|about|service|book|pricing|appointment",a["href"],re.I)]
    emails,phones=contacts(soup)
    for link in list(dict.fromkeys(links))[:5]:
        if urlsplit(link).netloc!=urlsplit(url).netloc: continue
        try:
            time.sleep(1)
            content,end=fetch(link)
            if urlsplit(end).hostname!=urlsplit(url).hostname: continue
            l["internal_links_checked"]+=1
            e,p=contacts(BeautifulSoup(content,"html.parser"))
            emails.update(e)
            phones.update(p)
        except Exception: notes.append("Could not check a linked information page")
    l.update(status_site="Checked",audit=" | ".join(notes) or "No basic HTML issues detected",
             description=l["description"] or desc or title,page_title=title,checked_url=url)
    if psi:
        for platform in ("mobile","desktop"):
            try:
                params={"url":url,"strategy":platform,"category":["performance","accessibility","seo","best-practices"]}
                if os.getenv("PAGESPEED_KEY"): params["key"]=os.environ["PAGESPEED_KEY"]
                r=httpx.get("https://www.googleapis.com/pagespeedonline/v5/runPagespeed",params=params,timeout=65)
                r.raise_for_status()
                report=r.json()["lighthouseResult"]
                l[platform+"_fixes"]=[v["title"] for v in report.get("audits",{}).values() if v.get("title") and isinstance(v.get("score"),(int,float)) and v["score"]<.9][:8]
                scores={k:round(v["score"]*100) for k,v in report["categories"].items() if v.get("score") is not None}
                l["audit"]+=" | Lighthouse "+platform+" "+str(scores)
                l[platform+"_metrics"]={k:v.get("displayValue") for k,v in report.get("audits",{}).items() if k in ("largest-contentful-paint","cumulative-layout-shift","total-blocking-time","first-contentful-paint")}
            except Exception: l["audit"]+=" | "+platform+" Lighthouse unavailable"
    return emails,phones
