import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from services.core.main import app
from services.core.storage import connection

class ApiTests(unittest.TestCase):
    def test_customer_flow(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"AADHI_DB_PATH":directory+"/test.db"}):
                with TestClient(app) as client:
                    self.assertEqual(client.get("/api/me").status_code,401)
                    accounts=[]
                    for name in ("alice","bob"):
                        credentials={"email":name+"@example.test","password":"long-password-"+name}
                        registration=client.post("/api/register",json={**credentials,"tenant_name":name})
                        self.assertEqual(registration.status_code,201)
                        login=client.post("/api/login",json=credentials)
                        self.assertEqual(login.status_code,200)
                        headers={"Authorization":"Bearer "+login.json()["access_token"]}
                        accounts.append((registration.json()["tenant_id"],headers))
                    tenant,a=accounts[0]
                    other,b=accounts[1]
                    roster=f"/api/tenants/{tenant}/members"
                    self.assertEqual(client.get(roster).status_code,401)
                    self.assertEqual(client.get(roster,headers=b).status_code,403)
                    self.assertEqual(client.get(roster,headers=a).json(),[
                        {"email":"alice@example.test","role":"owner"}
                    ])
                    bob=client.get("/api/me",headers=b).json()["user_id"]
                    with connection() as db:
                        db.execute("INSERT INTO memberships VALUES (?,?,?)",(tenant,bob,"member"))
                    promote={"email":"bob@example.test","role":"admin"}
                    self.assertEqual(client.patch(roster,json=promote,headers=b).status_code,403)
                    self.assertEqual(client.patch(roster,json=promote,headers=a).status_code,204)
                    self.assertEqual(client.get(roster,headers=b).json()[1],promote)
                    self.assertEqual(client.patch(roster,json=promote,headers=b).status_code,403)
                    self.assertEqual(client.patch(roster,json={"email":"alice@example.test","role":"member"},headers=a).status_code,403)
                    self.assertEqual(client.patch(roster,json={**promote,"role":"owner"},headers=a).status_code,422)
                    self.assertEqual(client.patch(roster,json={**promote,"role":"member"},headers=a).status_code,204)
                    self.assertEqual(client.get(roster,headers=b).status_code,403)
                    with connection() as db:
                        db.execute("DELETE FROM memberships WHERE tenant_id=? AND user_id=?",(tenant,bob))
                    url="/api/tenants/"+tenant+"/jobs"
                    self.assertEqual(client.post(url,json={"description":"Example"},headers=a).status_code,201)
                    self.assertEqual(len(client.get(url,headers=a).json()),1)
                    self.assertEqual(client.get(url,headers=b).status_code,403)
                    self.assertEqual(client.post(url,json={"description":"Forbidden"},headers=b).status_code,403)
                    self.assertEqual(client.get("/api/tenants/"+other+"/jobs",headers=b).json(),[])
                    self.assertEqual(client.post("/api/logout",headers=a).status_code,204)
                    self.assertEqual(client.get("/api/me",headers=a).status_code,401)
