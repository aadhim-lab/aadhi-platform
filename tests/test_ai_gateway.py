import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from unittest.mock import patch
from services.core.ai_gateway import generate

class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.requests=[]
        self.mode="valid"
        outer=self
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                outer.requests.append((self.path,json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                if outer.mode=="redirect":
                    self.send_response(307)
                    self.send_header("Location","/unexpected")
                    self.end_headers()
                    return
                body=json.dumps({"message":{"content":"Fixture answer" if outer.mode=="valid" else "READY" if outer.mode=="ready" else None}}).encode()
                self.send_response(200)
                self.send_header("Content-Length",str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def log_message(self,*args):
                pass
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join,5)
        self.addCleanup(server.shutdown)
        env=patch.dict("os.environ",{"AADHI_AI_PROVIDER":"ollama","AADHI_AI_BASE_URL":f"http://127.0.0.1:{server.server_port}","AADHI_AI_MODEL":"fixture","AADHI_OLLAMA_THINK":""})
        env.start()
        self.addCleanup(env.stop)

    def test_real_http_transport(self):
        self.assertEqual(generate([{"role":"user","content":"Hello"}]),"Fixture answer")
        self.assertEqual(self.requests[0][0],"/api/chat")
        self.assertEqual(self.requests[0][1]["model"],"fixture")
        self.assertNotIn("think",self.requests[0][1])

    def test_redirect_denied(self):
        self.mode="redirect"
        with self.assertRaises(HTTPError):
            generate([])
        self.assertEqual(len(self.requests),1)

    def test_invalid_response(self):
        self.mode="invalid"
        with self.assertRaises(ValueError):
            generate([])

    def test_model_allowlist(self):
        with patch.dict("os.environ",{"AADHI_AI_ALLOWED_MODELS":"second-model"}):
            self.assertEqual(generate([],model="second-model"),"Fixture answer")
            self.assertEqual(self.requests[0][1]["model"],"second-model")
            with self.assertRaises(ValueError):
                generate([],model="unapproved")
            self.assertEqual(len(self.requests),1)

    def test_route_alias(self):
        import os
        route={"alternate":{"provider":"ollama","base_url":os.environ["AADHI_AI_BASE_URL"],"model":"remote-model"}}
        with patch.dict("os.environ",{"AADHI_AI_ROUTES":json.dumps(route)}):
            self.assertEqual(generate([],model="alternate"),"Fixture answer")
            self.assertEqual(self.requests[0][1]["model"],"remote-model")

    def test_invalid_route_configuration(self):
        with patch.dict("os.environ",{"AADHI_AI_ROUTES":"[]"}):
            with self.assertRaises(ValueError):
                generate([])
        self.assertEqual(self.requests,[])

    def test_operator_smoke_check(self):
        from scripts.check_ai_models import check
        report=check("fixture")
        self.assertEqual(report["status"],"unexpected_response")
        self.assertGreaterEqual(report["elapsed_ms"],0)
        self.assertEqual(self.requests[0][1]["messages"][0]["content"],"Reply with the single word READY.")
        self.mode="invalid"
        self.assertEqual(check("fixture")["status"],"failed")
        self.assertEqual(check("unapproved")["status"],"failed")
        self.assertEqual(len(self.requests),2)

    def test_operator_smoke_success(self):
        from scripts.check_ai_models import check
        with patch("scripts.check_ai_models.generate",return_value=" READY "):
            self.assertEqual(check("fixture")["status"],"passed")

    def test_operator_acceptance_samples_use_http(self):
        from scripts.check_ai_models import sample_model
        self.mode="ready"
        report=sample_model("fixture",samples=3,timeout=2)
        self.assertEqual(report["status"],"passed")
        self.assertEqual(report["passed_samples"],3)
        self.assertEqual(len(self.requests),3)

    def test_operator_acceptance_rejects_slow_or_invalid_samples(self):
        from scripts.check_ai_models import sample_model
        outcomes=[
            {"status":"passed","elapsed_ms":80},
            {"status":"passed","elapsed_ms":150},
            {"status":"unexpected_response","elapsed_ms":60},
        ]
        with patch("scripts.check_ai_models.check",side_effect=outcomes) as probe:
            report=sample_model("fixture",samples=3,timeout=10,max_latency_ms=100)
        self.assertEqual(report["status"],"failed")
        self.assertEqual(report["passed_samples"],1)
        self.assertEqual(report["median_ms"],80)
        self.assertEqual(report["max_ms"],150)
        probe.assert_called_with("fixture",timeout=10)

    def test_operator_reports_warmup_separately(self):
        from scripts.check_ai_models import sample_model
        from unittest.mock import call

        warmup={"status":"passed","elapsed_ms":31000}
        measured={"status":"passed","elapsed_ms":400}
        with patch("scripts.check_ai_models.check",side_effect=[warmup,measured,measured]) as probe:
            report=sample_model("fixture",samples=2,timeout=10,
                                max_latency_ms=1000,warmup_timeout=120)
        self.assertEqual(probe.call_args_list,[
            call("fixture",timeout=120),call("fixture",timeout=10),call("fixture",timeout=10),
        ])
        self.assertEqual(report["warmup"],warmup)
        self.assertEqual(report["status"],"passed")
        self.assertEqual(report["median_ms"],400)

    def test_operator_stops_after_failed_warmup(self):
        from scripts.check_ai_models import sample_model

        with patch("scripts.check_ai_models.check",return_value={"status":"failed","elapsed_ms":120000}) as probe:
            report=sample_model("fixture",samples=3,timeout=10,warmup_timeout=120)
        probe.assert_called_once_with("fixture",timeout=120)
        self.assertEqual(report["status"],"failed")
        self.assertEqual(report["results"],[])
        self.assertIsNone(report["median_ms"])

    def test_ollama_context_window_is_configurable(self):
        self.assertEqual(generate([]),"Fixture answer")
        self.assertNotIn("options",self.requests[0][1])
        with patch.dict("os.environ",{"AADHI_OLLAMA_NUM_CTX":"16384"}):
            generate([])
        self.assertEqual(self.requests[1][1]["options"],{"num_ctx":16384})

    def test_default_ollama_thinking_can_be_disabled(self):
        with patch.dict("os.environ",{"AADHI_OLLAMA_THINK":"false"}):
            self.assertEqual(generate([]),"Fixture answer")
        self.assertIs(self.requests[0][1]["think"],False)

    def test_route_thinking_overrides_default_and_is_ollama_only(self):
        import os

        route={"provider":"ollama","base_url":os.environ["AADHI_AI_BASE_URL"],"model":"remote-model","think":False}
        with patch.dict("os.environ",{"AADHI_OLLAMA_THINK":"true","AADHI_AI_ROUTES":json.dumps({"alternate":route})}):
            generate([],model="alternate")
        self.assertIs(self.requests[0][1]["think"],False)
        for invalid in ({**route,"provider":"openai"}, {**route,"think":"false"}):
            with patch.dict("os.environ",{"AADHI_AI_ROUTES":json.dumps({"alternate":invalid})}):
                with self.assertRaises(ValueError):
                    generate([],model="alternate")
        self.assertEqual(len(self.requests),1)
