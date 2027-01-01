import os,unittest
from unittest.mock import patch,Mock
import buyers, job_sources as jobs, engine, integrations

class Alerts(unittest.TestCase):
    def setUp(self):
        p=patch.dict(os.environ,{"HN_ENABLED":"NO","JOB_BOARDS":"YES"},clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.db=engine.fresh()
    def test_api_formats(self):
        for label,fields in {
            "Himalayas":dict(title="LLM Engineer",guid="https://himalayas.app/jobs/example"),
            "Arbeitnow":dict(title="QA Engineer",url="https://arbeitnow.com/a"),
            "Working Nomads":dict(title="Software Developer",url="https://workingnomads.com/a"),
            "Ashby":dict(title="AI Engineer",jobUrl="https://jobs.ashbyhq.com/a"),
            "Lever":dict(text="Data Engineer",hostedUrl="https://jobs.lever.co/a"),
            "Greenhouse":dict(title="Machine Learning Engineer",absolute_url="https://boards.greenhouse.io/a")
        }.items():
            with self.subTest(label=label),patch.object(jobs.network,"get") as req:
                url,key=(jobs.API|jobs.ATS)[label]
                req.return_value.json.return_value={key:[fields]} if key else [fields]
                row=next(jobs.rows(label,url,key))
                item=buyers.record(self.db,row,engine.stamp())
                self.assertEqual(item["stage"],"Job")
                notice=self.db["alerts"][-1]
                self.assertIn(label,notice)
                self.assertTrue(notice.endswith(item["url"]))
                self.assertLessEqual(len(notice.splitlines()),3)
                self.assertNotIn("$50",notice)
    def test_rss(self):
        with patch.object(jobs.discovery,"feed",return_value=[dict(name="Django developer",source="https://example.org/post"),dict(name="Sales manager"),dict(name="QA Engineer",published="2010-01-01")]):
            self.assertEqual(len(list(jobs.rows("Python.org","test",""))),1)
    def test_telegram(self):
        os.environ.update(TELEGRAM_TOKEN="dummy",TELEGRAM_CHAT="me")
        with patch.object(integrations.httpx,"post") as post:
            integrations.notify(self.db,"Python developer\nhttps://example.org/1")
            payload=post.call_args.kwargs["json"]
            self.assertTrue(payload["link_preview_options"]["is_disabled"])
            self.assertEqual(len(payload["text"].splitlines()),2)
    def test_reply_permalink(self):
        x=buyers.record(self.db,dict(name="Seeking Python developer",description="Need a script\nhttps://external.invalid",native="reddit",source="https://www.reddit.com/r/demo/comments/abc/test/",channel="Reddit"),engine.stamp())
        buyers.response(self.db,x,"Yes, send a quote\nhttps://external.invalid","t1_123",engine.stamp())
        notice=self.db["alerts"][0]
        self.assertNotIn("external",notice)
        self.assertTrue(notice.endswith("/test/123/"))
        self.assertEqual(notice.count("https://"),1)
    def test_fair_rotation(self):
        def posts(tag):
            return [dict(name="Python developer",source=f"https://example.org/{tag}/{i}",channel=tag,job=True) for i in range(65)]
        with patch.object(jobs,"boards",return_value=[("a",posts("a")),("b",posts("b"))]):
            self.assertEqual(buyers.scan(self.db,50,engine.stamp(),engine.error),50)
            self.assertEqual(sum(x["channel"]=="b" for x in self.db["opportunities"].values()),25)
    def test_reddit_search(self):
        os.environ.update(REDDIT_TOKEN="dummy",JOB_BOARDS="NO")
        row=dict(title="Hiring Python developer",selftext="Budget $300",permalink="/r/sample/comments/11/test/",name="t3_11",subreddit="sample",author="test",created_utc=1)
        with patch.object(buyers,"reddit",return_value={"data":{"children":[{"data":row}]}}):
            self.assertEqual(buyers.scan(self.db,50,engine.stamp(),engine.error),1)
            self.assertEqual(len(self.db["alerts"]),1)
            self.assertIn("https://www.reddit.com/r/sample/comments/11/test/",self.db["alerts"][0])

