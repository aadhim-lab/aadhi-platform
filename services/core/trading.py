"""Crypto and stock trading agent.

Paper trading is the default. Live trading is off until an owner turns it on,
acknowledges the risk disclosure, and the server has broker credentials for
every market in use. With auto-run on, the agent fetches prices and trades on
its own schedule. Live approval policy "every_order" holds every live order for
owner or admin approval in Control Tower; "above_threshold" places live orders
automatically within the risk limits and holds only entries whose value is
above the approval threshold. Protective exits are never held in that policy.

The agent follows a moving-average trend strategy under hard risk limits:
a mandatory stop-loss, position size cap, risk-budgeted sizing so a stop-out
cannot exceed the remaining daily loss allowance, a daily loss limit and an
optional daily profit target that both stop new entries for the rest of the
day, and caps on open positions and trades per day.

No strategy can guarantee profit or prevent loss.
"""
import json
import math
import re
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .storage import connection
from .identity import require_membership
from . import trading_brokers

DISCLAIMER = (
    "Trading crypto and stocks carries a high risk of loss, including loss of more than your daily "
    "limit when prices gap past a stop-loss between checks or a broker fills at a different price. "
    "This agent cannot guarantee any profit, a minimum daily return, or zero loss, and past or paper "
    "results do not predict live results. The daily profit target only stops new trades once it is "
    "reached; it is not a promise of earnings. Use paper trading first, risk only money you can afford "
    "to lose, and follow the rules of your broker, exchange, and regulator (for example SEBI rules in "
    "India). AADHI does not provide investment advice."
)

DEFAULTS = {
    "enabled": False, "mode": "paper", "currency": "INR", "capital": 100000.0,
    "max_position_pct": 10.0, "stop_loss_pct": 1.5, "take_profit_pct": 3.0,
    "daily_loss_limit": 1000.0, "daily_profit_target": 2000.0,
    "max_open_positions": 3, "max_trades_per_day": 10,
    "fast_window": 5, "slow_window": 20, "fee_bps": 10.0,
    "timezone": "Asia/Kolkata", "auto_run": False, "interval_seconds": 300,
    "live_approval": "every_order", "approval_threshold": 10000.0,
    "symbols": [{"symbol": "BTCUSDT", "market": "crypto"}, {"symbol": "NSE:INFY", "market": "stock"}],
}
APPROVAL_SECONDS = 900
SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9:._-]{0,29}$")
NUMBER_BOUNDS = {
    "capital": (1.0, 1e9), "max_position_pct": (0.1, 100.0), "stop_loss_pct": (0.1, 50.0),
    "take_profit_pct": (0.1, 500.0), "daily_loss_limit": (0.01, 1e9),
    "daily_profit_target": (0.0, 1e10), "fee_bps": (0.0, 500.0), "approval_threshold": (0.0, 1e10),
}
INT_BOUNDS = {
    "max_open_positions": (1, 50), "max_trades_per_day": (1, 500), "fast_window": (2, 100),
    "slow_window": (3, 400), "interval_seconds": (60, 86400),
}


