"""Planning only. Model output is untrusted and cannot invoke tools."""
import json
import logging
import re
from .ai_gateway import generate

def model_plan(description, catalogue, model_call=generate):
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


_log=logging.getLogger("aadhi.planner")
NUMBER=re.compile(r"-?\d+(?:,\d{3})*(?:\.\d+)?")
PERIOD_WORDS={"quarter":3,"half year":6,"half-year":6,"year":12,"week":1,"month":1}


def _numbers(text):
    values=[]
    for raw in NUMBER.findall(text or ""):
        try:
            values.append(float(raw.replace(",","")) if "." in raw else int(raw.replace(",","")))
        except ValueError:
            pass
    return values


def _periods(text):
    lowered=(text or "").lower()
    match=re.search(r"next\s+(\d{1,2})\s+(?:months?|periods?|weeks?|days?|years?|quarters?)",lowered)
    if match:
        count=int(match.group(1))
        if "quarter" in match.group(0):
            count*=3
        return max(1,min(30,count))
    for word,count in PERIOD_WORDS.items():
        if "next "+word in lowered:
            return count
    return 3


def coerce_task(agent_id,task):
    """Turn a plain-language request into the JSON input a structured agent needs, when possible."""
    agent_id=str(agent_id)
    text=(task or "").strip()
    try:
        json.loads(text)
        return text
    except ValueError:
        pass
    if agent_id not in ("56","57"):
        return text
    numbers=[n for n in _numbers(text) if abs(n)<1e15]
    if agent_id=="57":
        periods=_periods(text)
        history=[n for n in numbers if not (n==periods and re.search(r"next\s+%d"%periods,text.lower()))]
        if len(history)>=3:
            return json.dumps({"history":history,"periods":periods})
        raise ValueError("Give at least 3 numbers to forecast from, for example: forecast the next 3 months from 120, 135, 150, 160")
    if numbers:
        return json.dumps(numbers)
    raise ValueError("Give the numbers to analyse, for example: 120, 95, 143, 110")


# Keyword routing used when the planning model is slow, unavailable or returns an invalid plan.
ROUTES=[
    ("57",r"\b(forecast|predict|projection|project(?:ed)? sales|next (?:month|quarter|year))\b"),
    ("56",r"\b(average|mean|median|statistic|stats|sum of|total of|min(?:imum)?|max(?:imum)?)\b"),
    ("99",r"\b(test cases?|test scenarios?)\b"),
    ("98",r"\b(qa|quality assurance|test (?:plan|strategy))\b"),
    ("20",r"\b(review (?:this|my|the) code|code review)\b"),
    ("22",r"\b(refactor)"),
    ("23",r"\b(api|endpoint|rest|graphql)\b"),
    ("24",r"\b(database|schema|tables?|sql|data model)\b"),
    ("18",r"\b(ui|ux|design|wireframe|layout|screen|html|landing page|mockup)\b"),
    ("10",r"\b(website|web site|web page)\b"),
    ("17",r"\bflutter\b"),
    ("15",r"\bandroid\b"),
    ("14",r"\b(mobile app|ios app|iphone app)\b"),
    ("4",r"\b(architecture|architect|microservices?|system design|tech stack)\b"),
    ("5",r"\b(break down|breakdown|plan the|roadmap|milestones?|rollout|timeline|tasks? for)\b"),
    ("2",r"\b(requirements?|scope|user stories)\b"),
    ("3",r"\b(business|process|capabilit|market|strategy|swot|kpi)\b"),
]


def route(description,catalogue):
    """Deterministic plan: pick catalogue agents by what the request asks for."""
    roles=catalogue if isinstance(catalogue,list) else catalogue["agents"]
    by_id={str(a["id"]):a for a in roles}
    from .runtime import factory
    registry=factory()
    def runnable(agent_id):
        return agent_id in by_id and registry.prepare({"status":"approved","steps":[{"agent_id":agent_id}]})["status"]=="ready"
    text=description.strip()
    lowered=text.lower()
    steps=[]
    stripped=text.strip()
    if stripped[:1] in "[{":
        try:
            data=json.loads(stripped)
            if isinstance(data,list) and data and all(isinstance(v,(int,float)) for v in data):
                steps=[{"agent_id":"56","task":stripped}]
            elif isinstance(data,dict) and set(data)=={"history","periods"}:
                steps=[{"agent_id":"57","task":stripped}]
            elif isinstance(data,dict) and set(data)=={"records","columns"}:
                steps=[{"agent_id":"55","task":stripped}]
        except ValueError:
            pass
    if not steps:
        building=re.search(r"\b(build|develop|create|make)\b.*\b(app|application|portal|platform|system|software|website)\b",lowered)
        if building:
            steps=[{"agent_id":a,"task":t} for a,t in (("2","Analyse the requirements: "+text),("4","Propose the solution architecture for: "+text),("5","Break the delivery into a task plan for: "+text))]
        else:
            for agent_id,pattern in ROUTES:
                if re.search(pattern,lowered) and runnable(agent_id):
                    try:
                        steps=[{"agent_id":agent_id,"task":coerce_task(agent_id,text)}]
                        break
                    except ValueError:
                        continue
    if not steps:
        steps=[{"agent_id":"3" if runnable("3") else next(a for a in by_id if runnable(a)),"task":text}]
    steps=[s for s in steps if runnable(s["agent_id"])] or [{"agent_id":"3","task":text}]
    return {"status":"requires_review","steps":[{**s,"status":"proposed"} for s in steps],"planner":"rules"}


EMAIL_AGENT="155"  # Notification Management Agent: gathers the content and sends the email


def plan(description, catalogue, model_call=generate):
    """Plan with the model; fall back to keyword routing so 'Let AI choose' always moves forward."""
    if not isinstance(description,str) or not 1<=len(description.strip())<=10000:
        raise ValueError("Invalid requirement")
    from .email_delivery import wants_email
    if wants_email(description):
        # "Send the weather to a@b.com every morning": one step that gathers the data and sends the email.
        return {"status":"requires_review","steps":[{"agent_id":EMAIL_AGENT,"task":description.strip()[:2000],"status":"proposed"}],"planner":"rules"}
    if model_call is generate:
        call=lambda messages: generate(messages,timeout=60,json_output=True,max_tokens=2000)
    else:
        call=model_call
    try:
        return {**model_plan(description,catalogue,call),"planner":"model"}
    except Exception:
        if model_call is not generate:
            raise
        _log.info("Planning model unavailable or invalid; routing by keywords",exc_info=True)
        return route(description,catalogue)
