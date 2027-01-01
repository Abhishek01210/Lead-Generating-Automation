import os,time
from unittest import TestCase
from unittest.mock import patch,Mock
from datetime import datetime, timezone
import buyers as b,engine as e,integrations as api,app

class Buyers(TestCase):
    def setUp(self):
        env=patch.dict(os.environ,{"HN_ENABLED":"NO","JOB_BOARDS":"NO"},clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.db=e.fresh()
        self.stamp=e.stamp()
        self.row=dict(source="https://www.reddit.com/r/sample/comments/123",
            name="Hiring an n8n expert. Budget $500",description="Comment with proposals",native="reddit",channel="Reddit",community="sample",author="buyer",parent="t3_123",received=time.time())
    def test_match(self):
        for query in ["Our agency needs a white label partner","Hiring a Python developer","We need website redesign","Can anyone recommend a voice agent?","Looking for an AI chatbot","Need a CRM integration","Seeking a full stack developer"]:
            self.assertTrue(b.analyze(query),query)
        for text in ["[For hire] Python developer","Hiring a cook","I offer workflow automation","Looking for work as a web designer"]:
            self.assertFalse(b.analyze(text))
    def test_duplicate(self):
        x=b.record(self.db,self.row,self.stamp)
        self.assertEqual(x["budget"],"$500")
        self.assertIn("n8n",x["draft"])
        self.assertFalse(b.record(self.db,self.row,self.stamp))
        self.assertFalse(b.record(self.db,self.row|dict(source="javascript:alert()"),self.stamp))
        self.assertIn("Opportunities",api.sheets(self.db))
    def test_handoff(self):
        x=b.record(self.db,self.row,self.stamp)
        b.mark(x,x["draft"])
        for _ in range(2): b.response(self.db,x,"Yes, send a quote","one",self.stamp)
        self.assertEqual(x["stage"],"Handoff")
        self.assertEqual(len(x["history"]),2)
        self.assertIn("send a quote",self.db["alerts"][0])
        self.assertNotIn(x["draft"],self.db["alerts"][0])
    def test_objection_then_decline(self):
        x=b.record(self.db,self.row,self.stamp)
        b.response(self.db,x,"Too expensive","1",self.stamp)
        self.assertEqual(x["stage"],"Clarification")
        b.mark(x,x["next"])
        b.response(self.db,x,"Too expensive","2",self.stamp)
        self.assertNotIn("next",x)
        b.response(self.db,x,"Not interested","3",self.stamp)
        self.assertEqual(x["stage"],"Closed")
    def test_reddit(self):
        x=b.record(self.db,self.row,self.stamp)
        self.db["social_ready"]=["reddit"]
        with patch.object(b,"reddit",return_value={"json":{"errors":[],"data":{"things":[{"data":{"name":"t1_response"}}]}}}) as api_call:
            def send(): b.deliver(self.db,self.stamp,Mock(),e.error)
            send()
            os.environ.update(LIVE_SEND="YES",SOCIAL_SEND="YES")
            send()
            api_call.assert_not_called()
            os.environ.update(REDDIT_ALLOWED="sample")
            send()
            self.assertEqual(x["stage"],"Sent")
            api_call.assert_called_once()
            api_call.return_value={"data":{"children":[{"data":dict(name="t1_answer",parent_id="t1_response",author="buyer",body="Yes, interested")} ]}}
            os.environ["REDDIT_TOKEN"]="dummy"
            b.poll(self.db,self.stamp,e.error)
            self.assertEqual(x["stage"],"Handoff")
    def test_messenger(self):
        os.environ.update(LIVE_SEND="YES",SOCIAL_SEND="YES",FB_PAGE_TOKEN="demo",FB_PAGE_ID="12")
        m=dict(id="one",message="Need a website for my restaurant",created_time=datetime.now(timezone.utc).isoformat())
        m["from"]=dict(id="34",name="Customer")
        inbox={"data":[dict(id="thread",messages={"data":[m]})]}
        with patch.object(b,"graph",side_effect=[inbox,{"message_id":"abc"},inbox]) as call:
            b.poll(self.db,self.stamp,e.error)
            b.deliver(self.db,self.stamp,Mock(),e.error)
            b.poll(self.db,self.stamp,e.error)
            x=next(iter(self.db["opportunities"].values()))
            self.assertEqual(x["stage"],"Sent")
            self.assertEqual(len(x["history"]),2)
            self.assertEqual(call.call_args_list[1].kwargs["json"]["recipient"]["id"],"34")
    def test_index_sources(self):
        os.environ.update(BRAVE_KEY="test",BRAVE_CALLS="3")
        with patch.object(b,"brave",return_value=[]) as search:
            b.scan(self.db,50,self.stamp,e.error)
            b.scan(self.db,50,self.stamp,e.error)
            self.assertEqual(search.call_count,3)
            self.assertEqual({c.args[1] for c in search.call_args_list},{"Facebook Groups","Reddit","Agency partnerships"})
            self.assertEqual(search.call_count,3)
    def test_shared_cap(self):
        os.environ.update(BUYER_FEEDS="https://feed.invalid")
        self.db["settings"]["countries"]=["AE"]
        rows=[self.row|dict(source="https://example.org/"+str(i)) for i in range(18)]
        shops=[dict(name=str(i),country="AE",phone="+971555555"+str(i)) for i in range(60)]
        with patch.object(b.discovery,"feed",return_value=rows),patch.object(e.web,"country_batch",return_value=(shops,"")),patch.object(e,"save"):
            e.discover(self.db)
        self.assertEqual(len(self.db["leads"]),32)
        self.assertEqual(len(self.db["opportunities"]),18)
    def test_migration(self):
        self.db["settings"]["batch"]=100
        l=e.add(self.db,dict(name="Test",phone="+12345678901"))
        l.update(channel="sms",stage="Manual SMS",sms_copy="old")
        self.db["alerts"]=["Manual SMS | test"]
        db=e.migrate(self.db)
        self.assertEqual(db["settings"]["batch"],50)
        self.assertFalse(db["alerts"])
        self.assertNotIn("sms_copy",l)
        self.assertFalse(hasattr(api,"sms"))
        with self.assertRaises(ValueError):app.update(db,dict(cmd="settings",settings=dict(batch=51)))


    def test_manual_post_and_response(self):
        app.update(self.db,dict(cmd="buyer",operation="add",url="https://agency.example.org/posts/sample",title="Seeking a software developer",text="Need a CRM integration"))
        item=next(iter(self.db["opportunities"].values()))
        app.update(self.db,dict(cmd="buyer",operation="sent",key=item["id"],text="Can I show you a demo?"))
        app.update(self.db,dict(cmd="buyer",operation="reply",key=item["id"],text="Yes please"))
        self.assertEqual(item["stage"],"Handoff")
        self.assertIn("Yes please",self.db["alerts"][0])
    def test_no_public_invitation(self):
        x=b.record(self.db,self.row|{"description":"Private messages only"},self.stamp)
        os.environ.update(LIVE_SEND="YES",SOCIAL_SEND="YES",REDDIT_ALLOWED="sample")
        self.db["social_ready"]=["reddit"]
        with patch.object(b,"reddit") as post:
            b.deliver(self.db,self.stamp,Mock(),e.error)
            post.assert_not_called()
        self.assertEqual(x["stage"],"Draft")
