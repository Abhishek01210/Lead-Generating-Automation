from unittest import TestCase
from unittest.mock import Mock, patch
from datetime import datetime
import os
import engine as e
import providers,network
import integrations as api

class Campaign(TestCase):
    def setUp(self):
        env=patch.dict(os.environ,{},clear=True)
        env.start()
        os.environ["HN_ENABLED"]="NO"
        os.environ["SCHEDULE_MODE"]="OVERNIGHT"
        os.environ["JOB_BOARDS"]="NO"
        os.environ["EMAIL_ENABLED"]="YES"
        self.addCleanup(env.stop)
        self.db=e.fresh()
        self.l=e.add(self.db,dict(name="Beach Inn",industry="hotel",country="SG",email="a@fictional.invalid",phone="+6599999999"))
        self.l.update(status_site="No URL listed")
    def test_windows(self):
        for hour in range(24):
            local=datetime(2026,12,30,hour,tzinfo=e.ZoneInfo("Asia/Singapore"))
            with patch.object(e,"now",return_value=local.astimezone(e.IST)):
                self.assertEqual(e.window(self.l,"email"),hour in (7,8,18,19))
                self.assertFalse(e.window(self.l,"sms"))
    def test_off(self):
        for day in (26,27,28):
            with patch.object(e,"now",return_value=datetime(2026,12,day,8,tzinfo=e.IST)),patch.object(e,"poll") as poll:
                e.run(self.db,"tick")
                poll.assert_not_called()
                self.assertFalse(e.window(self.l,"email"))
    def test_retry(self):
        with patch.object(network.httpx,"request",side_effect=[Mock(status_code=429,headers={})]*3+[Mock(status_code=200)]) as req,patch.object(network.time,"sleep"):
            self.assertEqual(network.get("https://example.org").status_code,200)
            self.assertEqual(req.call_count,4)
    def test_proposals(self):
        with patch.object(api,"proposal_ai",side_effect=["Guests may call after hours. I could help them book online. Staff could confirm by email.","Want a booking page?"]) as ai:
            e.draft(self.db,self.l)
            self.assertEqual(ai.call_count,1)
            self.assertIn("book online",self.l["draft"])
            for text in (self.l["draft"],):
                self.assertNotIn("STOP",text)
                self.assertIn("$50",text)
    def test_existing(self):
        e.draft(self.db,self.l,False)
        e.eligible(self.db)
        self.assertEqual(self.l["stage"],"Approved")
        self.assertEqual(self.db["settings"]["cap"],100)
    def test_providers(self):
        os.environ.update(HUNTER_KEY="test",HUNTER_CALLS="1")
        self.l.update(website="https://test.invalid",emails=[])
        with patch.object(network,"get") as get:
            get.return_value.json.return_value={"data":{"emails":[{"type":"generic","value":"info@test.invalid"}]}}
            self.assertEqual(providers.hunter(self.db,self.l,"2026-12"),["info@test.invalid"])
            self.assertFalse(providers.hunter(self.db,self.l,"2026-12"))
            self.assertEqual(get.call_count,1)
        self.assertIn("google.com/maps/search",self.l["maps_link"])
    def test_country_filter(self):
        os.environ["FOURSQUARE_KEY"]="test"
        with patch.object(network,"get") as get:
            get.return_value.json.return_value={"results":[{"location":{"country":cc},"name":"Cafe"} for cc in ("SG","DE")]}
            self.assertEqual(len(list(providers.fetch("FOURSQUARE","SG",(1,103,2,104),1,2))),1)
    def test_overture(self):
        with patch.object(providers.shutil,"which",return_value="overturemaps"),patch.object(providers.subprocess,"run") as run:
            run.return_value.stdout=b'{"properties":{"names":{"primary":"My cafe"},"addresses":[{"country":"SG"}]},"geometry":{"coordinates":[103,1]}}'
            self.assertEqual(next(providers.overture("SG",(1,103,2,104),1))["name"],"My cafe")

    def test_import_reactivates_existing(self):
        import app
        e.draft(self.db,self.l,False)
        app.update(self.db,dict(cmd="import",csv="name,country,email,phone\nBeach Inn,SG,a@fictional.invalid,+6599999999"))
        self.assertEqual(self.l["stage"],"Approved")
        app.update(self.db,dict(cmd="hold",id=self.l["id"]))
        e.eligible(self.db)
        self.assertEqual(self.l["stage"],"Review")
    def test_migration(self):
        self.l.update(stage="Review",draft='An old offer. Reply STOP to opt out.')
        e.migrate(self.db)
        self.assertEqual(self.l["stage"],"Research")
        self.assertNotIn("STOP",self.l["draft"])
    def test_wake(self):
        import schedule_render
        os.environ.update(DASHBOARD_URL="https://example.invalid",CRON_KEY="test",CRONJOB_API_KEY="fake")
        with patch.object(network,"get") as jobs,patch.object(network,"request") as send,patch("builtins.print"):
            jobs.return_value.json.return_value={"jobs":[]}
            schedule_render.schedule()
            job=send.call_args.kwargs["json"]["job"]
            self.assertEqual(job["requestMethod"],1)
            self.assertEqual(job["schedule"]["wdays"],[2,3,4,5])
            self.assertEqual(job["schedule"]["minutes"],list(range(0,60,10)))
            self.assertEqual(job["extendedData"]["headers"]["Authorization"],"Bearer test")
    def test_queue_then_search(self):
        self.l.update(stage="Approved",permission="test",timezone="Asia/Kolkata")
        os.environ.update(LIVE_SEND="YES")
        clock=datetime(2026,12,30,8,tzinfo=e.IST)
        with patch.object(e,"now",return_value=clock),patch.object(e,"save"),patch.object(e,"discover") as search,patch.object(api,"gmail_send",return_value={"threadId":"1"}):
            e.run(self.db,"send")
            search.assert_called_once_with(self.db,scheduled=True)
    def test_daily_cap_and_off_day_local(self):
        self.db["settings"]["cap"]=2
        e.event(self.db,"Sent","sms")
        e.event(self.db,"Sent","email")
        self.assertEqual(e.available(self.db),0)
        self.l["timezone"]="America/New_York"
        with patch.object(e,"now",return_value=datetime(2026,12,29,5,tzinfo=e.IST)):
            self.assertFalse(e.window(self.l,"email"))

    def test_drive_bootstrap(self):
        import tempfile, json
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            previous=os.getcwd()
            try:
                os.chdir(tmp)
                Path("outreach.json").write_text(json.dumps(self.db))
                os.environ["GOOGLE_CREDENTIALS"]="test"
                created=[]
                def google(method,url,**kwargs):
                    r=Mock()
                    if method=="GET":
                        r.json.return_value={"files":[]}
                    else:
                        created.append(kwargs["json"])
                        r.json.return_value={"id":"file"+str(len(created))}
                    return r
                with patch.object(api,"google",side_effect=google),patch.object(api,"upload") as upload,patch("builtins.print"):
                    api.setup()
                self.assertEqual(created[0]["name"],"Lead Generating Automation")
                self.assertEqual(len(created),4)
                self.assertTrue(all(x["parents"]==["file1"] for x in created[1:]))
                self.assertEqual(json.loads(upload.call_args.args[1]),self.db)
                self.assertIn("STATE_ID=file2",Path(".env").read_text())
            finally:
                os.chdir(previous)

    def test_no_fixed_start_or_followup_wait(self):
        self.l.update(stage="Sent",email_sent="2026-12-29T22:10:00+05:30",permission="asked")
        os.environ["XLSX_ID"]="offline"
        with patch.object(e,"now",return_value=datetime(2026,12,30,0,10,tzinfo=e.IST)),patch.object(e,"save"),patch.object(api,"sync"),patch.object(e,"discover") as search:
            e.run(self.db,"tick")
            e.run(self.db,"tick")
            search.assert_called_once_with(self.db,scheduled=True)

    def test_current_batch_blocks_discovery(self):
        os.environ["XLSX_ID"]="offline"
        with patch.object(e,"now",return_value=datetime(2026,12,30,6,tzinfo=e.IST)),patch.object(e,"save"),patch.object(api,"sync"),patch.object(e,"discover") as search:
            for stage in ("Review","Approved","Sending","Check delivery"):
                self.l.update(stage=stage)
                e.run(self.db,"tick")
                e.run(self.db,"discover")
                search.assert_not_called()
            self.l.update(stage="Sent",email_sent=e.stamp())
            e.run(self.db,"tick")
            search.assert_called_once_with(self.db,scheduled=True)

    def test_same_instant_different_recipients(self):
        # At 12:30 UTC in December it is 07:30 New York, 04:30 LA, 12:30 London.
        ny=e.add(self.db,dict(name="NY",country="United States",city="New York"))
        la=e.add(self.db,dict(name="LA",country="US",region="California"))
        london=e.add(self.db,dict(name="London",country="UK"))
        with patch.object(e,"now",return_value=datetime(2026,12,30,18,tzinfo=e.IST)):
            self.assertTrue(e.window(ny,"email"))
            self.assertFalse(e.window(la,"email"))
            self.assertFalse(e.window(london,"sms"))
            self.assertFalse(e.window(london,"email"))
        with patch.object(e,"now",return_value=datetime(2026,7,1,18,tzinfo=e.IST)):
            self.assertTrue(e.window(ny,"email"))
            self.assertEqual(e.now().astimezone(e.ZoneInfo(ny["timezone"])).hour,8)

    def test_unknown_location_held(self):
        us=e.add(self.db,dict(name="Unknown",country="USA",email="time@fictional.invalid"))
        us.update(stage="Approved",permission="requested")
        self.assertFalse(us["timezone"])
        self.assertIn("time zone",e.pending_reason(self.db,us))
        self.assertFalse(e.window(us,"email"))
        us.update(source="Apollo / 42",city="Los Angeles",timezone="America/New_York")
        self.db["schedule_version"]=2
        e.migrate(self.db)
        self.assertEqual(us["timezone"],"America/Los_Angeles")
    def test_exclusions(self):
        for stage in ["Closed","Handoff","Duplicate"]:
            self.l["stage"]=stage
            self.assertFalse(e.waiting(self.db))
        self.l.update(stage="Review",email="",phone="")
        self.assertFalse(e.waiting(self.db))
    def test_finish_before_six(self):
        self.l.update(stage="Approved",permission="requested")
        os.environ.update(LIVE_SEND="YES")
        self.db["empty_search_retry"]=float("inf")
        self.db["settings"]["cap"]=1
        # Singapore is at 07:30 when the IST clock reads 05:00.
        with patch.object(e,"now",return_value=datetime(2026,12,30,5,tzinfo=e.IST)),patch.object(e,"save"),patch.object(e,"discover") as search,patch.object(api,"gmail_send",return_value={"threadId":"1"}) as mail:
            e.run(self.db,"send")
            mail.assert_called_once()
            search.assert_called_once_with(self.db,scheduled=True)

    def test_coordinate_zone(self):
        from countries import zone
        import sys
        module=Mock()
        module.get_tz.return_value="America/Phoenix"
        with patch.dict(sys.modules,{"tzfpy":module}):
            self.assertEqual(zone("US",33.45,-112.07),"America/Phoenix")
            module.get_tz.assert_called_once_with(-112.07,33.45)

    def test_session_boundaries(self):
        start=datetime(2026,12,29,17,30,tzinfo=e.IST)
        for minutes,active in ((-1,False),(0,True),(390,True),(899,True),(900,False)):
            self.assertEqual(e.session_start(start+e.timedelta(minutes=minutes)),start if active else None)
        self.assertIsNone(e.session_start(datetime(2027,1,2,1,tzinfo=e.IST)))

    def test_complete_sessions_and_rollover(self):
        import json
        start=datetime(2026,12,29,17,30,tzinfo=e.IST)
        os.environ["LIVE_SEND"]="YES"
        for target in (5,7,10):
            db=e.fresh()
            with patch.object(e.random,"randint",side_effect=[target,8]) as draw,patch.object(e,"now",return_value=start) as clock,patch.object(e,"save"),patch.object(api,"gmail_send",return_value={"threadId":"abc"}) as mail,patch.object(e,"window",return_value=True),patch.object(e.time,"time",side_effect=lambda:clock.return_value.timestamp()):
                for i in range(target+1):
                    l=e.add(db,dict(name=str(i),email=str(i)+"@fictional.invalid",country="AE"))
                    e.draft(db,l,False)
                e.eligible(db)
                for i in range(target):
                    if i:
                        clock.return_value=datetime.fromtimestamp(db["email_session"]["due"]-1,e.IST)
                        e.dispatch(db)
                        self.assertEqual(mail.call_count,i)
                        clock.return_value+=e.timedelta(seconds=1.001)
                    e.dispatch(db)
                    self.assertEqual(mail.call_count,i+1)
                    db=json.loads(json.dumps(db))
                    self.assertAlmostEqual(db["email_session"]["gap"],54000/target)
                self.assertEqual(db["email_session"]["sent"],target)
                self.assertTrue(e.waiting(db))
                clock.return_value=start+e.timedelta(minutes=899)
                e.dispatch(db)
                self.assertEqual(mail.call_count,target)
                draw.assert_called_once_with(5,10)
                clock.return_value=start+e.timedelta(days=1)
                e.dispatch(db)
                self.assertEqual(mail.call_count,target+1)
                self.assertEqual(db["email_session"]["target"],8)
                self.assertFalse(e.waiting(db))

    def test_local_window_during_daytime_ist(self):
        self.l.update(stage="Approved",timezone="Europe/London")
        os.environ["LIVE_SEND"]="YES"
        with patch.object(e,"now",return_value=datetime(2026,12,30,13,30,tzinfo=e.IST)),patch.object(e,"save"),patch.object(api,"gmail_send") as mail:
            self.assertTrue(e.window(self.l,"email"))
            e.dispatch(self.db)
            mail.assert_not_called()
            self.assertTrue(e.queued(self.l))

    def test_no_compression_after_delay(self):
        start=datetime(2026,12,29,17,30,tzinfo=e.IST)
        with patch.object(e,"now",return_value=start) as clock:
            self.assertTrue(e.reserve_email(self.db))
            clock.return_value+=e.timedelta(minutes=181)
            e.email_result(self.db,True)
            clock.return_value+=e.timedelta(seconds=299)
            self.assertFalse(e.reserve_email(self.db))
            clock.return_value+=e.timedelta(seconds=1)
            self.assertTrue(e.reserve_email(self.db))

    def test_previous_version_and_discovery_share_budget(self):
        start=datetime(2026,12,29,17,30,tzinfo=e.IST)
        with patch.object(e,"now",return_value=start) as clock,patch.object(e.random,"randint",return_value=7) as draw:
            e.event(self.db,"Sent","email")
            e.event(self.db,"Sent","sms")
            clock.return_value+=e.timedelta(minutes=12)
            self.assertFalse(e.email_ready(self.db))
            self.assertEqual(self.db["email_session"]["used"],1)
            self.db["settings"]["osm"]=False
            with patch.object(e,"save"),patch.object(api,"proposal_ai",return_value=""):
                e.discover(self.db)
            self.assertFalse(e.email_ready(self.db))
            draw.assert_called_once()
