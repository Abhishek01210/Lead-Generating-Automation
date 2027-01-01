"""Retry explicit rate limits only. Never replay ambiguous network failures."""
import httpx, time
from contextvars import ContextVar
from contextlib import contextmanager
_limit=ContextVar("research_limit",default=None)
@contextmanager
def budget(seconds):
    token=_limit.set(time.monotonic()+max(0,seconds))
    try: yield
    finally: _limit.reset(token)

def check(seconds=0):
    limit=_limit.get()
    if limit is not None and time.monotonic()+seconds>=limit:
        raise TimeoutError("Research time reserved for delivery")

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

def backoff(response,attempt):
    delay=2**(attempt+1)
    raw=response.headers.get("Retry-After","")
    if raw.isdigit(): delay=max(delay,int(raw))
    elif raw:
        try: delay=max(delay,(parsedate_to_datetime(raw)-datetime.now(timezone.utc)).total_seconds())
        except (ValueError,TypeError,OverflowError): pass
    check(delay)
    time.sleep(delay)

def request(method,url,**kwargs):
    for attempt in range(4):
        if _limit.get() is not None and not url.startswith(("https://www.googleapis.com/upload/","https://oauth2.googleapis.com/")):
            check()
            kwargs["timeout"]=min(kwargs.get("timeout",20),max(0.1,_limit.get()-time.monotonic()))
        r=httpx.request(method,url,**kwargs)
        if r.status_code!=429 or attempt==3: return r
        backoff(r,attempt)
def get(url,**kw): return request("GET",url,**kw)
def post(url,**kw): return request("POST",url,**kw)
Client=httpx.Client
URL=httpx.URL
