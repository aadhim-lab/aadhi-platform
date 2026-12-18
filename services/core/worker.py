import time
import logging
from . import storage, plans, runtime, scheduling, trading

def main():
    logging.basicConfig(level=logging.INFO)
    storage.initialize()
    plans.initialize()
    runtime.initialize()
    scheduling.initialize()
    trading.initialize()
    while True:
        try:
            scheduling.tick()
            trading.run_due()
            if not runtime.run_once():
                time.sleep(2)
        except Exception:
            logging.exception("Worker iteration failed")
            time.sleep(5)

if __name__=="__main__":
    main()
