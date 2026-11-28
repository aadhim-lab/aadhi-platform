import tempfile
import unittest
from pathlib import Path
from services.core.storage import initialize
from services.core.identity import register,login,authenticate,logout
from services.core.jobs import create_draft,list_jobs

class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"test.db"
        initialize(self.path)
        self.a=register("a@example.test","long-password-a","Tenant A",self.path)
        self.b=register("b@example.test","long-password-b","Tenant B",self.path)
    def test_session(self):
        self.assertIsNone(login("a@example.test","incorrect",self.path))
        token=login("a@example.test","long-password-a",self.path)
        self.assertEqual(authenticate(token,self.path),self.a["user_id"])
        logout(token,self.path)
        self.assertIsNone(authenticate(token,self.path))
    def test_isolation(self):
        a,b=self.a,self.b
        create_draft(a["user_id"],a["tenant_id"],"Example task",self.path)
        self.assertEqual(len(list_jobs(a["user_id"],a["tenant_id"],self.path)),1)
        self.assertEqual(list_jobs(b["user_id"],b["tenant_id"],self.path),[])
        with self.assertRaises(PermissionError):
            list_jobs(b["user_id"],a["tenant_id"],self.path)
        with self.assertRaises(PermissionError):
            create_draft(b["user_id"],a["tenant_id"],"Forbidden",self.path)

if __name__=="__main__":
    unittest.main()
