"""External sources. No automatic upgrade to a paid plan."""
import json, os, subprocess, shutil
from urllib.parse import urlsplit, urlencode
from countries import MARKETS, itinerary, zone
import network

def maps_link(row):
    query=" ".join(filter(None,[row.get(k) for k in ("name","address","city","country")]))
    return "https://www.google.com/maps/search/?"+urlencode({"api":1,"query":query})

def first(values):
    return next(iter(values or []),"")

def overture(code,tile,limit):
    south,west,north,east=tile
    # Bound a single CLI request so a big national grid cell never loads in full.
    lat,lon=(south+north)/2,(west+east)/2
    bbox=f"{lon-.025},{lat-.025},{lon+.025},{lat+.025}"
    cli=shutil.which("overturemaps")
    if not cli: raise RuntimeError("Install overturemaps")
    r=subprocess.run([cli,"download","--bbox="+bbox,"-f","geojsonseq","--type=place"],
                     capture_output=True,check=True,timeout=75)
    for line in r.stdout.splitlines():
        if not line.strip(): continue
        item=json.loads(line.lstrip(b"\x1e"))
        v=item["properties"]
        addr=next((a for a in v.get("addresses") or [] if a.get("country")==code),None)
        if not addr: continue
        lon,lat=item["geometry"]["coordinates"][:2]
        yield dict(name=(v.get("names") or {}).get("primary"),industry=(v.get("categories") or {}).get("primary","business"),
                   address=addr.get("freeform"),city=addr.get("locality"),region=addr.get("region"),country=code,
                   website=first(v.get("websites")),phone=first(v.get("phones")),email=first(v.get("emails")),
                   timezone=zone(code,lat,lon),source="Overture Maps / "+str(v.get("id",item.get("id",""))))

def fetch(source,code,tile,page,limit):
    if source=="OVERTURE":
        yield from overture(code,tile,limit)
        return
    key=os.environ[source+"_KEY"]
    if source=="APOLLO":
        r=network.post("https://api.apollo.io/api/v1/mixed_companies/search",
            headers={"X-Api-Key":key,"accept":"application/json"},
            params={"organization_locations[]":MARKETS[code][0],"page":page,"per_page":min(100,limit)},timeout=20)
        r.raise_for_status()
        for v in r.json().get("organizations",[]):
            if v.get("country") and v["country"] not in (MARKETS[code][0],code): continue
            yield dict(name=v.get("name"),country=code,city=v.get("city"),region=v.get("state"),
                       industry=v.get("industry"),phone=v.get("phone"),website=v.get("website_url"),
                       source="Apollo / "+str(v.get("id")),timezone="")
    elif source=="FOURSQUARE":
        a,b,c,d=tile
        lat,lon=(a+c)/2,(b+d)/2
        r=network.get("https://places-api.foursquare.com/places/search",
            headers={"Authorization":"Bearer "+key,"X-Places-Api-Version":"2025-06-17"},
            params={"ll":f"{lat},{lon}","radius":10000,"limit":min(50,limit),
                    "fields":"fsq_place_id,name,location,categories,latitude,longitude,website,tel,email"},timeout=20)
        r.raise_for_status()
        for v in r.json()["results"]:
            loc=v.get("location") or {}
            if loc.get("country")!=code: continue
            yield dict(name=v.get("name"),country=code,city=loc.get("locality"),region=loc.get("region"),
                       address=loc.get("address"),industry=(first(v.get("categories")) or {}).get("name","business"),
                       phone=v.get("tel"),email=v.get("email"),website=v.get("website"),
                       timezone=zone(code,v.get("latitude"),v.get("longitude")),
                       source="Foursquare / "+str(v.get("fsq_place_id")))

def reserve(db,source,month):
    if source!="OVERTURE" and not os.getenv(source+"_KEY"): return False
    if source=="OVERTURE" and os.getenv("OVERTURE_ENABLED")!="YES": return False
    budget=int(os.getenv(source+"_CALLS","") or ("100" if source=="OVERTURE" else "0"))
    usage=db.setdefault("provider_calls",{})
    key=month+"-"+source
    if usage.get(key,0)>=budget: return False
    usage[key]=usage.get(key,0)+1
    return True

def extra(db,code,count,month,log):
    state=db["regions"][code]
    output=[]
    for source in ["OVERTURE","APOLLO","FOURSQUARE"]:
        try:
            if not reserve(db,source,month): continue
            index=state.get(source,0)
            tiles=itinerary(code)
            rows=[]
            for row in fetch(source,code,tiles[index%len(tiles)],index%500+1,max(count,5)):
                if row["name"] and (row.get("website") or row.get("phone") or row.get("email")): rows.append(row)
                if len(rows)>=max(count,5): break
            output.append(rows)
            state[source]=index+1
        except Exception as ex: log(db,source+" / "+code,ex)
    return output

def hunter(db,lead,month):
    if lead["emails"] or not lead["website"]: return []
    domain=urlsplit(lead["website"]).hostname
    if not domain or not reserve(db,"HUNTER",month): return []
    r=network.get("https://api.hunter.io/v2/domain-search",params={"domain":domain,"type":"generic","limit":5},
                  headers={"X-API-KEY":os.environ["HUNTER_KEY"]},timeout=20)
    r.raise_for_status()
    return [x["value"] for x in r.json()["data"]["emails"] if x.get("value") and x.get("type")=="generic"]
