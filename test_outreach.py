import unittest, tempfile, os, io, json, hmac, hashlib
from pathlib import Path
from datetime import datetime
from unittest.mock import patch,Mock
from fastapi.testclient import TestClient
from openpyxl import load_workbook
import app, engine as e, discovery as web, integrations as api

class Workflow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        def start(p):
            self.addCleanup(p.stop)
            return p.start()
        start(patch.dict(os.environ,{"LOCAL_STATE":str(Path(tmp.name)/"db.json")},clear=True))
        os.environ["EMAIL_ENABLED"]="YES"
        os.environ["HN_ENABLED"]="NO"
        os.environ["SCHEDULE_MODE"]="OVERNIGHT"
        os.environ["JOB_BOARDS"]="NO"
        self.clock=start(patch.object(e,"now",return_value=datetime(2026,12,29,8,tzinfo=e.IST)))
        self.mail=start(patch.object(api,"gmail_send",return_value={"threadId":"thread"}))
        self.inbox=start(patch.object(api,"inbox",return_value=[]))
        self.notice=start(patch.object(api,"notify",return_value="Telegram"))
        self.sync=start(patch.object(api,"sync"))
        self.db=e.fresh()
        self.db["settings"].update(osm=False,follow=True,auto=True)
        self.l=e.add(self.db,dict(name="Test Hotel",country="IN",industry="hotel",email="office@fictional.invalid"))
        e.discover(self.db)
        self.client=TestClient(app.app)
        self.auth={"Authorization":"Bearer "+app.password}
    def send(self):
        if not self.l["email"]: self.clock.return_value=self.clock.return_value.replace(hour=11)
        self.l.update(stage="Approved",permission="test request")
        os.environ["LIVE_SEND"]="YES"
        e.run(self.db,"send")
    def test_spacing_after_reload(self):
        self.clock.return_value=self.clock.return_value.replace(hour=18)
        self.send()
        l=e.add(self.db,dict(name="Second",country="IN",email="other@fictional.invalid"))
        e.draft(self.db,l,False)
        l.update(stage="Approved")
        e.save(self.db)
        db=e.load()
        due=db["email_session"]["due"]
        for delta,count in [(-1,1),(1,2)]:
            self.clock.return_value=datetime.fromtimestamp(due+delta,e.IST)
            with patch.object(e,"window",return_value=True),patch.object(e.time,"time",return_value=db["next_slot"]+1):
                e.dispatch(db)
                self.assertEqual(self.mail.call_count,count)
    def test_no_email_sheet(self):
        l=e.add(self.db,dict(name="Office",source="https://www.openstreetmap.org/node/777"))
        e.discover(self.db)
        e.discover(self.db)
        self.assertEqual(len(self.db["alerts"]),1)
        self.assertIn("node/777",self.db["alerts"][0])
        self.assertIn("NoEmail",load_workbook(io.BytesIO(api.excel(self.db))).sheetnames)
        self.assertTrue(e.outstanding(self.db,l))
        self.assertFalse(e.complete(l))
    def test_complete_email(self):
        self.l.update(phone="+14155550100")
        self.send()
        self.assertTrue(e.complete(self.l))
        self.assertFalse(e.outstanding(self.db,self.l))
        self.db["next_slot"]=0
        e.run(self.db,"send")
        self.mail.assert_called_once()
    def test_old_email_new_phone(self):
        self.send()
        new=e.add(self.db,dict(name="Test Hotel",email=self.l["email"].upper(),phone="+12025550101"))
        self.assertEqual(new["email"],"")
        self.assertEqual(new["phone"],"+12025550101")
    def advance(self,days):
        self.clock.return_value=datetime(2026,12,29,8,tzinfo=e.IST)+e.timedelta(days=days)
        self.db["next_slot"]=0
    def test_followup_seven_days(self):
        self.send()
        for days,count in ((5,1),(6,1),(7,2),(14,3),(21,4),(28,4)):
            self.advance(days)
            e.run(self.db,"send")
            self.assertEqual(self.mail.call_count,count)
        self.assertEqual(self.db["history"][-1]["kind"],"Follow-up")
    def test_auto_answer_only_once(self):
        self.send()
        e.receive(self.db,self.l,"How does this work?","msg1")
        self.advance(1)
        e.run(self.db,"send")
        self.assertEqual(self.db["history"][-1]["kind"],"Answer")
        e.receive(self.db,self.l,"Is there a cheaper option?","msg2")
        self.advance(7)
        e.run(self.db,"send")
        self.assertEqual(self.mail.call_count,2)
    def test_nudge_cancel(self):
        self.send()
        self.advance(7)
        for body in ("Not sure","Can I get a demo?","STOP"):
            e.receive(self.db,self.l,body,body)
            e.run(self.db,"send")
        self.mail.assert_called_once()
    def test_controls_persist(self):
        self.db.pop("conversation_version")
        self.db["settings"].update(auto=False,follow=False)
        upgraded=e.migrate(self.db)
        self.assertTrue(upgraded["settings"]["follow"])
        upgraded["settings"]["follow"]=False
        self.assertFalse(e.migrate(upgraded)["settings"]["follow"])
    def test_draft(self):
        self.assertIn("$50",self.l["draft"])
        self.assertEqual(self.l["service"],"Website development")
        self.assertIn("reservations",self.l["draft"])
    def test_automatic_email_queue(self):
        self.assertEqual(self.l["stage"],"Approved")
        self.assertFalse(self.l["permission"])
        self.l.update(stage="Review")
        os.environ["LIVE_SEND"]="YES"
        e.run(self.db,"send")
        self.mail.assert_called_once()
        self.advance(7)
        e.run(self.db,"send")
        self.assertEqual(self.mail.call_count,2)
        self.assertEqual(self.db["history"][-1]["kind"],"Follow-up")

    def test_held_and_suppressed(self):
        os.environ["LIVE_SEND"]="YES"
        app.update(self.db,{"cmd":"hold","id":self.l["id"]})
        e.run(self.db,"send")
        self.mail.assert_not_called()
        self.l["held"]=False
        self.db["suppress"].append(self.l["email"])
        e.run(self.db,"send")
        self.mail.assert_not_called()

    def test_drive(self):
        os.environ["STATE_ID"]="state"
        with patch.object(api,"upload") as upload:
            e.save(self.db)
            saved=json.loads(upload.call_args.args[1])
        with patch.object(api,"google") as google:
            google.return_value.json.return_value=saved
            self.assertEqual(e.load(),self.db)
    def test_dedupe(self):
        e.add(self.db,dict(name="Alternative",email=self.l["email"],phone="+919999999999"))
        self.assertEqual(len(self.db["leads"]),1)
        self.assertEqual(self.l["phone"],"+919999999999")
    def test_guard(self):
        self.l.update(stage="Approved",permission="")
        e.run(self.db,"send")
        self.mail.assert_not_called()
        os.environ["LIVE_SEND"]="YES"
        self.db["settings"]["paused"]=True
        e.run(self.db,"send")
        self.mail.assert_not_called()
        self.db["settings"]["paused"]=False
        e.run(self.db,"send")
        self.mail.assert_called_once()
    def test_reply(self):
        self.send()
        self.inbox.return_value=[{"id":"r1","threadId":"thread"}]
        with patch.object(api,"read_mail",return_value=(self.l["email"],"Can I get a demo?","<ref>",False)):
            e.run(self.db,"send")
            e.run(self.db,"send")
        self.assertEqual(self.l["stage"],"Handoff")
        self.assertEqual(self.mail.call_count,1)
        self.assertEqual(self.notice.call_count,1)
        self.assertIn("Can I get a demo?",self.notice.call_args.args[1])
    def test_negative(self):
        self.send()
        e.receive(self.db,self.l,"Not interested. Stop.","42")
        self.assertIn(self.l["email"],self.db["suppress"])
        self.assertEqual(self.l["stage"],"Closed")
        self.assertEqual(e.classify("Too expensive"),"Objection")
    def test_uncertain_send(self):
        self.mail.side_effect=TimeoutError
        self.send()
        e.run(self.db,"send")
        self.assertEqual(self.mail.call_count,1)
        self.assertEqual(self.l["stage"],"Check delivery")
    def test_website(self):
        self.l["website"]="https://agency.invalid"
        with patch.object(web,"fetch",return_value=('<title>Test</title><a href="mailto:info@agency.invalid">Mail</a><img src="a">',self.l["website"])):
            e.merge(self.l,*web.audit(self.l))
        e.draft(self.db,self.l,False)
        self.assertEqual(self.l["service"],"AI calling agent")
        self.assertIn("viewport",self.l["audit"])
        self.assertIn("info@agency.invalid",self.l["emails"])
    def test_private(self):
        for u in ("http://127.0.0.1","http://[::1]","file:///a","http://169.254.169.254"):
            with self.assertRaises(ValueError): web.public(u)
    def test_schedule(self):
        self.db["leads"].clear()
        self.db["last_run"]=""
        self.db["settings"]["osm"]=True
        self.db["settings"]["countries"]=["US"]
        mock=patch.object(web,"country_batch",return_value=([],""))
        mock.start()
        self.addCleanup(mock.stop)
        self.db["regions"]["US"]={"queue":[]}
        os.environ["XLSX_ID"]="x"
        for hour in (5,6,6,7,8,8,22):
            self.clock.return_value=datetime(2026,12,29,hour,tzinfo=e.IST)
            e.run(self.db,"tick")
            if hour==5: self.assertEqual(self.db["last_run"],"2026-12-29")
            self.assertEqual(len(self.db["reports"]),int(hour>=8))
        self.assertEqual(self.db["last_run"],"2026-12-29")
        self.assertEqual(len(self.db["reports"]),1)
        self.assertEqual(self.sync.call_count,1)
    def test_api(self):
        e.save(self.db)
        self.assertEqual(self.client.get("/api/data").status_code,401)
        self.assertEqual(self.client.post("/api/run/tick",headers=self.auth).status_code,401)
        self.assertEqual(self.client.post("/api/change",headers=self.auth,json={"cmd":"import","csv":"name,industry\n=2+2,agency"}).status_code,200)
        data=self.client.get("/api/export",headers=self.auth)
        book=load_workbook(io.BytesIO(data.content))
        self.assertEqual(book["Leads"]["A3"].data_type,"s")
        self.assertIn("Daily",book.sheetnames)
    def test_feed(self):
        with patch.object(web,"fetch",return_value=("<rss><channel><item><title>Website needed</title><link>https://example.org</link></item></channel></rss>","")):
            self.assertEqual(next(web.feed("url"))["name"],"Website needed")
    def test_pause_by_default(self):
        os.environ.pop("EMAIL_ENABLED")
        os.environ["LIVE_SEND"]="YES"
        e.run(self.db,"send")
        self.mail.assert_not_called()
        self.assertTrue(e.email_parked(self.db,self.l))
        self.assertFalse(e.waiting(self.db))
        self.assertTrue(self.l["draft"])
        self.assertNotIn("email_session",self.db)
        os.environ["EMAIL_ENABLED"]="YES"
        e.run(self.db,"send")
        self.mail.assert_called_once()

    def test_pause_conversations(self):
        self.send()
        self.advance(7)
        os.environ["EMAIL_ENABLED"]="NO"
        e.run(self.db,"send")
        self.assertFalse(self.l["followed"])
        e.receive(self.db,self.l,"How does this work?","mid")
        e.run(self.db,"send")
        self.assertFalse(self.l["answered"])
        self.mail.assert_called_once()

    def test_old_limit_replaced(self):
        start=e.session_start(e.now())
        self.db["email_session"]=dict(start=start.date().isoformat(),used=12,sent=11,target=30,due=0)
        plan=e.email_session(self.db)
        self.assertTrue(5<=plan["target"]<=10)
        self.assertFalse(e.email_ready(self.db))
        self.assertEqual(plan["used"],12)
if __name__=="__main__": unittest.main()


