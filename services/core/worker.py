import os
import time
import logging
from . import storage, plans, runtime, scheduling, erp_agent, agent_builder, agent_actions, notifications, artifacts, mailer, accounts, billing

def main():
    logging.basicConfig(level=logging.INFO)
    storage.initialize()
    plans.initialize()
    runtime.initialize()
    scheduling.initialize()
    erp_agent.initialize()
    agent_builder.initialize()
    notifications.initialize()
    from . import ai_plans; ai_plans.initialize()
    agent_actions.initialize()
    artifacts.initialize()
    mailer.initialize()
    from . import email_delivery; email_delivery.initialize()
    accounts.initialize()
    billing.initialize()
    next_sweep = 0
    while True:
        try:
            if time.time() >= next_sweep:
                # Trial reminders, read-only on expiry and the announced reset; every 5 minutes.
                next_sweep = time.time() + 300
                accounts.sweep()
            scheduling.tick()
            if os.environ.get("AADHI_BUILDS_IN_WORKER") == "1":
                artifacts.run_queued_builds()
            agent_builder.run_due()
            acted = agent_actions.run_due()
            if not runtime.run_once() and not acted:
                time.sleep(2)
        except Exception:
            logging.exception("Worker iteration failed")
            time.sleep(5)

if __name__=="__main__":
    main()
