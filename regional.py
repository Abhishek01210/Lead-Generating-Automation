"""Convert an OSM .osm.pbf extract into importable CSV chunks locally."""
import csv, sys
from pathlib import Path
from itertools import islice
from discovery import osm
import osmium

if __name__=="__main__":
    if len(sys.argv)!=4: raise SystemExit("python regional.py region.osm.pbf IN Asia/Kolkata")
    path,country,timezone=sys.argv[1:]
    settings=dict(city="",country=country,timezone=timezone)
    def records():
        for item in osmium.FileProcessor(path):
            tags=dict(item.tags)
            if not tags.get("name") or not any(k in tags for k in ("shop","amenity","office","tourism","craft")): continue
            kind={"n":"node","w":"way","r":"relation"}.get(item.type_str())
            row=osm(tags,f"https://www.openstreetmap.org/{kind}/{item.id}",settings)
            if row["website"] or row["email"] or row["phone"]: yield row
    source=records()
    n=0
    while chunk:=list(islice(source,1000)):
        n+=1
        with Path(f"region-{n:04d}.csv").open("x",encoding="utf-8-sig",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=chunk[0].keys())
            writer.writeheader()
            writer.writerows(chunk)
    print(n,"files created. Data © OpenStreetMap contributors, ODbL.")
