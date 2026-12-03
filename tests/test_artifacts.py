import os
import tempfile
import unittest
from unittest.mock import patch
from services.core import artifacts, storage, identity, jobs, plans, runtime
from services.core.application_factory import validate_files

class ArtifactTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        env=patch.dict(os.environ,{"AADHI_DATABASE_URL":"","AADHI_DB_PATH":d.name+"/db"})
        env.start()
        self.addCleanup(env.stop)
        for module in (storage,plans,runtime,artifacts):
            module.initialize()
        a=identity.register("a@example.test","long-password-a","A")
        b=identity.register("b@example.test","long-password-b","B")
        self.uid,self.tid=a["user_id"],a["tenant_id"]
        self.other,self.other_tid=b["user_id"],b["tenant_id"]
        job=jobs.create_draft(self.uid,self.tid,"CRM")
        with storage.connection() as db:
            db.execute("INSERT INTO plans(id,job_id,tenant_id,body,status) VALUES (?,?,?,?,?)",
                       ("p",job,self.tid,"[]","requires_review"))

    def generate(self):
        with patch.object(artifacts,"blueprint",return_value={"title":"CRM"}), patch.object(artifacts,"source",return_value={"files":{"index.html":"<h1>CRM</h1>"}}):
            return artifacts.create(self.uid,self.tid,"p")

    def test_approval_required(self):
        with self.assertRaises(LookupError):
            self.generate()

    def test_integrity_and_tenant_scope(self):
        plans.review(self.uid,self.tid,"p","approved")
        result=self.generate()
        aid=result["id"]
        self.assertEqual(artifacts.get(self.uid,self.tid,aid)["digest"],result["digest"])
        self.assertEqual(len(artifacts.list_artifacts(self.uid,self.tid)),1)
        self.assertEqual(artifacts.list_artifacts(self.other,self.other_tid),[])
        with self.assertRaises(LookupError):
            artifacts.get(self.other,self.other_tid,aid)
        with self.assertRaises(PermissionError):
            artifacts.get(self.other,self.tid,aid)
        with storage.connection() as db:
            db.execute("UPDATE artifacts SET files=? WHERE id=?",("{}",aid))
        with self.assertRaises(ValueError):
            artifacts.get(self.uid,self.tid,aid)

    def test_revision_preserves_original_and_records_provenance(self):
        plans.review(self.uid,self.tid,"p","approved")
        original=self.generate()["id"]
        path={"index.html":"<h1>Revised CRM</h1>"}
        with patch.object(artifacts,"revise_source",return_value=path) as revise:
            result=artifacts.create(self.uid,self.tid,"p",base_id=original,change_request="Update title")
            revise.assert_called_once_with({"index.html":"<h1>CRM</h1>"},"Update title")
        current=artifacts.get(self.uid,self.tid,result["id"])
        self.assertEqual(current["base_id"],original)
        self.assertEqual(current["change_request"],"Update title")
        report=artifacts.list_validations(self.uid,self.tid,result["id"])[0]
        self.assertEqual((report["status"],report["digest"]),("static_passed",current["digest"]))
        with patch.object(artifacts,"revise_source",return_value={**path,"settings.json":"{invalid"}):
            invalid=artifacts.create(self.uid,self.tid,"p",base_id=original,change_request="Add settings")
        self.assertEqual(artifacts.list_validations(self.uid,self.tid,invalid["id"])[0]["status"],"validation_failed")

        self.assertNotEqual(current["digest"],artifacts.get(self.uid,self.tid,original)["digest"])
        with patch.object(artifacts,"revise_source") as revise:
            with self.assertRaises(PermissionError):
                artifacts.create(self.other,self.tid,"p",base_id=original,change_request="Update title")
            revise.assert_not_called()

    def test_stopped_tenant(self):
        plans.review(self.uid,self.tid,"p","approved")
        runtime.control(self.uid,self.tid,"stop")
        with self.assertRaises(PermissionError):
            self.generate()

    def test_unsafe_paths(self):
        for extra in ({"INDEX.HTML":""},{"a.js":"","a.js/b.js":""},{"C:/x.js":""},{"bad\\x.js":""},{"bad\n.js":""}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                validate_files({"index.html":"",**extra})

    def test_validation_history(self):
        plans.review(self.uid,self.tid,"p","approved")
        result=self.generate()
        aid=result["id"]
        report={"digest":result["digest"],"status":"static_passed","scope":"static_structure_only","exit_code":0}
        rid=artifacts.record_validation(self.uid,self.tid,aid,report)
        history=artifacts.list_validations(self.uid,self.tid,aid)
        self.assertEqual(history[0]["id"],rid)
        self.assertEqual(history[0]["digest"],result["digest"])
        summary=artifacts.list_artifacts(self.uid,self.tid)[0]
        self.assertEqual(summary["validation_status"],"static_passed")
        self.assertEqual(summary["validated_at"],history[0]["created_at"])
        self.assertEqual(artifacts.get(self.uid,self.tid,aid)["status"],"untrusted_source")
        with self.assertRaises(LookupError):
            artifacts.list_validations(self.other,self.other_tid,aid)
        with self.assertRaises(PermissionError):
            artifacts.record_validation(self.other,self.tid,aid,report)
        with self.assertRaises(ValueError):
            artifacts.record_validation(self.uid,self.tid,aid,{**report,"digest":"wrong"})
        with self.assertRaises(ValueError):
            artifacts.record_validation(self.uid,self.tid,aid,{**report,"exit_code":1})
        self.assertEqual(len(artifacts.list_validations(self.uid,self.tid,aid)),1)
