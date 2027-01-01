"""Run once locally after setting CRONJOB_API_KEY, DASHBOARD_URL and CRON_KEY."""
import os
from urllib.parse import urlsplit
from dotenv import load_dotenv
import network
load_dotenv()

def schedule():
    base=os.environ["DASHBOARD_URL"].rstrip("/")
    token=os.environ["CRON_KEY"]
    assert urlsplit(base).scheme=="https" and token and urlsplit(base).hostname
    endpoint="https://api.cron-job.org/jobs"
    headers={"Authorization":"Bearer "+os.environ["CRONJOB_API_KEY"]}
    job={"url":base+"/api/run/tick","title":"Fieldwork Drive sync and queue",
         "requestMethod":1,"enabled":True,"saveResponses":False,
         "extendedData":{"headers":{"Authorization":"Bearer "+token}},
         "schedule":{"timezone":"Asia/Kolkata","expiresAt":0,"hours":[-1],"minutes":[0,10,20,30,40,50],
                     "mdays":[-1],"months":[-1],"wdays":[2,3,4,5]}}
    found=network.get(endpoint,headers=headers,timeout=20)
    found.raise_for_status()
    old=[item for item in found.json()["jobs"] if item.get("url")==job["url"] and item.get("title")==job["title"]]
    if len(old)>1: raise RuntimeError("Multiple matching timers")
    if os.getenv("SCHEDULE_MODE","MORNING").upper()!="OVERNIGHT":
        if not old:
            print("No legacy timer found.")
            return
        job["enabled"]=False
    if old: endpoint+="/"+str(old[0]["jobId"])
    r=network.request("PATCH" if old else "PUT",endpoint,headers=headers,json={"job":job},timeout=20)
    r.raise_for_status()
    print("Legacy timer enabled." if job["enabled"] else "Legacy timer paused.")
if __name__=="__main__": schedule()
