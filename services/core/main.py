from pathlib import Path
import json
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[2]
app = FastAPI(title="AADHI Foundation", version="0.1.0")

@app.get("/api/health")
def health():
    return {"status": "ok", "stage": "foundation"}

@app.get("/api/agents")
def agents():
    return json.loads((ROOT / "agents/catalogue.json").read_text(encoding="utf-8"))

app.mount("/", StaticFiles(directory=ROOT / "apps/workspace", html=True), name="workspace")
