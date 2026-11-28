"""Explicit capability registry. Catalogue entries are not executable by default."""
from dataclasses import dataclass
from typing import Callable

@dataclass(frozen=True)
class Capability:
    agent_id: str
    handler: Callable[[str],dict]

class AgentFactory:
    def __init__(self, capabilities=()):
        self._capabilities={}
        for capability in capabilities:
            if capability.agent_id in self._capabilities:
                raise ValueError("Duplicate capability")
            self._capabilities[capability.agent_id]=capability

    def prepare(self, plan):
        if plan.get("status")!="approved":
            raise PermissionError("Approved plan required")
        steps=plan.get("steps")
        if not isinstance(steps,list) or not steps:
            raise ValueError("Empty plan")
        missing=sorted({str(s["agent_id"]) for s in steps if str(s["agent_id"]) not in self._capabilities})
        return {"status":"blocked" if missing else "ready","missing_capabilities":missing}

    def execute_step(self, plan, index):
        if self.prepare(plan)["status"]!="ready":
            raise ValueError("Plan contains unavailable capabilities")
        if not isinstance(index,int) or not 0<=index<len(plan["steps"]):
            raise ValueError("Invalid step index")
        step=plan["steps"][index]
        return self._capabilities[str(step["agent_id"])].handler(step["task"])
