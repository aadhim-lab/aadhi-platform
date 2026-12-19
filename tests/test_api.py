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
                    invitations=f"/api/tenants/{tenant}/invitations"
                    redeem="/api/invitations/redeem"
                    recipient={"email":"BOB@example.test"}
                    self.assertEqual(client.post(invitations,json=recipient,headers=b).status_code,403)
                    issued=client.post(invitations,json=recipient,headers=a)
                    self.assertEqual(issued.status_code,201)
                    code=issued.json()["code"]
                    revoke=invitations+"/revoke"
                    self.assertEqual(client.get(invitations,headers=b).status_code,403)
                    self.assertEqual(client.post(revoke,json=recipient,headers=b).status_code,403)
                    self.assertEqual(client.get(invitations,headers=a).json(),[
                        {"email":"bob@example.test","expires_at":issued.json()["expires_at"],"role":"member"}
                    ])
                    self.assertEqual(client.post(revoke,json=recipient,headers=a).status_code,204)
                    self.assertEqual(client.get(invitations,headers=a).json(),[])
                    self.assertEqual(client.post(redeem,json={"code":code},headers=b).status_code,404)
                    issued=client.post(invitations,json=recipient,headers=a)
                    code=issued.json()["code"]
                    self.assertEqual(client.post(redeem,json={"code":code},headers=a).status_code,404)
                    with connection() as db:
                        db.execute("UPDATE team_invitations SET expires_at=0 WHERE tenant_id=?",(tenant,))
                    self.assertEqual(client.post(redeem,json={"code":code},headers=b).status_code,404)
                    reissued=client.post(invitations,json=recipient,headers=a)
                    self.assertEqual(reissued.status_code,201)
                    self.assertEqual(client.post(redeem,json={"code":code},headers=b).status_code,404)
                    payload={"code":reissued.json()["code"]}
                    self.assertEqual(client.post(redeem,json=payload,headers=b).json(),{"tenant_id":tenant})
                    self.assertEqual(client.post(redeem,json=payload,headers=b).status_code,404)
                    self.assertEqual(client.post(invitations,json=recipient,headers=a).status_code,409)
                    self.assertIn({"id":tenant,"name":"alice","role":"member"},client.get("/api/me",headers=b).json()["tenants"])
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
                    history=f"/api/tenants/{tenant}/team-audit"
                    self.assertEqual(client.get(history,headers=b).status_code,403)
                    events=client.get(history,headers=a).json()
                    self.assertCountEqual([event["action"] for event in events],[
                        "invitation_issued","invitation_revoked","invitation_issued","invitation_issued",
                        "invitation_accepted","role_changed","role_changed"
                    ])
                    accepted=next(event for event in events if event["action"]=="invitation_accepted")
                    self.assertEqual(accepted["actor_email"],"bob@example.test")
                    self.assertTrue(all(set(event)=={
                        "actor_email","target_email","action","previous_role","new_role","occurred_at"
                    } for event in events))
                    url="/api/tenants/"+tenant+"/jobs"
                    self.assertEqual(client.post(url,json={"description":"Example"},headers=a).status_code,201)
                    self.assertEqual(len(client.get(url,headers=a).json()),1)
                    self.assertEqual(client.get(url,headers=b).status_code,403)
                    self.assertEqual(client.post(url,json={"description":"Forbidden"},headers=b).status_code,403)
                    self.assertEqual(client.get("/api/tenants/"+other+"/jobs",headers=b).json(),[])
                    self.assertEqual(client.post("/api/logout",headers=a).status_code,204)
                    self.assertEqual(client.get("/api/me",headers=a).status_code,401)
