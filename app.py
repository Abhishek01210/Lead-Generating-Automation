import asyncio, hashlib, hmac, secrets, json, threading, webbrowser, time
from pathlib import Path
from urllib.parse import quote
from fastapi import FastAPI, HTTPException, Request, BackgroundTasks
from fastapi.responses import FileResponse, Response, PlainTextResponse
import engine as e
from integrations import env
from zoneinfo import ZoneInfo

app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
lock=threading.Lock()
password=env("ADMIN_KEY") or secrets.token_urlsafe(24)
cron=env("CRON_KEY") or secrets.token_urlsafe(32)
if env("RENDER") and (not env("ADMIN_KEY") or not env("STATE_ID") or not env("GOOGLE_CREDENTIALS")):
    raise RuntimeError("Configure ADMIN_KEY, STATE_ID and GOOGLE_CREDENTIALS on Render")
busy=""
failure=""
def auth(req,key=password):
    if not secrets.compare_digest(req.headers.get("authorization","").encode(),("Bearer "+key).encode()):
        raise HTTPException(401,"Check access key")
@app.middleware("http")
async def protect(req,call_next):
    if int(req.headers.get("content-length","0"))>3000000: return Response(status_code=413)
    r=await call_next(req)
    r.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Content-Security-Policy":"default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-src https://www.google.com; frame-ancestors 'none'; base-uri 'none'","Referrer-Policy":"no-referrer"})
    return r
@app.get("/")
def home(): return FileResponse("index.html")
@app.get("/ui.js")
def js(): return FileResponse("ui.js",media_type="application/javascript")
@app.get("/health")
def health(): return {"ok":True}

@app.get("/api/data")
def state(request:Request):
    auth(request)
    with lock: db=e.load()
    for l in db["leads"].values():
        l["pending_reason"]=e.pending_reason(db,l)
        l["email_parked"]=e.email_parked(db,l)
        l["complete"]=e.complete(l)
        l["outstanding"]=e.outstanding(db,l)
    db["opportunities"]={k:v for k,v in db["opportunities"].items() if e.buyers.jobs_api.free_route(v)}
    db["buyer_links"]=e.buyers.links(db)
    db.pop("seen",None)
    db.pop("regions",None)
    db.pop("contacts",None)
    db["markets"]={code:e.web.NAMES[code] for code in e.DEFAULT}
    db["default_markets"]=e.DEFAULT
    db.update(morning_mode=e.api.morning_mode(),email_enabled=e.api.email_enabled(),maps_embed=env("MAPS_EMBED_KEY",""),live=env("LIVE_SEND")=="YES",drive=bool(env("STATE_ID")),failure=failure,
              notifications="Telegram" if env("TELEGRAM_TOKEN") else "Email" if e.api.email_enabled() and env("REPORT_EMAIL") else "Dashboard")
    return db
