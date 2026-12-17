import time
import logging
from . import storage, plans, runtime, scheduling, erp_agent, agent_builder

def main():
    logging.basicConfig(level=logging.INFO)
    storage.initialize()
    plans.initialize()
    runtime.initialize()
    scheduling.initialize()
    erp_agent.initialize()
    agent_builder.initialize()
    while True:
        try:
            scheduling.tick()
            agent_builder.run_due()
            if not runtime.run_once():
                time.sleep(2)
        except Exception:
            logging.exception("Worker iteration failed")
            time.sleep(5)

if __name__=="__main__":
    main()
