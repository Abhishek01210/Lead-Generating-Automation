"""Market presets and reproducible country-wide search itineraries."""
import math
import random
from functools import lru_cache

# Display name, default time zone, Wikidata entity, grid size, land envelopes,
# and high-population starting points. Overpass intersects with the actual
# national boundary. These envelopes alone NEVER decide membership.
MARKETS = {
"US":("United States","America/New_York","Q30",2.5,[(24,-125,50,-66),(51,-180,72,-129),(51,170,55,180),(18,-161,23,-154)],[(40.73,-74),(34.04,-118.24),(41.88,-87.63),(29.76,-95.37),(33.45,-112.07),(47.61,-122.33),(25.76,-80.19),(39.74,-104.99),(61.22,-149.9),(21.3,-157.86)]),
"GB":("United Kingdom","Europe/London","Q145",1,[(49,-9,61,2)],[(51.51,-.12),(53.48,-2.24),(55.86,-4.25),(51.48,-3.18),(54.6,-5.93)]),
"CH":("Switzerland","Europe/Zurich","Q39",.75,[(45.7,5.8,48,10.6)],[(47.38,8.54),(46.2,6.14),(46.95,7.44)]),
"AU":("Australia","Australia/Sydney","Q408",3, [(-44,112,-10,154),(-32,158,-31,160)],[(-33.87,151.21),(-37.81,144.96),(-27.47,153.03),(-31.95,115.86),(-34.93,138.6),(-42.88,147.33),(-12.46,130.84)]),
"CA":("Canada","America/Toronto","Q16",3,[(41,-141,84,-52)],[(43.65,-79.38),(49.28,-123.12),(45.5,-73.57),(51.05,-114.07),(49.89,-97.14),(44.65,-63.57),(47.56,-52.71)]),
"DE":("Germany","Europe/Berlin","Q183",1,[(47,5.8,55.2,15.1)],[(52.52,13.4),(48.14,11.58),(53.55,10),(50.94,6.96)]),
"NL":("Netherlands","Europe/Amsterdam","Q55",.7,[(50.7,3.3,53.6,7.3),(12,-69,12.4,-68),(17.4,-63.4,17.8,-62.9)],[(52.37,4.9),(51.92,4.48)]),
"IE":("Ireland","Europe/Dublin","Q27",.9,[(51.3,-10.8,55.5,-5.9)],[(53.35,-6.26),(51.9,-8.47)]),
"LU":("Luxembourg","Europe/Luxembourg","Q32",.35,[(49.4,5.7,50.2,6.6)],[(49.61,6.13)]),
"FR":("France","Europe/Paris","Q142",1.25,[(41,-5.3,51.2,9.7),(2,-55,6,-51),(14.3,-61.4,14.95,-60.7),(15.8,-61.9,16.6,-60.9),(-21.5,55,-20.8,56),(-13.1,44.9,-12.5,45.4)],[(48.86,2.35),(45.76,4.84),(43.3,5.37),(50.63,3.06)]),
"SG":("Singapore","Asia/Singapore","Q334",.12,[(1.1,103.55,1.5,104.5)],[(1.29,103.85)]),
"AT":("Austria","Europe/Vienna","Q40",.9,[(46.3,9.45,49.1,17.2)],[(48.21,16.37),(47.07,15.44)]),
"BE":("Belgium","Europe/Brussels","Q31",.6,[(49.45,2.5,51.55,6.42)],[(50.85,4.35),(51.22,4.4)]),
"FI":("Finland","Europe/Helsinki","Q33",1.5,[(59.4,19,70.2,31.7)],[(60.17,24.94),(61.5,23.76),(65.01,25.47)]),
"KW":("Kuwait","Asia/Kuwait","Q817",.5,[(28.5,46.5,30.2,48.7)],[(29.37,47.98)]),
"BH":("Bahrain","Asia/Bahrain","Q398",.18,[(25.5,50.3,26.4,50.85)],[(26.22,50.59)]),
"OM":("Oman","Asia/Muscat","Q842",1.5,[(16.5,51.9,26.5,60)],[(23.59,58.41),(17.02,54.09),(24.36,56.73)]),
"AE":("United Arab Emirates","Asia/Dubai","Q878",.8,[(22.6,51.5,26.2,56.5)],[(25.2,55.27),(24.45,54.38),(25.35,55.42),(24.2,55.75)]),

}
DEFAULT=list(MARKETS)
NAMES={k:v[0] for k,v in MARKETS.items()}

