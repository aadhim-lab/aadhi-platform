import os
import time
import logging
import threading
from . import storage, plans, runtime, scheduling, erp_agent, agent_builder, agent_actions, notifications, artifacts, mailer, accounts, billing, support, followups, app_agent, orchestration, social

def keep_model_warm():
    """Reload the Aadhi-hosted model if Ollama dropped it (restart, memory pressure), every few minutes,
    so the first chat after a quiet period does not wait a minute or more for the model to load."""
    from . import ai_providers, ai_router
    interval = max(60, int(os.environ.get("AADHI_OLLAMA_WARM_SECONDS", "240") or 240))
    while True:
        try:
            if ai_providers.provider_config("local"):
                from . import assistant
                # The start of every chat prompt: Aadhi's system prompt plus the quick-answer style.
                # Sent as one system message, the way ai_providers joins them, so the cached prefix matches.
                prime = [{"role": "system", "content": assistant.SYSTEM_PROMPT + "\n\n" + ai_router.STYLE["quick"]},
                         {"role": "user", "content": "hi"}]
                specialists = [ai_router.local_model_for_task(t) for t in ai_router.TASKS]
                models = [ai_router.model_for("local", tier) for tier in ("fast", "balanced", "deep")] + [m for m in specialists if m]
                for model in dict.fromkeys(models):
                    for failure in ai_providers.warm_local(model, prime=prime):
                        logging.warning("Model warm-up failed: %s", failure)
        except Exception as exc:
            logging.warning("Model warm-up failed: %s", exc)
        time.sleep(interval)

def orchestrate():
    """Goals move on in their own thread, so that a long task or build does not hold them up."""
    while True:
        try:
            busy = orchestration.tick()
        except Exception:
            logging.exception("Orchestration tick failed")
            busy = 0
        time.sleep(0.5 if busy else 2)

def publish_posts():
    """Posts go out at their time, also while a long task or build is running."""
    while True:
        try:
            busy = social.tick()
        except Exception:
            logging.exception("Publishing posts failed")
            busy = 0
        time.sleep(1 if busy else 5)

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
    support.initialize()
    followups.initialize()
    app_agent.initialize()
    orchestration.initialize()
    social.initialize()
    if os.environ.get("AADHI_OLLAMA_WARM_SECONDS") != "0":
        threading.Thread(target=keep_model_warm, name="model-warmup", daemon=True).start()
    threading.Thread(target=orchestrate, name="orchestration", daemon=True).start()
    threading.Thread(target=publish_posts, name="social-posts", daemon=True).start()
    next_sweep = 0
    while True:
        try:
            if time.time() >= next_sweep:
                # Trial reminders, read-only on expiry and the announced reset; every 5 minutes.
                next_sweep = time.time() + 300
                accounts.sweep()
                followups.tick()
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
