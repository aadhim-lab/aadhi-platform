from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import tempfile
import unittest
from unittest.mock import patch
from services.core import storage, identity, plans, runtime, assistant

class AssistantTests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env=patch.dict("os.environ",{"AADHI_DATABASE_URL":"","AADHI_DB_PATH":directory.name+"/test.db","AADHI_ASSISTANT_ENABLED":"1"})
        env.start()
        self.addCleanup(env.stop)
        for module in (storage,plans,runtime):
            module.initialize()
        a=identity.register("a@example.test","long-test-password","A")
        b=identity.register("b@example.test","long-test-password","B")
        self.uid,self.tenant=a["user_id"],a["tenant_id"]
        self.other=b["tenant_id"]

    @patch("services.core.ai_gateway.generate",return_value="Test answer")
    def test_authorized_text_only(self,model):
        self.assertEqual(assistant.ask(self.uid,self.tenant,"Hello"),{"answer":"Test answer","scope":"text_only"})
        model.assert_called_once()

    @patch("services.core.ai_gateway.generate")
    def test_cross_tenant_and_disabled(self,model):
        with self.assertRaises(PermissionError):
            assistant.ask(self.uid,self.other,"Hello")
        with patch.dict("os.environ",{"AADHI_ASSISTANT_ENABLED":"0"}):
            with self.assertRaises(RuntimeError):
                assistant.ask(self.uid,self.tenant,"Hello")
        model.assert_not_called()

    @patch("services.core.ai_gateway.generate")
    def test_concurrency_and_invalid_prompt(self,model):
        with self.assertRaises(ValueError):
            assistant.ask(self.uid,self.tenant," ")
        with patch.object(assistant,"_slots") as slots:
            slots.acquire.return_value=False
            with self.assertRaises(RuntimeError):
                assistant.ask(self.uid,self.tenant,"Hello")
            slots.release.assert_not_called()
        model.assert_not_called()

    def test_stop_during_model_response(self):
        def stop(messages):
            runtime.control(self.uid,self.tenant,"stop")
            return "Late answer"
        with patch("services.core.ai_gateway.generate",side_effect=stop):
            with self.assertRaises(PermissionError):
                assistant.ask(self.uid,self.tenant,"Hello")

    @patch("services.core.ai_gateway.generate",return_value="Test answer")
    def test_daily_quota_and_rollover(self,model):
        with patch.dict("os.environ",{"AADHI_ASSISTANT_DAILY_LIMIT":"1"}):
            with patch.object(assistant.time,"time",return_value=86400):
                assistant.ask(self.uid,self.tenant,"Hello")
                with self.assertRaisesRegex(RuntimeError,"quota"):
                    assistant.ask(self.uid,self.tenant,"Again")
                model.assert_called_once()
            with patch.object(assistant.time,"time",return_value=172800):
                assistant.ask(self.uid,self.tenant,"Next day")
            self.assertEqual(model.call_count,2)

    @patch("services.core.ai_gateway.generate",side_effect=RuntimeError("Provider unavailable"))
    def test_failed_inference_consumes_quota(self,model):
        with patch.dict("os.environ",{"AADHI_ASSISTANT_DAILY_LIMIT":"1"}):
            with self.assertRaisesRegex(RuntimeError,"Provider unavailable"):
                assistant.ask(self.uid,self.tenant,"Hello")
            with self.assertRaisesRegex(RuntimeError,"quota"):
                assistant.ask(self.uid,self.tenant,"Retry")
            model.assert_called_once()

    @patch("services.core.ai_gateway.generate",return_value="Test answer")
    def test_quota_independent_tenants(self,model):
        other=identity.register("c@example.test","long-test-password","C")
        with patch.dict("os.environ",{"AADHI_ASSISTANT_DAILY_LIMIT":"1"}):
            assistant.ask(self.uid,self.tenant,"Hello")
            assistant.ask(other["user_id"],other["tenant_id"],"Hello")
            with self.assertRaisesRegex(RuntimeError,"quota"):
                assistant.ask(self.uid,self.tenant,"Again")
        self.assertEqual(model.call_count,2)

    def test_concurrent_reservations_do_not_exceed_quota(self):
        barrier=Barrier(8)
        def reserve(_):
            barrier.wait(timeout=10)
            try:
                assistant.reserve_usage(self.uid,self.tenant)
                return True
            except RuntimeError as exc:
                if str(exc)!="Assistant daily quota reached":
                    raise
                return False
        with patch.dict("os.environ",{"AADHI_ASSISTANT_DAILY_LIMIT":"3"}), patch.object(assistant.time,"time",return_value=86400):
            with ThreadPoolExecutor(max_workers=8) as pool:
                outcomes=list(pool.map(reserve,range(8)))
        self.assertEqual(sum(outcomes),3)
        with storage.connection() as db:
            row=db.execute("SELECT requests FROM assistant_usage WHERE tenant_id=? AND day=?",(self.tenant,1)).fetchone()
            self.assertEqual(row["requests"],3)
