import unittest
from unittest.mock import patch,Mock
from zoneinfo import ZoneInfo
import app
import engine as e
import discovery as web
from countries import DEFAULT,MARKETS,normalize,itinerary

class CountrySearch(unittest.TestCase):
    def setUp(self):
        no_web=patch.dict(web.os.environ,HN_ENABLED="NO",JOB_BOARDS="NO")
        no_web.start()
        self.addCleanup(no_web.stop)
    def test_user_agent_on_wire(self):
        import h11
        for contact in ("", "   ", " https://example.org ", "x\r\ny"):
            with patch.dict(web.os.environ, CONTACT_URL=contact):
                value=web.user_agent()
                request=h11.Request(method="GET",target="/",headers=[("Host","localhost"),("User-Agent",value)])
                wire=h11.Connection(h11.CLIENT).send(request)
                self.assertIn(b"OutreachResearch/1.0",wire)
                self.assertEqual(value,value.strip())
    def test_defaults(self):
        self.assertEqual(len(DEFAULT),18)
        self.assertEqual(set(DEFAULT),set("US GB CH AU CA DE NL IE LU FR SG AT BE FI KW BH OM AE".split()))
        for k in DEFAULT:
            ZoneInfo(MARKETS[k][1])
            self.assertGreater(len(itinerary(k)),1)
            for a,b,c,d in itinerary(k):
                self.assertTrue(-90<=a<c<=90 and -180<=b<d<=180)
    def test_validation(self):
        self.assertEqual(normalize("UAE,United States,UK,USA,AE"),["AE","US","GB"])
        for val in ([],["Dubai"],["XX"],["AE);"],False):
            with self.assertRaises(ValueError): normalize(val)
    def test_migrate(self):
        data=e.migrate({"settings":{"city":"Dehradun","bbox":"1,2,3,4","country":"IN","cap":3},"leads":{"kept":{}}})
        self.assertEqual(data["settings"]["countries"],DEFAULT)
        self.assertEqual(data["settings"]["cap"],3)
        self.assertIn("kept",data["leads"])
        self.assertNotIn("bbox",data["settings"])
    def test_boundary(self):
        x={"type":"node","lat":25.2,"lon":55.27,"tags":{"name":"Sample","shop":"bakery","phone":"+971123456789"},"id":1}
        r=Mock()
        r.json.return_value={"elements":[{"type":"area","id":123},x,x|{"tags":x["tags"]|{"addr:country":"OM"}}]}
        with patch.object(web.httpx,"post",return_value=r) as call:
            rows,_=web.overpass("AE",itinerary("AE")[0],100)
            q=call.call_args.kwargs["data"]["data"]
            self.assertIn('["ISO3166-1"="AE"]',q)
            self.assertIn("(area.nation)",q)
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["country"],"AE")
            self.assertEqual(rows[0]["city"],"")
            r.json.return_value={"elements":[x]}
            with self.assertRaises(RuntimeError): web.overpass("AE",itinerary("AE")[0],100)
    def test_all_then_single(self):
        db=e.fresh()
        def fake(code,tile,limit):
            return [dict(name="Shop",country=code,phone="+971123456789",industry="bakery")],False
        with patch.object(web,"overpass",side_effect=fake) as op,patch.object(e,"save"),patch.object(e.time,"sleep"),patch.object(e.api,"proposal_ai",return_value=""):
            e.discover(db)
            self.assertEqual(set(x.args[0] for x in op.call_args_list),set(DEFAULT))
            self.assertEqual(len(db["leads"]),18)
            app.update(db,dict(cmd="settings",settings=dict(countries=["AE"])))
            e.discover(db)
            self.assertEqual(op.call_count,19)
            self.assertEqual(op.call_args.args[0],"AE")
            self.assertNotEqual(op.call_args.args[1],itinerary("AE")[0])
            self.assertEqual(db["regions"]["US"]["cursor"],1)
            self.assertEqual(len(db["leads"]),18)
    def test_fill_to_cap(self):
        db=e.fresh()
        db["settings"].update(countries=["US","GB"],batch=100)
        rows=[dict(name="Shop "+str(i),country="US",phone="+19123456%03d"%i) for i in range(120)]
        with patch.object(web,"overpass",side_effect=[(rows,False),([],False)]),patch.object(e,"save"),patch.object(e.time,"sleep"),patch.object(e.api,"proposal_ai",return_value=""):
            e.discover(db)
            self.assertEqual(len(db["leads"]),50)
            self.assertEqual(len(db["regions"]["US"]["queue"]),25)
    def test_failed_country(self):
        db=e.fresh()
        db["settings"]["countries"]=["CH","LU"]
        with patch.object(web,"overpass",side_effect=[TimeoutError(),([],False)]),patch.object(e,"save"),patch.object(e.time,"sleep"):
            e.discover(db)
            self.assertIn("TimeoutError",db["country_results"][0]["issue"])
            self.assertFalse(db["country_results"][1]["issue"])
    def test_split_and_resume(self):
        state={}
        with patch.object(web,"overpass",return_value=([],True)) as op:
            for i in range(3): web.country_batch("US",state,10,False)
            self.assertEqual(len(state["subtiles"]),11)
            self.assertEqual(op.call_args.args[1],web.split(itinerary("US")[0])[0])