def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS trading_settings (
            tenant_id TEXT PRIMARY KEY REFERENCES tenants(id), body TEXT NOT NULL,
            updated_by TEXT REFERENCES users(id), updated_at REAL NOT NULL,
            acknowledged_by TEXT REFERENCES users(id), acknowledged_at REAL,
            next_run_at REAL, last_run_at REAL, last_result TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS trading_positions (
            id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id),
            symbol TEXT NOT NULL, market TEXT NOT NULL, mode TEXT NOT NULL,
            quantity REAL NOT NULL, entry_price REAL NOT NULL, entry_fee REAL NOT NULL,
            stop_price REAL NOT NULL, target_price REAL NOT NULL, opened_at REAL NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('open','closed')),
            exit_price REAL, exit_fee REAL, closed_at REAL, realized_pnl REAL, exit_reason TEXT)""")
        db.execute("CREATE INDEX IF NOT EXISTS trading_positions_tenant ON trading_positions(tenant_id,status,closed_at)")
        db.execute("""CREATE TABLE IF NOT EXISTS trading_orders (
            id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id),
            symbol TEXT NOT NULL, market TEXT NOT NULL, mode TEXT NOT NULL,
            side TEXT NOT NULL CHECK(side IN ('buy','sell')), quantity REAL NOT NULL, price REAL NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('filled','requires_approval','submitted','rejected','expired','failed')),
            reason TEXT NOT NULL, position_id TEXT, created_at REAL NOT NULL, expires_at REAL,
            decided_by TEXT REFERENCES users(id), decided_at REAL, broker_ref TEXT, error TEXT)""")
        db.execute("CREATE INDEX IF NOT EXISTS trading_orders_tenant ON trading_orders(tenant_id,created_at)")
        db.execute("""CREATE TABLE IF NOT EXISTS trading_prices (
            symbol TEXT NOT NULL, at REAL NOT NULL, price REAL NOT NULL, PRIMARY KEY(symbol,at))""")


# Settings ---------------------------------------------------------------------------------

def _load(db, tenant):
    row = db.execute("SELECT * FROM trading_settings WHERE tenant_id=?", (tenant,)).fetchone()
    settings = {**DEFAULTS, **json.loads(row["body"])} if row else dict(DEFAULTS)
    return settings, (dict(row) if row else None)


def validate_settings(body):
    unknown = set(body) - set(DEFAULTS)
    if unknown:
        raise ValueError("Unknown setting: " + sorted(unknown)[0])
    settings = {**DEFAULTS, **body}
    for key in ("enabled", "auto_run"):
        if type(settings[key]) is not bool:
            raise ValueError(f"{key} must be true or false")
    if settings["mode"] not in ("paper", "live"):
        raise ValueError("Mode must be paper or live")
    if settings["live_approval"] not in ("every_order", "above_threshold"):
        raise ValueError("live_approval must be every_order or above_threshold")
    if not isinstance(settings["currency"], str) or not re.fullmatch(r"[A-Z]{3,5}", settings["currency"]):
        raise ValueError("Currency must be a 3 to 5 letter code")
    for key, (low, high) in NUMBER_BOUNDS.items():
        value = settings[key]
        if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"{key} must be between {low:g} and {high:g}")
        settings[key] = float(value)
    for key, (low, high) in INT_BOUNDS.items():
        if type(settings[key]) is not int or not low <= settings[key] <= high:
            raise ValueError(f"{key} must be a whole number from {low} to {high}")
    if settings["slow_window"] <= settings["fast_window"]:
        raise ValueError("slow_window must be greater than fast_window")
    if settings["daily_loss_limit"] > settings["capital"]:
        raise ValueError("daily_loss_limit cannot exceed capital")
    try:
        ZoneInfo(settings["timezone"])
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise ValueError("Unknown timezone") from None
    symbols = settings["symbols"]
    if not isinstance(symbols, list) or len(symbols) > 25:
        raise ValueError("Use up to 25 symbols")
    seen = set()
    cleaned = []
    for item in symbols:
        if not isinstance(item, dict) or set(item) != {"symbol", "market"}:
            raise ValueError("Each symbol needs symbol and market")
        symbol = item["symbol"].strip().upper() if isinstance(item["symbol"], str) else ""
        if not SYMBOL.fullmatch(symbol) or item["market"] not in ("crypto", "stock"):
            raise ValueError("Symbols use letters, digits and : . _ - with market crypto or stock")
        if symbol in seen:
            raise ValueError("Symbols must be unique")
        seen.add(symbol)
        cleaned.append({"symbol": symbol, "market": item["market"]})
    settings["symbols"] = cleaned
    return settings


def update_settings(uid, tenant, body, acknowledge_risk=False):
    settings = validate_settings(body)
    now = time.time()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        role = require_membership(db, uid, tenant)
        if role not in ("owner", "admin"):
            raise PermissionError("Trading settings require administrator")
        _, row = _load(db, tenant)
        acknowledged_by = row["acknowledged_by"] if row else None
        acknowledged_at = row["acknowledged_at"] if row else None
        if settings["mode"] == "live":
            if role != "owner":
                raise PermissionError("Only the organization owner can turn on live trading")
            if not acknowledge_risk:
                raise ValueError("Acknowledge the risk disclosure to turn on live trading")
            missing = sorted({s["market"] for s in settings["symbols"]} - {m for m in ("crypto", "stock") if trading_brokers.broker_for(m)})
            if missing:
                raise ValueError("Live trading needs broker credentials on the server for: " + ", ".join(missing))
            acknowledged_by, acknowledged_at = uid, now
        next_run = now if settings["enabled"] and settings["auto_run"] else None
        if row:
            db.execute("""UPDATE trading_settings SET body=?,updated_by=?,updated_at=?,acknowledged_by=?,
                       acknowledged_at=?,next_run_at=? WHERE tenant_id=?""",
                       (json.dumps(settings), uid, now, acknowledged_by, acknowledged_at, next_run, tenant))
        else:
            db.execute("""INSERT INTO trading_settings(tenant_id,body,updated_by,updated_at,acknowledged_by,
                       acknowledged_at,next_run_at) VALUES (?,?,?,?,?,?,?)""",
                       (tenant, json.dumps(settings), uid, now, acknowledged_by, acknowledged_at, next_run))
    return settings


# Accounting -------------------------------------------------------------------------------

def day_start(settings, now):
    local = datetime.fromtimestamp(now, ZoneInfo(settings["timezone"]))
    return local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def _today(db, tenant, settings, now):
    start = day_start(settings, now)
    mode = settings["mode"]
    realized = db.execute(
        "SELECT COALESCE(SUM(realized_pnl),0) AS total, COUNT(*) AS n FROM trading_positions "
        "WHERE tenant_id=? AND mode=? AND status='closed' AND closed_at>=?", (tenant, mode, start)).fetchone()
    entries = db.execute(
        "SELECT COUNT(*) AS n FROM trading_orders WHERE tenant_id=? AND mode=? AND side='buy' AND created_at>=? "
        "AND status IN ('filled','requires_approval','submitted')", (tenant, mode, start)).fetchone()["n"]
    return {"realized_pnl": round(float(realized["total"]), 2), "closed_trades": realized["n"], "entries": entries}


def halt_reason(settings, realized, stopped=False):
    if stopped:
        return "automation_stopped"
    if realized <= -settings["daily_loss_limit"]:
        return "daily_loss_limit_reached"
    if settings["daily_profit_target"] and realized >= settings["daily_profit_target"]:
        return "daily_profit_target_reached"
    return None


def _fee(settings, notional):
    return notional * settings["fee_bps"] / 10000


def _open_positions(db, tenant, mode):
    return [dict(r) for r in db.execute(
        "SELECT * FROM trading_positions WHERE tenant_id=? AND mode=? AND status='open' ORDER BY opened_at", (tenant, mode))]


def _cash(db, tenant, settings):
    realized = db.execute("SELECT COALESCE(SUM(realized_pnl),0) AS total FROM trading_positions WHERE tenant_id=? AND mode=? AND status='closed'",
                          (tenant, settings["mode"])).fetchone()["total"]
    committed = sum(p["quantity"] * p["entry_price"] + p["entry_fee"] for p in _open_positions(db, tenant, settings["mode"]))
    return settings["capital"] + float(realized) - committed


def _open_position(db, tenant, settings, symbol, market, quantity, price, now):
    pid = str(uuid.uuid4())
    db.execute("""INSERT INTO trading_positions(id,tenant_id,symbol,market,mode,quantity,entry_price,entry_fee,
               stop_price,target_price,opened_at,status) VALUES (?,?,?,?,?,?,?,?,?,?,?,'open')""",
               (pid, tenant, symbol, market, settings["mode"], quantity, price, _fee(settings, quantity * price),
                price * (1 - settings["stop_loss_pct"] / 100), price * (1 + settings["take_profit_pct"] / 100), now))
    return pid


def _close_position(db, settings, position, price, reason, now):
    exit_fee = _fee(settings, position["quantity"] * price)
    pnl = (price - position["entry_price"]) * position["quantity"] - position["entry_fee"] - exit_fee
    db.execute("""UPDATE trading_positions SET status='closed',exit_price=?,exit_fee=?,closed_at=?,realized_pnl=?,exit_reason=?
               WHERE id=? AND status='open'""", (price, exit_fee, now, round(pnl, 6), reason, position["id"]))
    return pnl


def _record_order(db, tenant, settings, symbol, market, side, quantity, price, status, reason, now, position_id=None):
    oid = str(uuid.uuid4())
    db.execute("""INSERT INTO trading_orders(id,tenant_id,symbol,market,mode,side,quantity,price,status,reason,
               position_id,created_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (oid, tenant, symbol, market, settings["mode"], side, quantity, price, status, reason, position_id, now,
                now + APPROVAL_SECONDS if status == "requires_approval" else None))
    return oid


