import re, unittest
from unittest.mock import patch
import fit, buyers, engine, job_sources, morning
class Fit(unittest.TestCase):
    def setUp(self):
        self.l=dict(name="West Clinic",industry="dentist",description="",status_site="Checked",booking_link=False,forms=0,audit="No mobile viewport tag in homepage HTML")
    def test_contacts(self):
        a=fit.assess(self.l)
        b=fit.assess(self.l|dict(email="a@test.com",phone="123456789",description="Extra details"))
        self.assertEqual(a["score"],b["score"])
        self.assertGreater(a["score"],fit.assess(self.l|dict(booking_link=True,forms=1,audit=""))["score"])
        self.assertIn("booking",a["fit_reason"])
    def test_service(self):
        d=fit.render(self.l)
        self.assertEqual(d["service"],"AI calling agent")
        self.assertIn("homepage",d["draft"])
        self.assertIn("calendar",d["draft"])
        self.assertIn("$50",d["draft"])
        self.assertEqual(len(re.findall(r"[.!?](?:\s|$)",d["draft"])),6)
        self.assertEqual(d,fit.render(self.l,"You are losing 50% of calls. Buy today. Click now."))
    def test_old_saved(self):
        db=engine.fresh()
        l=engine.add(db,dict(name="Bakery",country="GB",email="orders@bakery.test"))
        l.update(stage="Approved",draft="Old",score=99)
        engine.migrate(db)
        self.assertNotEqual(l["score"],99)
        self.assertIn("$50",l["draft"])
        self.assertEqual(l["stage"],"Approved")
    def test_routes(self):
        for url in ("https://www.upwork.com/a","https://freelancer.com/a","https://www.peopleperhour.com/jobs","https://contra.com/a","https://weworkremotely.com/1","https://other.org/?dest=https%3A%2F%2Fupwork.com%2F"):
            self.assertFalse(job_sources.free_route(dict(url=url)))
        self.assertTrue(job_sources.free_route(dict(title="Hiring a freelancer for Python",url="https://wellfound.com/jobs/1")))
        self.assertFalse(job_sources.free_route(dict(description="Buy credits to apply")))
    def test_legacy_backlog(self):
        db=engine.fresh()
        old=dict(url="https://upwork.com/old",channel="Upwork",id="old",score=100,created=engine.stamp(),stage="Draft")
        db["opportunities"]["old"]=old
        db["morning"]=dict(sent=0,items=[["opportunities","old"]])
        db["alerts"]=["Python developer\n"+old["url"]]
        new=engine.migrate(db)
        self.assertEqual(new["alerts"],[])
        self.assertEqual(new["morning"]["items"],[])
        self.assertFalse(list(morning.platforms(new,engine.now())))

