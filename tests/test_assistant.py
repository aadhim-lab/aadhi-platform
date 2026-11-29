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