# Strategy ---------------------------------------------------------------------------------

def _mean(values):
    return math.fsum(values) / len(values)


def signal(closes, fast, slow):
    """Moving-average crossover: 'buy' on an upward cross, 'exit' while fast is below slow."""
    if len(closes) < slow + 1:
        return None
    now_fast, now_slow = _mean(closes[-fast:]), _mean(closes[-slow:])
    prev_fast, prev_slow = _mean(closes[-fast - 1:-1]), _mean(closes[-slow - 1:-1])
    if prev_fast <= prev_slow and now_fast > now_slow:
        return "buy"
    if now_fast < now_slow:
        return "exit"
    return "hold"


def _clean_prices(settings, prices):
    if not isinstance(prices, dict) or len(prices) > 25:
        raise ValueError("Prices must map up to 25 symbols to price lists")
    markets = {s["symbol"]: s["market"] for s in settings["symbols"]}
    cleaned = {}
    for symbol, closes in prices.items():
        if symbol not in markets:
            raise ValueError(f"{symbol} is not in the trading symbols")
        if not isinstance(closes, list) or not 1 <= len(closes) <= 1000 or any(
                type(v) not in (int, float) or not math.isfinite(v) or not 0 < v < 1e12 for v in closes):
            raise ValueError(f"{symbol} needs 1 to 1000 positive prices, oldest first")
        cleaned[symbol] = [float(v) for v in closes]
    return cleaned