def normalize(values):
    if isinstance(values,str): values=values.split(",")
    if not isinstance(values,list) or not values: raise ValueError("Choose at least one country")
    lookup={v.casefold():k for k,v in NAMES.items()}|{"usa":"US","uk":"GB","uae":"AE"}
    codes=[]
    for item in values:
        if not isinstance(item,str): raise ValueError("Invalid country")
        val=item.strip()
        code=lookup.get(val.casefold(),val.upper())
        if code not in MARKETS: raise ValueError("Unsupported country: "+val[:50])
        if code not in codes: codes.append(code)
    return codes

@lru_cache(maxsize=24)
def itinerary(code):
    _,_,_,step,boxes,hubs=MARKETS[code]
    grid=[]
    for s,w,n,e in boxes:
        for i in range(math.ceil((n-s)/step)):
            for j in range(math.ceil((e-w)/step)):
                box=tuple(round(v,5) for v in (s+i*step,w+j*step,min(n,s+(i+1)*step),min(e,w+(j+1)*step)))
                if box[0]<box[2] and box[1]<box[3]: grid.append(box)
    random.Random(code).shuffle(grid)
    # Include all grid cells, even those far from any large population centre.
    out=[]
    for lat,lon in hubs:
        radius=min(step/2,.09)
        out.append(tuple(round(x,5) for x in (lat-radius,lon-radius,lat+radius,lon+radius)))
        if grid: out.append(grid.pop())
    return tuple(out+grid)

def split(tile):
    a,b,c,d=tile
    y,x=(a+c)/2,(b+d)/2
    return [(a,b,y,x),(a,x,y,d),(y,b,c,x),(y,x,c,d)]

# When a source has no coordinates, only infer a zone from unambiguous
# regions or common cities. A country-wide clock is unsafe in these markets.
LOCAL_ZONES = {
    "US": {
        "America/New_York": "new york|new york city|nyc|brooklyn|boston|miami|atlanta|philadelphia|washington dc",
        "America/Chicago": "chicago|dallas|houston|austin|minneapolis|nashville|san antonio",
        "America/Denver": "denver|salt lake city|albuquerque|boulder",
        "America/Phoenix": "phoenix|tucson|scottsdale",
        "America/Los_Angeles": "los angeles|san diego|san francisco|san jose|seattle|las vegas|sacramento|oakland",
        "America/Anchorage": "anchorage", "Pacific/Honolulu": "honolulu",
    },
    "CA": {
        "America/Toronto": "toronto|montreal|ottawa|quebec city|mississauga",
        "America/Edmonton": "calgary|edmonton", "America/Winnipeg": "winnipeg",
        "America/Vancouver": "vancouver|victoria|surrey|burnaby",
        "America/Regina": "regina|saskatoon", "America/Halifax": "halifax",
        "America/St_Johns": "st. john's",
    },
    "AU": {
        "Australia/Sydney": "sydney|canberra|newcastle", "Australia/Melbourne": "melbourne|geelong",
        "Australia/Adelaide": "adelaide", "Australia/Brisbane": "brisbane|gold coast|cairns",
        "Australia/Darwin": "darwin", "Australia/Hobart": "hobart", "Australia/Perth": "perth",
    }
}
REGION_ZONES = {
    "US": {"America/Los_Angeles":"ca|california|wa|washington",
           "America/New_York":"ny|new york|nj|new jersey|ma|massachusetts|pa|pennsylvania|ga|georgia|va|virginia|nc|north carolina|oh|ohio",
           "America/Chicago":"il|illinois|mn|minnesota|wi|wisconsin|la|louisiana|al|alabama",
           "America/Denver":"co|colorado|ut|utah|nm|new mexico","Pacific/Honolulu":"hi|hawaii"},
    "CA": {"America/Edmonton":"ab|alberta","America/Winnipeg":"mb|manitoba","America/Halifax":"ns|nova scotia"},
    "AU": {"Australia/Melbourne":"vic|victoria","Australia/Brisbane":"qld|queensland",
           "Australia/Darwin":"nt|northern territory","Australia/Adelaide":"sa|south australia",
           "Australia/Hobart":"tas|tasmania","Australia/Sydney":"act|australian capital territory"},
}

def location_zone(code,city="",region=""):
    code=code.upper()
    if code=="IN": return "Asia/Kolkata"
    if code not in LOCAL_ZONES: return MARKETS[code][1] if code in MARKETS else ""
    for table,value in ((REGION_ZONES,region),(LOCAL_ZONES,city)):
        for key,places in table.get(code,{}).items():
            if (value or "").strip().casefold() in places.split("|"): return key
    return ""

def zone(code,lat,lon):
    if code in LOCAL_ZONES or code in ("FR","NL"):
        try:
            from tzfpy import get_tz
            from zoneinfo import ZoneInfo
            value=get_tz(float(lon),float(lat))
            if value and not value.startswith("Etc/"): return ZoneInfo(value).key
        except (ImportError,ValueError,TypeError,KeyError): pass
    return location_zone(code)
