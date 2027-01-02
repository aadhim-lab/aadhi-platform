# Ops agent on a non-ERP app (DeskFlow)

DeskFlow is a small IT helpdesk with its own database, a REST API and an MCP endpoint. It stands in for a
customer's existing application. `run_test.py` drives Aadhi's public API against it: connect it as a
Custom MCP server, read and analyse tickets, log incidents through approval, and build scheduled agents
in Agent Builder that read the real tickets.

```sh
python3 sandbox_tests/deskflow/deskflow.py /tmp/deskflow.db          # app on 127.0.0.1:9100
AADHI_CONNECTOR_ALLOW_PRIVATE=1 AADHI_AI_PROVIDER=ollama AADHI_AI_MODEL=qwen3:8b \
  uvicorn services.core.main:app --port 8000 &                      # plus: python3 -m services.core.worker
python3 sandbox_tests/deskflow/run_test.py
```

DeskFlow writes every request it receives to `<db>.calls.log`, which shows what Aadhi did inside the app.