def size_order(settings, price, market, cash, realized, open_risk):
    """Largest quantity within the position cap, cash, and the remaining daily loss allowance."""
    loss_budget = settings["daily_loss_limit"] + min(0.0, realized) - open_risk
    if loss_budget <= 0:
        return 0
    risk_per_notional = settings["stop_loss_pct"] / 100 + 2 * settings["fee_bps"] / 10000
    notional = min(settings["capital"] * settings["max_position_pct"] / 100,
                   loss_budget / risk_per_notional, cash / (1 + settings["fee_bps"] / 10000))
    if notional <= 0:
        return 0
    quantity = notional / price
    quantity = math.floor(quantity) if market == "stock" else math.floor(quantity * 1e6) / 1e6
    return quantity if quantity * price >= 1 else 0


def _position_risk(settings, position):
    return position["quantity"] * (position["entry_price"] - position["stop_price"]) + position["entry_fee"] + _fee(
        settings, position["quantity"] * position["stop_price"])


def needs_approval(settings, side, notional):
    if settings["live_approval"] == "every_order":
        return True
    return side == "buy" and notional > settings["approval_threshold"]


def _execute_live(db, tenant, settings, order, broker_for, uid, now):
    """Submit a recorded live order to the broker and update positions. Returns the action."""
    broker = broker_for(order["market"])
    action = {"order_id": order["id"], "symbol": order["symbol"], "side": order["side"], "reason": order["reason"]}
    if not broker:
        error = "No broker credentials are configured for " + order["market"]
    else:
        try:
            reference = broker.place_market_order(order["symbol"], order["side"], order["quantity"])
            error = None
        except trading_brokers.BrokerError as failure:
            error = str(failure)[:300]
    if error:
        db.execute("UPDATE trading_orders SET status='failed',decided_by=?,decided_at=?,error=? WHERE id=?", (uid, now, error, order["id"]))
        return {**action, "status": "failed", "error": error}
    position_id, pnl = order["position_id"], 0.0
    if order["side"] == "buy":
        position_id = _open_position(db, tenant, settings, order["symbol"], order["market"], order["quantity"], order["price"], now)
    else:
        position = db.execute("SELECT * FROM trading_positions WHERE id=? AND status='open'", (position_id,)).fetchone()
        if position:
            pnl = _close_position(db, settings, dict(position), order["price"], order["reason"], now)
    db.execute("UPDATE trading_orders SET status='submitted',decided_by=?,decided_at=?,broker_ref=?,position_id=? WHERE id=?",
               (uid, now, reference, position_id, order["id"]))
    return {**action, "status": "submitted", "broker_ref": reference, "realized_pnl": round(pnl, 2)}


