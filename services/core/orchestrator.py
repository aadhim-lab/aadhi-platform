"""Planning only. Model output is untrusted and cannot invoke tools."""
import json
from .ai_gateway import generate

def plan(description, catalogue, model_call=generate):
    if not isinstance(description,str) or not 1<=len(description.strip())<=10000:
        raise ValueError("Invalid requirement")
    roles=catalogue if isinstance(catalogue,list) else catalogue["agents"]
    allowed={str(a["id"]):a for a in roles}
    from .runtime import factory, numeric_analysis, transform_records, resolve_task, forecast
    registry=factory()
    executable={str(a["id"]) for a in roles if registry.prepare({"status":"approved","steps":[{"agent_id":str(a["id"])}]})["status"]=="ready"}
    prompt="Prefer executable roles when suitable. Advisory roles produce text only. Agent 55 projects columns from JSON records; its task must be a JSON object with records (array of scalar-valued objects) and columns (array of unique strings). Agent 56 computes descriptive statistics and requires a JSON array of numbers as its task, or a JSON object with from_step (zero-based earlier Agent 55 step index) and column (selected numeric column). Agent 57 produces a linear trend baseline forecast from a JSON object with history (3 to 500 numbers) and periods (integer 1 to 30), or an object with from_step (zero-based earlier Agent 55 index), column (selected numeric column), and periods. Roles marked unavailable are proposals only and cannot execute. Return only JSON with a steps array of 1 to 20 objects containing agent_id and task. Select IDs from the catalogue. Do not execute anything."
    from .application_factory import parse_json
    result=parse_json(model_call([{"role":"system","content":prompt},{"role":"user","content":json.dumps({"requirement":description,"catalogue":[{"id":str(a["id"]),"name":a["name"],"executable":str(a["id"]) in executable} for a in roles]})}]))
    steps=result.get("steps")
    if not isinstance(steps,list) or not 1<=len(steps)<=20:
        raise ValueError("Invalid plan")
    validated=[]
    previews=[]
    for step in steps:
        if not isinstance(step,dict) or str(step.get("agent_id")) not in allowed or not isinstance(step.get("task"),str) or not 1<=len(step["task"].strip())<=2000:
            raise ValueError("Invalid plan step")
        validator={"55":transform_records,"56":numeric_analysis,"57":forecast}.get(str(step["agent_id"]))
        preview=None
        if validator:
            task=step["task"]
            if str(step["agent_id"]) in {"56","57"}:
                body={"steps":validated+[step]}
                task=resolve_task(body,len(validated),previews)["steps"][-1]["task"]
            preview=validator(task)
        previews.append(preview)
        validated.append({"agent_id":str(step["agent_id"]),"task":step["task"],"status":"proposed"})
    return {"status":"requires_review","steps":validated}
