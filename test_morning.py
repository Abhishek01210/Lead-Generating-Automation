import unittest, os, json
from unittest.mock import patch, Mock
from datetime import datetime
import engine as e, morning, buyers, integrations as api

class Morning(unittest.TestCase):
    def setUp(self):
        env=patch.dict(os.environ,{"EMAIL_ENABLED":"YES","LIVE_SEND":"YES","SOCIAL_SEND":"YES"},clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.clock=datetime(2026,12,30,7,45,tzinfo=e.IST)
        self.db=e.fresh()
        for i in range(9):
            l=e.add(self.db,dict(name="Studio "+str(i),email=f"hello{i}@studio{i}.test",country="AE",industry="agency"))
            e.draft(self.db,l,False)
            l["score"]=i*10
        for channel in ("Reddit","Hacker News","Facebook Groups"):
            for i in range(4):
                buyers.record(self.db,dict(name="Need a Python developer",channel=channel,source=f"https://example.org/{channel.replace(' ','')}/{i}"),self.clock.isoformat(),notify=False)
    def test_rank(self):
        self.db["contacts"]["hello8@studio8.test"]="sent"
        self.db["suppress"].append("hello7@studio7.test")
        self.assertEqual([x["score"] for x in morning.shortlist(e,self.db)],[60,50,40,30,20])
        self.assertEqual(len(list(morning.platforms(self.db,self.clock))),6)
    def test_window(self):
        for h,m,ok in [(7,44,False),(7,45,True),(8,44,True),(8,45,False),(17,30,False)]:
            self.assertEqual(morning.active(self.clock.replace(hour=h,minute=m)),ok)
        self.assertFalse(morning.active(self.clock.replace(day=28)))
        self.assertFalse(api.email_enabled())
    def test_restart(self):
        with patch.object(e,"now",return_value=self.clock),patch.object(e,"save"),patch.object(e,"discover") as search,patch.object(buyers,"poll"),patch.object(api,"sync"),patch.object(api,"notify",side_effect=["Telegram",TimeoutError()]) as notify,patch.object(api,"gmail_send") as mail,patch.object(buyers,"deliver") as social:
            e.run(self.db,"tick")
            self.assertEqual(self.db["morning"]["sent"],1)
            self.assertIn("hello8@",notify.call_args_list[0].args[1])
            db=e.migrate(json.loads(json.dumps(self.db)))
            notify.side_effect=None
            notify.return_value="Telegram"
            e.run(db,"tick")
            e.run(db,"tick")
            self.assertEqual(db["morning"]["sent"],11)
            self.assertEqual(notify.call_count,12)
            self.assertEqual(len(morning.shortlist(e,db)),4)
            self.assertEqual(len(list(morning.platforms(db,self.clock))),6)
            search.assert_called_once()
            mail.assert_not_called()
            social.assert_not_called()
    def test_old_settings(self):
        db=e.migrate({"settings":{"paused":True,"osm":False,"batch":100}})
        self.assertTrue(db["settings"]["osm"])
        self.assertFalse(db["settings"]["paused"])
        self.assertEqual(db["settings"]["batch"],50)
    def test_real_discovery_separate_alerts(self):
        os.environ.update(HN_ENABLED="NO",JOB_BOARDS="NO",BUYER_FEEDS="https://example.org/feed")
        db=e.fresh()
        db["settings"]["countries"]=["AE"]
        feed=[dict(name="Hiring Python developer",source="https://example.org/"+str(i)) for i in range(11)]
        rows=[dict(name="Shop "+str(i),country="AE",email="me@shop"+str(i)+".test") for i in range(60)]
        with patch.object(e,"now",return_value=self.clock),patch.object(e,"save"),patch.object(e.web,"country_batch",return_value=(rows,"")),patch.object(e.web,"feed",return_value=feed),patch.object(api,"sync"),patch.object(api,"notify",return_value="Telegram") as notify:
            e.run(db,"tick")
            self.assertEqual(len(db["leads"]),48)
            self.assertEqual(len(db["opportunities"]),2)
            self.assertEqual(notify.call_count,7)
            self.assertEqual(len(db["alerts"]),0)