@app.get("/api/export")
def export(request:Request):
    auth(request)
    with lock: return Response(e.api.excel(e.load()),media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

queue_timer=None
def continue_queue(db):
    global queue_timer
    if e.api.morning_mode() or env("LIVE_SEND")!="YES" or db["settings"]["paused"] or e.available(db)<=0: return
    due=db.get("next_slot",0)
    def runnable(l):
        if e.queued(l) and not e.email_parked(db,l): return True
        job=e.conversation(db,l)
        return job and e.api.email_enabled()
    if not any(runnable(l) for l in db["leads"].values()): return
    current=time.time()
    earliest=max(current,due)
    if due<=current: due=current+120
    plan=db.get("email_session") if e.api.email_enabled() else None
    if plan and plan["used"]<plan["target"] and plan["due"]>current:
        due=max(earliest,min(due,plan["due"]))
    def resume():
        if not busy: work("send")
        else:
            timer=threading.Timer(5,resume)
            timer.daemon=True
            timer.start()
    if queue_timer: queue_timer.cancel()
    queue_timer=threading.Timer(max(.1,due-time.time()+.1),resume)
    queue_timer.daemon=True
    queue_timer.start()

def work(action):
    global busy,failure
    try:
        if action!="sync" and not e.active_day(): return
        with lock:
            db=e.load()
            e.run(db,action)
            if action in ("send","tick"): continue_queue(db)
        failure=""
    except Exception as ex: failure=type(ex).__name__+" during "+action+". Check configuration and logs."
    finally: busy=""

@app.get("/api/status")
def status(request:Request):
    auth(request)
    return {"busy":busy,"failure":failure}

@app.post("/api/run/{action}")
async def trigger(action:str,request:Request,background:BackgroundTasks):
    global busy
    if action=="tick": auth(request,cron)
    else: auth(request)
    if action not in ("tick","discover","poll","report","send","sync"): raise HTTPException(404)
    if action!="sync" and not e.active_day():
        if action=="tick": return {"skipped":"Off day"}
        raise HTTPException(409,"Automation runs Tuesday to Friday IST")
    if action=="tick" and e.api.morning_mode() and not e.morning.active(e.now()): return {"skipped":"Outside morning session"}
    if busy and action=="tick": return {"running":busy}
    if busy: raise HTTPException(409,"Run in progress")
    busy=action
    background.add_task(work,action)
    return {"queued":action}

def update(db,p):
    cmd=p.get("cmd")
    if e.waiting(db): db.update(empty_search_retry=0,batch_in_progress=True)
    if cmd=="settings":
        s=db["settings"]
        for k,v in p["settings"].items():
            if k=="countries": v=e.normalize(v)
            if k not in s or type(s[k])!=type(v) or len(str(v))>600: raise ValueError("Invalid setting")
            s[k]=v
        if not 1<=s["batch"]<=50 or not 0<=s["cap"]<=100: raise ValueError("Invalid limits")
        e.event(db,"Settings saved")
    elif cmd=="feed":
        if not p["url"].startswith("https://"): raise ValueError("HTTPS feed required")
        for row in list(e.web.feed(p["url"]))[:50]: e.buyers.record(db,row,e.stamp())
    elif cmd=="import":
        rows=list(e.web.read_csv(p["csv"]))
        if not rows or len(rows)>2000 or not rows[0].get("name"): raise ValueError("Provide 1–2000 rows with a name column")
        for row in rows:
            if row["timezone"]: ZoneInfo(row["timezone"])
            e.add(db,row)
        e.eligible(db)
    elif cmd=="buyer":
        e.buyers.update(db,p,e.stamp())
    elif cmd=="clear-alerts": db["alerts"]=[]
    else:
        l=db["leads"][p["id"]]
        if cmd=="timezone":
            value=p["timezone"].strip()
            ZoneInfo(value)
            l["timezone"]=value
        elif cmd=="close": e.close(db,l)
        elif cmd=="take": 
            if l["stage"]!="Closed": l["stage"]="Handoff"
        elif cmd=="hold":
            if l["stage"]=="Approved": l.update(stage="Review",held=True)
        elif cmd in ("edit","approve","redraft"):
            if l["stage"] not in ("Review","Approved","Research"): raise ValueError("Lead already processed")
            ZoneInfo(p["timezone"])
            email=p["email"].strip().lower()
            phone=e.number(p["phone"],l["country"])
            if email and not e.web.EMAIL.fullmatch(email): raise ValueError("Check email format")
            if cmd=="approve" and (email or phone) in db["contacts"]: raise ValueError("Destination already handled")
            if cmd=="redraft": l.pop("custom_draft",None)
            elif p["draft"].strip()!=l["draft"].strip(): l["custom_draft"]=True
            l.update(email=email,phone=phone,channel="email",timezone=p["timezone"],draft=p["draft"].strip()[:3000],stage="Review")
            e.merge(l,[email],[phone])
            l.update(email=email,phone=phone)
            if cmd=="redraft": e.draft(db,l)
            if cmd=="approve":
                l.pop("held",None)
                if not (email or phone) or not l["subject"]: raise ValueError("Add contact after research")
                if not email: raise ValueError("Email required")
                if email and "$50" not in l["draft"]: raise ValueError("Include the $50 starting price")
                if e.keys(l)&set(db["suppress"]): raise ValueError("Suppressed contact")
                l["stage"]="Approved"
        else: raise ValueError("Unknown action")
        e.event(db,cmd,l["name"],l["id"])

@app.post("/api/change")
def change(request:Request,p:dict):
    auth(request)
    with lock:
        db=e.load()
        try: update(db,p)
        except (KeyError,ValueError,TypeError) as ex: raise HTTPException(400,str(ex))
        e.save(db)
        if p.get("cmd")=="buyer" and e.active_day(): e.flush(db)
    return {"ok":True}

if __name__=="__main__":
    import uvicorn
    if not env("ADMIN_KEY"): print("Temporary dashboard key:",password,flush=True)
    def scheduler():
        last=""
        while True:
            t=e.now()
            due=(e.morning.active(t) and t.minute%10==5) if e.api.morning_mode() else t.minute%10==0
            if e.active_day() and due and last!=t.strftime("%Y%m%d%H%M") and not busy:
                last=t.strftime("%Y%m%d%H%M")
                work("tick")
            time.sleep(10)
    if env("LOCAL_SCHEDULE")=="YES": threading.Thread(target=scheduler,daemon=True).start()
    uvicorn.run(app,host="127.0.0.1",port=int(env("PORT","8765")),access_log=False)
