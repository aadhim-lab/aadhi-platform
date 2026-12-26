import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from services.core import agent_actions, agent_builder as ab, helpdesk_live as hl, live_sources as ls

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 20, 18, 0, tzinfo=IST)
TARGET = {"connector_id": "c1", "connector": "DeskFlow Helpdesk", "tool": "list_tickets", "title": "Helpdesk tickets",
          "access": "read", "enabled": True, "fields": {}, "columns": [], "required": []}
ROWS = [
    {"id": "TCK-1", "title": "VPN drops", "priority": "high", "status": "open", "age_hours": 30, "sla_hours": 8, "sla_breached": True},
    {"id": "TCK-2", "title": "Printer jam", "priority": "low", "status": "open", "age_hours": 3, "sla_hours": 72, "sla_breached": False},
    {"id": "TCK-3", "title": "Password reset", "priority": "medium", "status": "resolved", "age_hours": 40, "sla_hours": 24, "sla_breached": False},
    {"id": "TCK-4", "title": "Payroll 502", "priority": "critical", "status": "open", "age_hours": 5, "sla_hours": 4, "sla_breached": True},
]


class TicketShapeTests(unittest.TestCase):
    def test_servicenow_style_columns(self):
        t = hl.ticket({"number": "INC001", "short_description": "Mail down", "state": "In Progress", "priority": "1 - Critical",
                       "opened_at": (NOW - timedelta(hours=6)).strftime("%Y-%m-%d %H:%M:%S"), "assigned_to": "Ravi"}, NOW)
        self.assertEqual((t["id"], t["title"], t["sla"], t["assignee"]), ("INC001", "Mail down", 4, "Ravi"))
        self.assertTrue(t["breached"])  # 6 h open against a 4 h critical SLA

    def test_made_sla_flag(self):
        self.assertTrue(hl.ticket({"number": "INC2", "made_sla": "false", "priority": "low"}, NOW)["breached"])


class TriageTests(unittest.TestCase):
    def test_reads_the_connected_helpdesk(self):
        seen = []
        def model(messages):
            seen.append(messages[1]["content"])
            return "<think>x</think>Fix TCK-4 first."
        with patch.object(agent_actions, "read_rows", return_value=ROWS):
            summary, items, totals = hl.triage("u", "t", "flag SLA breaches", model, NOW, TARGET)
        self.assertEqual(items[0]["draft"], "Fix TCK-4 first.")
        self.assertEqual([i["id"] for i in items[1:]], ["TCK-4", "TCK-1", "TCK-2"])  # breached first, resolved left out
        self.assertTrue(all(i["recommendation"] == "info" for i in items))
        self.assertEqual((totals["open"], totals["breached"], totals["live_read"]), (3, 2, True))
        self.assertIn("2 past their SLA (TCK-4, TCK-1)", summary)
        self.assertNotIn("TCK-3", seen[0])

    def test_model_outage_keeps_the_triage(self):
        def failing(messages):
            raise RuntimeError("offline")
        with patch.object(agent_actions, "read_rows", return_value=ROWS):
            summary, items, totals = hl.triage("u", "t", "triage", failing, NOW, TARGET)
        self.assertEqual(len(items), 3)

    def test_read_failure_is_reported(self):
        with patch.object(agent_actions, "read_rows", side_effect=ValueError("HTTP 500")):
            summary, items, totals = hl.triage("u", "t", "triage", None, NOW, TARGET)
        self.assertEqual(items, [])
        self.assertIn("HTTP 500", totals["error"])

    def test_support_agent_uses_the_helpdesk_when_connected(self):
        blueprint = ab.design("Every weekday at 9 am, list the open tickets in our helpdesk and flag the ones that breached SLA")
        self.assertEqual(blueprint["template"], "support_triage")
        with patch.object(agent_actions, "targets", return_value=[TARGET]), patch.object(agent_actions, "read_rows", return_value=ROWS):
            summary, items, totals = ab.prepare(blueprint, model_call=lambda m: "Fix TCK-4.", uid="u", tenant="t")
        self.assertTrue(totals["live_read"])
        self.assertIn("DeskFlow", summary)
        with patch.object(agent_actions, "targets", return_value=[]):
            summary, items, totals = ab.prepare(blueprint, uid="u", tenant="t")
        self.assertEqual(items[0]["source"], "Help desk")  # sandbox tickets when no helpdesk is connected


class CustomAgentTests(unittest.TestCase):
    def test_connected_app_found_by_its_name(self):
        with patch.object(agent_actions, "targets", return_value=[TARGET]), \
             patch.object(agent_actions, "read_rows", return_value=ROWS):
            content = ls.records("u", "t", "Every weekday at 9 am, list the DeskFlow records from our system")
        self.assertEqual(content["target"]["tool"], "list_tickets")

    def test_no_invented_records(self):
        self.assertTrue(ls.needs_records("list the Zendo records from our system"))
        self.assertFalse(ls.needs_records("Draft a quarterly strategy memo for the leadership team"))
        def model(messages):
            raise AssertionError("the model must not be asked to make up records")
        with patch.object(agent_actions, "targets", return_value=[]):
            summary, items, totals = ab.prepare(ab.design("Every weekday at 9 am, list the Zendo records from our system"),
                                                model_call=model, uid="u", tenant="t")
        self.assertEqual((items, totals["error"]), ([], "no matching connected list"))

    def test_read_answers_get_exact_ticket_facts(self):
        seen = []
        def model(messages):
            seen.append(messages[0]["content"] + messages[1]["content"])
            return "ok"
        agent_actions._answer("ops", "which tickets breached SLA", ROWS, list(ROWS[0]), model)
        self.assertIn('"open_and_past_sla": ["TCK-1", "TCK-4"]', seen[0])
        self.assertIn('"closed_or_resolved": ["TCK-3"]', seen[0])
        self.assertIn("do not contradict them", seen[0])
        self.assertEqual(agent_actions._facts([{"name": "A"}]), {})

    def test_read_without_model_still_names_sla_breaches(self):
        answer = agent_actions._fallback_answer(ROWS, TARGET)
        self.assertIn("Read 4 records from 'Helpdesk tickets' in DeskFlow Helpdesk.", answer)
        self.assertIn("3 open, 2 past their SLA: TCK-1, TCK-4.", answer)
        self.assertEqual(agent_actions._fallback_answer([{"name": "A"}], TARGET),
                         "Read 1 records from 'Helpdesk tickets' in DeskFlow Helpdesk.")

    def test_ops_agent_is_offered(self):
        self.assertIn("ops", [a["id"] for a in agent_actions.catalogue()])


if __name__ == "__main__":
    unittest.main()