def _live_order(db, tenant, settings, symbol, market, side, quantity, price, reason, now, broker_for, position_id=None):
    held = needs_approval(settings, side, quantity * price)
    oid = _record_order(db, tenant, settings, symbol, market, side, quantity, price,
                        "requires_approval" if held else "submitted", reason, now, position_id)
    if held:
        return {"order_id": oid, "symbol": symbol, "side": side, "status": "requires_approval", "reason": reason}
    order = {"id": oid, "symbol": symbol, "market": market, "side": side, "quantity": quantity,
             "price": price, "reason": reason, "position_id": position_id}
    return _execute_live(db, tenant, settings, order, broker_for, None, now)


def _tick(db, tenant, settings, prices, now, broker_for=None):
    broker_for = broker_for or trading_brokers.broker_for
    stopped = bool(db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?", (tenant,)).fetchone())
    db.execute("UPDATE trading_orders SET status='expired' WHERE tenant_id=? AND status='requires_approval' AND expires_at<=?", (tenant, now))
    result = {"mode": settings["mode"], "actions": [], "signals": {}, "halted": None}
    if stopped:
        result["halted"] = "automation_stopped"
        return result
    live = settings["mode"] == "live"
    markets = {s["symbol"]: s["market"] for s in settings["symbols"]}
    pending = {r["symbol"] for r in db.execute(
        "SELECT symbol FROM trading_orders WHERE tenant_id=? AND mode=? AND status='requires_approval'", (tenant, settings["mode"]))}
    today = _today(db, tenant, settings, now)
    realized = today["realized_pnl"]

    # Exits first: protective exits run even when new entries are halted.
    for position in _open_positions(db, tenant, settings["mode"]):
        closes = prices.get(position["symbol"])
        if not closes or position["symbol"] in pending:
            continue
        last = closes[-1]
        trend = signal(closes, settings["fast_window"], settings["slow_window"])
        reason = ("stop_loss" if last <= position["stop_price"] else
                  "take_profit" if last >= position["target_price"] else
                  "trend_exit" if trend == "exit" else None)
        if not reason:
            continue
        if live:
            action = _live_order(db, tenant, settings, position["symbol"], position["market"], "sell",
                                 position["quantity"], last, reason, now, broker_for, position["id"])
            result["actions"].append(action)
            if action["status"] == "requires_approval":
                pending.add(position["symbol"])
            elif action["status"] == "submitted":
                realized += action["realized_pnl"]
        else:
            pnl = _close_position(db, settings, position, last, reason, now)
            realized += pnl
            oid = _record_order(db, tenant, settings, position["symbol"], position["market"], "sell",
                                position["quantity"], last, "filled", reason, now, position["id"])
            result["actions"].append({"order_id": oid, "symbol": position["symbol"], "side": "sell", "status": "filled",
                                      "reason": reason, "realized_pnl": round(pnl, 2)})

    result["halted"] = halt_reason(settings, realized)
    open_positions = _open_positions(db, tenant, settings["mode"])
    held = {p["symbol"] for p in open_positions}
    entries = today["entries"]
    open_count = len(open_positions) + len([s for s in pending if s not in held])
    open_risk = sum(_position_risk(settings, p) for p in open_positions)
    cash = _cash(db, tenant, settings)
    for symbol, closes in prices.items():
        trend = signal(closes, settings["fast_window"], settings["slow_window"])
        result["signals"][symbol] = trend or "insufficient_history"
        if result["halted"] or trend != "buy" or symbol in held or symbol in pending:
            continue
        if entries >= settings["max_trades_per_day"] or open_count >= settings["max_open_positions"]:
            continue
        price = closes[-1]
        quantity = size_order(settings, price, markets[symbol], cash, realized, open_risk)
        if not quantity:
            continue
        if live:
            action = _live_order(db, tenant, settings, symbol, markets[symbol], "buy", quantity, price, "trend_entry", now, broker_for)
            result["actions"].append(action)
            if action["status"] == "failed":
                continue
            if action["status"] == "submitted":
                cash -= quantity * price * (1 + settings["fee_bps"] / 10000)
        else:
            pid = _open_position(db, tenant, settings, symbol, markets[symbol], quantity, price, now)
            oid = _record_order(db, tenant, settings, symbol, markets[symbol], "buy", quantity, price, "filled", "trend_entry", now, pid)
            result["actions"].append({"order_id": oid, "symbol": symbol, "side": "buy", "status": "filled", "reason": "trend_entry", "quantity": quantity})
            cash -= quantity * price * (1 + settings["fee_bps"] / 10000)
        entries += 1
        open_count += 1
        open_risk += quantity * price * (settings["stop_loss_pct"] / 100 + 2 * settings["fee_bps"] / 10000)
    result["today"] = {**_today(db, tenant, settings, now), "halted": result["halted"]}
    return result


def run(uid, tenant, prices=None, now=None, fetch=None, quote=None, broker_for=None):
    """Run one agent cycle. Prices map symbol to recent closes, oldest first.

    Without prices, the agent uses its market-data feeds (see _feed).
    """
    now = now or time.time()
    with connection() as db:
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Running the trading agent requires administrator")
        settings, _ = _load(db, tenant)
    if not settings["enabled"]:
        raise ValueError("Turn on the trading agent first")
    prices = _clean_prices(settings, prices) if prices else _feed(settings, fetch, quote, now)
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        require_membership(db, uid, tenant)
        settings, _ = _load(db, tenant)
        result = _tick(db, tenant, settings, prices, now, broker_for)
        db.execute("UPDATE trading_settings SET last_run_at=?,last_result=? WHERE tenant_id=?", (now, json.dumps(result), tenant))
    return result


def _feed(settings, fetch=None, quote=None, now=None):
    """Crypto: recent candles from the public feed. Stocks: last prices from the broker quote API,
    stored each run so the strategy builds its own history (it trades once enough samples exist)."""
    fetch = fetch or trading_brokers.crypto_closes
    now = now or time.time()
    prices = {}
    stocks = [s["symbol"] for s in settings["symbols"] if s["market"] == "stock"]
    for item in settings["symbols"]:
        if item["market"] == "crypto":
            prices[item["symbol"]] = fetch(item["symbol"], settings["slow_window"] + 2)
    if stocks:
        quote = quote or trading_brokers.stock_quotes
        latest = quote(stocks)
        with connection() as db:
            for symbol in stocks:
                if symbol in latest:
                    db.execute("INSERT OR IGNORE INTO trading_prices(symbol,at,price) VALUES (?,?,?)", (symbol, now, latest[symbol]))
                    rows = db.execute("SELECT price FROM trading_prices WHERE symbol=? ORDER BY at DESC LIMIT ?",
                                      (symbol, settings["slow_window"] + 2)).fetchall()
                    prices[symbol] = [r["price"] for r in reversed(rows)]
            db.execute("DELETE FROM trading_prices WHERE at<?", (now - 30 * 86400,))
    if not prices:
        raise ValueError("No market data: add crypto symbols, configure the stock broker, or supply prices")
    return prices


def run_due(now=None, fetch=None, quote=None, broker_for=None):
    """Worker entry point: run scheduled cycles for tenants with auto-run turned on."""
    now = now or time.time()
    with connection() as db:
        due = [r["tenant_id"] for r in db.execute(
            "SELECT tenant_id FROM trading_settings WHERE next_run_at IS NOT NULL AND next_run_at<=? ORDER BY next_run_at LIMIT 20", (now,))]
    ran = 0
    for tenant in due:
        with connection() as db:
            settings, _ = _load(db, tenant)
            db.execute("UPDATE trading_settings SET next_run_at=? WHERE tenant_id=?",
                       (now + settings["interval_seconds"] if settings["enabled"] and settings["auto_run"] else None, tenant))
        if not (settings["enabled"] and settings["auto_run"]):
            continue
        try:
            prices = _feed(settings, fetch, quote, now)
        except (ValueError, trading_brokers.BrokerError) as error:
            result = {"error": str(error)}
        else:
            with connection() as db:
                db.execute("BEGIN IMMEDIATE")
                settings, _ = _load(db, tenant)
                result = _tick(db, tenant, settings, prices, now, broker_for)
        with connection() as db:
            db.execute("UPDATE trading_settings SET last_run_at=?,last_result=? WHERE tenant_id=?", (now, json.dumps(result), tenant))
        ran += 1
    return ran


# Approvals --------------------------------------------------------------------------------

def decide(uid, tenant, order_id, decision, now=None, broker_for=None):
    """Approve or reject a pending live order. Approval submits it to the broker."""
    if decision not in ("approved", "rejected"):
        raise ValueError("Invalid decision")
    now = now or time.time()
    broker_for = broker_for or trading_brokers.broker_for
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Trade approval requires administrator")
        order = db.execute("SELECT * FROM trading_orders WHERE id=? AND tenant_id=? AND status='requires_approval'", (order_id, tenant)).fetchone()
        if not order:
            raise LookupError("Pending order not found")
        order = dict(order)
        if order["expires_at"] <= now:
            db.execute("UPDATE trading_orders SET status='expired' WHERE id=?", (order_id,))
            raise LookupError("Approval window expired; the agent will re-evaluate on its next run")
        if decision == "rejected":
            db.execute("UPDATE trading_orders SET status='rejected',decided_by=?,decided_at=? WHERE id=?", (uid, now, order_id))
            return {"id": order_id, "status": "rejected"}
        settings, _ = _load(db, tenant)
        if db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?", (tenant,)).fetchone():
            raise PermissionError("Automation is stopped")
        if settings["mode"] != "live" or not settings["enabled"]:
            raise ValueError("Live trading is turned off")
        if order["side"] == "buy":
            reason = halt_reason(settings, _today(db, tenant, settings, now)["realized_pnl"])
            if reason:
                raise ValueError("New entries are halted: " + reason.replace("_", " "))
        if not broker_for(order["market"]):
            raise ValueError("No broker credentials are configured for " + order["market"])
        action = _execute_live(db, tenant, settings, order, broker_for, uid, now)
    return {"id": order_id, "status": action["status"], **{k: action[k] for k in ("broker_ref", "error") if k in action}}


# Reads ------------------------------------------------------------------------------------

def pending_approvals(db, tenant, now=None):
    now = now or time.time()
    return [dict(r) for r in db.execute(
        """SELECT id,symbol,market,side,quantity,price,reason,created_at,expires_at FROM trading_orders
           WHERE tenant_id=? AND status='requires_approval' AND expires_at>? ORDER BY created_at DESC LIMIT 20""", (tenant, now))]


def overview(uid, tenant, now=None):
    now = now or time.time()
    with connection() as db:
        role = require_membership(db, uid, tenant)
        settings, row = _load(db, tenant)
        stopped = bool(db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?", (tenant,)).fetchone())
        today = _today(db, tenant, settings, now)
        positions = _open_positions(db, tenant, settings["mode"])
        orders = [dict(r) for r in db.execute(
            """SELECT id,symbol,market,mode,side,quantity,price,status,reason,created_at,expires_at,broker_ref,error
               FROM trading_orders WHERE tenant_id=? ORDER BY created_at DESC,id LIMIT 50""", (tenant,))]
        closed = [dict(r) for r in db.execute(
            """SELECT id,symbol,market,mode,quantity,entry_price,exit_price,realized_pnl,exit_reason,opened_at,closed_at
               FROM trading_positions WHERE tenant_id=? AND status='closed' ORDER BY closed_at DESC LIMIT 20""", (tenant,))]
        approvals = pending_approvals(db, tenant, now)
        cash = _cash(db, tenant, settings)
    return {
        "settings": settings, "role": role, "disclaimer": DISCLAIMER,
        "brokers": trading_brokers.configured_brokers(),
        "risk_acknowledged_at": row["acknowledged_at"] if row else None,
        "last_run_at": row["last_run_at"] if row else None,
        "last_result": json.loads(row["last_result"]) if row and row["last_result"] else None,
        "next_run_at": row["next_run_at"] if row else None,
        "today": {**today, "halted": halt_reason(settings, today["realized_pnl"], stopped),
                  "loss_limit": settings["daily_loss_limit"], "profit_target": settings["daily_profit_target"]},
        "cash": round(cash, 2), "positions": positions, "orders": orders, "closed_positions": closed,
        "pending_approvals": approvals,
    }
