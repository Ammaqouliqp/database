import concurrent.futures
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from api import create_app
from ride_store import DomainError, RideStore, fare_for


class RideTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"rides.db"
        self.store=RideStore(self.path)
        self.store.initialize()
        self.p=self.store.provision("100000001","Passenger","passenger",100000)
        self.d=self.store.provision("200000001","Driver","driver",plate="DEMO-1",model="Demo")
        self.other=self.store.provision("200000002","Other driver","driver",plate="DEMO-2",model="Demo")

    def tearDown(self):
        self.temp.cleanup()

    def request(self):
        return self.store.request(self.p["id"],"Origin","Destination",1000)

    def test_integer_fare(self):
        self.assertEqual(fare_for(1000),13500)
        self.assertEqual(fare_for(1001),13504)
        for value in (0,200001,1.5,True):
            with self.assertRaises(DomainError):
                fare_for(value)

    def test_full_lifecycle_and_money(self):
        p,d=self.p["id"],self.d["id"]
        ride=self.request()
        rid=ride["id"]
        self.assertEqual(self.store.wallet(p)["balance"],86500)
        self.assertEqual(self.store.accept(d,rid)["status"],"accepted")
        self.assertEqual(self.store.advance(d,rid,"start")["status"],"in_progress")
        self.assertEqual(self.store.advance(d,rid,"complete")["status"],"completed")
        self.assertEqual(self.store.wallet(d)["balance"],13500)
        self.assertEqual(self.store.wallet(p)["balance"]+self.store.wallet(d)["balance"],100000)
        with self.assertRaises(DomainError):
            self.store.advance(d,rid,"complete")
        self.assertEqual(self.store.wallet(d)["balance"],13500)
        self.assertEqual([x["status"] for x in self.store.events(p,rid)],
                         ["requested","accepted","in_progress","completed"])

    def test_cancel_refund_once(self):
        rid=self.request()["id"]
        self.store.accept(self.d["id"],rid)
        self.store.advance(self.p["id"],rid,"cancel")
        self.assertEqual(self.store.wallet(self.p["id"])["balance"],100000)
        self.assertEqual(self.store.wallet(self.d["id"])["balance"],0)
        with self.assertRaises(DomainError):
            self.store.advance(self.p["id"],rid,"cancel")
        self.assertEqual(self.store.wallet(self.p["id"])["balance"],100000)

    def test_insufficient_funds_rolls_back(self):
        with self.assertRaises(DomainError):
            self.store.request(self.p["id"],"A","B",200000)
        self.assertEqual(self.store.history(self.p["id"]),[])
        self.assertEqual(self.store.wallet(self.p["id"])["balance"],100000)
        self.assertEqual(len(self.store.wallet(self.p["id"])["entries"]),1)

    def test_active_ride_limits(self):
        rid=self.request()["id"]
        with self.assertRaises(DomainError):
            self.request()
        self.store.accept(self.d["id"],rid)
        second=self.store.provision("100000002","Second passenger","passenger",100000)
        other_ride=self.store.request(second["id"],"C","D",1000)
        with self.assertRaises(DomainError):
            self.store.accept(self.d["id"],other_ride["id"])

    def test_wrong_role_and_unauthorized_access(self):
        rid=self.request()["id"]
        with self.assertRaises(DomainError) as err:
            self.store.accept(self.p["id"],rid)
        self.assertEqual(err.exception.status,403)
        self.store.accept(self.d["id"],rid)
        for fn in (self.store.get,self.store.events):
            with self.assertRaises(DomainError) as err:
                fn(self.other["id"],rid)
            self.assertEqual(err.exception.status,404)
        with self.assertRaises(DomainError):
            self.store.advance(self.p["id"],rid,"start")
        with self.assertRaises(DomainError):
            self.store.advance(self.d["id"],rid,"complete")

    def test_no_cancel_after_start(self):
        rid=self.request()["id"]
        self.store.accept(self.d["id"],rid)
        self.store.advance(self.d["id"],rid,"start")
        with self.assertRaises(DomainError):
            self.store.advance(self.p["id"],rid,"cancel")

    def test_concurrent_accept(self):
        rid=self.request()["id"]
        def attempt(uid):
            try:
                self.store.accept(uid,rid)
                return True
            except DomainError:
                return False
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(attempt,[self.d["id"],self.other["id"]]))
        self.assertEqual(sorted(outcomes),[False,True])

    def test_token_hash_not_plaintext(self):
        with self.store.connection() as db:
            row=db.execute("SELECT token_hash FROM users WHERE id=?",(self.p["id"],)).fetchone()
            self.assertNotEqual(row["token_hash"],self.p["token"])
        self.assertEqual(self.store.authenticate(self.p["token"])["id"],self.p["id"])
        with self.assertRaises(DomainError):
            self.store.authenticate("wrong")

    def test_initialization_does_not_overwrite_legacy(self):
        legacy=Path(self.temp.name)/"legacy.db"
        with sqlite3.connect(legacy) as db:
            db.execute("CREATE TABLE Safir(safir_id INTEGER)")
        original=legacy.read_bytes()
        with self.assertRaises(DomainError):
            RideStore(legacy).initialize()
        self.assertEqual(legacy.read_bytes(),original)
        self.store.initialize()

    def test_http_permissions_and_workflow(self):
        client=TestClient(create_app(self.path))
        p={"Authorization":"Bearer "+self.p["token"]}
        d={"Authorization":"Bearer "+self.d["token"]}
        other={"Authorization":"Bearer "+self.other["token"]}
        self.assertEqual(client.get("/health").status_code,200)
        self.assertEqual(client.get("/wallet").status_code,401)
        self.assertEqual(client.get("/rides/available",headers=p).status_code,403)
        res=client.post("/rides",headers=p,json={"pickup":"A","destination":"B","distance_m":1000})
        self.assertEqual(res.status_code,201,res.text)
        rid=res.json()["id"]
        available=client.get("/rides/available",headers=d).json()
        self.assertNotIn("pickup",available[0])
        self.assertEqual(client.post(f"/rides/{rid}/accept",headers=d).status_code,200)
        self.assertEqual(client.get(f"/rides/{rid}",headers=other).status_code,404)
        self.assertEqual(client.post(f"/rides/{rid}/start",headers=d).status_code,200)
        self.assertEqual(client.post(f"/rides/{rid}/complete",headers=d).status_code,200)
        self.assertEqual(client.get("/wallet",headers=d).json()["balance"],13500)

    def test_http_validation(self):
        client=TestClient(create_app(self.path))
        p={"Authorization":"Bearer "+self.p["token"]}
        for distance in ("1000",True,0):
            self.assertEqual(client.post("/rides",headers=p,json={"pickup":"A","destination":"B","distance_m":distance}).status_code,422)
