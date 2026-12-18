import json
import tempfile
import unittest
from unittest.mock import patch

from services.core import storage, identity, plans, runtime, trading, trading_brokers, control_tower, scheduling, artifacts, browser_sessions

NOW = 1_800_000_000.0  # fixed clock: 2027-01-15 08:00 UTC


def rising(start=100.0, n=25):
    """Flat history, then a jump that makes the 5/20 average cross upward on the last bar."""
    return [start] * (n - 1) + [start * 1.05]


class FakeBroker:
    name = "Fake"

    def __init__(self, fail=False):
        self.orders, self.fail = [], fail

    def place_market_order(self, symbol, side, quantity):
        if self.fail:
            raise trading_brokers.BrokerError("Broker returned HTTP 400")
        self.orders.append((symbol, side, quantity))
        return f"B-{len(self.orders)}"


class TradingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict("os.environ", {"AADHI_DATABASE_URL": "", "AADHI_DB_PATH": directory.name + "/test.db"})
        env.start()
        self.addCleanup(env.stop)
        for module in (storage, plans, runtime, scheduling, artifacts, browser_sessions, trading):
            module.initialize()
        owner = identity.register("owner@example.test", "long-password-a", "A")
        self.uid, self.tid = owner["user_id"], owner["tenant_id"]
        self.symbols = [{"symbol": "BTCUSDT", "market": "crypto"}, {"symbol": "NSE:INFY", "market": "stock"}]

    def configure(self, **changes):
        return trading.update_settings(self.uid, self.tid, {"enabled": True, "symbols": self.symbols, **changes})

    def test_defaults_are_paper_and_off(self):
        view = trading.overview(self.uid, self.tid, NOW)
        self.assertEqual(view["settings"]["mode"], "paper")
        self.assertFalse(view["settings"]["enabled"])
        self.assertIn("cannot guarantee", view["disclaimer"])
        with self.assertRaises(ValueError):
            trading.run(self.uid, self.tid, {"BTCUSDT": rising()}, NOW)

    def test_settings_validation(self):
        for bad in ({"stop_loss_pct": 0}, {"mode": "margin"}, {"fast_window": 20, "slow_window": 10},
                    {"daily_loss_limit": 10**7}, {"symbols": [{"symbol": "bad sym", "market": "crypto"}]},
                    {"timezone": "Mars/Base"}, {"leverage": 10}, {"live_approval": "never"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.configure(**bad)

    def test_paper_entry_respects_position_and_loss_budget(self):
        self.configure(capital=100000, max_position_pct=10, stop_loss_pct=2, daily_loss_limit=1000, fee_bps=0)
        result = trading.run(self.uid, self.tid, {"BTCUSDT": rising(), "NSE:INFY": rising(1500)}, NOW)
        buys = [a for a in result["actions"] if a["side"] == "buy"]
        self.assertEqual(len(buys), 2)
        # Position cap is 10,000, but a 2% stop on 10,000 risks 200 each, within the 1,000 allowance.
        view = trading.overview(self.uid, self.tid, NOW)
        values = {p["symbol"]: p["quantity"] * p["entry_price"] for p in view["positions"]}
        self.assertLessEqual(values["BTCUSDT"], 10000 + 1e-6)
        stock = next(p for p in view["positions"] if p["symbol"] == "NSE:INFY")
        self.assertEqual(stock["quantity"], int(stock["quantity"]))
        self.assertAlmostEqual(stock["stop_price"], stock["entry_price"] * 0.98)

    def test_risk_budget_shrinks_size(self):
        self.configure(capital=100000, max_position_pct=50, stop_loss_pct=5, daily_loss_limit=500, fee_bps=0)
        trading.run(self.uid, self.tid, {"BTCUSDT": rising()}, NOW)
        position = trading.overview(self.uid, self.tid, NOW)["positions"][0]
        self.assertLessEqual(position["quantity"] * position["entry_price"] * 0.05, 500 + 1e-6)

    def test_stop_loss_then_daily_loss_limit_halts_entries(self):
        self.configure(stop_loss_pct=2, daily_loss_limit=150, max_position_pct=10, fee_bps=0)
        trading.run(self.uid, self.tid, {"BTCUSDT": rising()}, NOW)
        crash = rising() + [90.0]
        result = trading.run(self.uid, self.tid, {"BTCUSDT": crash}, NOW + 60)
        self.assertEqual(result["actions"][0]["reason"], "stop_loss")
        self.assertLess(result["today"]["realized_pnl"], 0)
        self.assertEqual(result["halted"], "daily_loss_limit_reached")
        again = trading.run(self.uid, self.tid, {"NSE:INFY": rising(1500)}, NOW + 120)
        self.assertEqual(again["actions"], [])

    def test_profit_target_stops_new_entries(self):
        self.configure(daily_profit_target=100, take_profit_pct=3, fee_bps=0, max_position_pct=10)
        trading.run(self.uid, self.tid, {"BTCUSDT": rising()}, NOW)
        result = trading.run(self.uid, self.tid, {"BTCUSDT": rising() + [120.0]}, NOW + 60)
        self.assertEqual(result["actions"][0]["reason"], "take_profit")
        self.assertEqual(result["halted"], "daily_profit_target_reached")
        blocked = trading.run(self.uid, self.tid, {"NSE:INFY": rising(1500)}, NOW + 120)
        self.assertEqual(blocked["actions"], [])
        # The next local day starts fresh.
        next_day = trading.run(self.uid, self.tid, {"NSE:INFY": rising(1500)}, NOW + 86400)
        self.assertEqual(next_day["actions"][0]["side"], "buy")

    def test_kill_switch_blocks_trading(self):
        self.configure()
        runtime.control(self.uid, self.tid, "stop")
        result = trading.run(self.uid, self.tid, {"BTCUSDT": rising()}, NOW)
        self.assertEqual(result["halted"], "automation_stopped")
        self.assertEqual(result["actions"], [])

    def test_live_requires_owner_acknowledgement_and_broker(self):
        with self.assertRaises(ValueError):  # no broker credentials on the server
            trading.update_settings(self.uid, self.tid, {"enabled": True, "mode": "live", "symbols": self.symbols}, True)
        with patch.object(trading_brokers, "broker_for", lambda market: FakeBroker()):
            with self.assertRaises(ValueError):
                trading.update_settings(self.uid, self.tid, {"enabled": True, "mode": "live", "symbols": self.symbols})
            trading.update_settings(self.uid, self.tid, {"enabled": True, "mode": "live", "symbols": self.symbols}, True)
            admin = identity.register("admin@example.test", "long-password-b", "B")
            code = identity.create_invitation(self.uid, self.tid, "admin@example.test")["code"]
            identity.accept_invitation(admin["user_id"], code)
            identity.change_member_role(self.uid, self.tid, "admin@example.test", "admin")
            with self.assertRaises(PermissionError):
                trading.update_settings(admin["user_id"], self.tid, {"enabled": True, "mode": "live", "symbols": self.symbols}, True)

    def go_live(self, broker, **changes):
        with patch.object(trading_brokers, "broker_for", lambda market: broker):
            trading.update_settings(self.uid, self.tid, {"enabled": True, "mode": "live", "symbols": self.symbols, "fee_bps": 0, **changes}, True)

    def test_live_order_waits_for_approval_in_control_tower(self):
        broker = FakeBroker()
        self.go_live(broker)
        result = trading.run(self.uid, self.tid, {"BTCUSDT": rising()}, NOW, broker_for=lambda m: broker)
        self.assertEqual(result["actions"][0]["status"], "requires_approval")
        self.assertEqual(broker.orders, [])
        with patch("services.core.trading.time.time", return_value=NOW):
            pending = control_tower.summary(self.uid, self.tid)["pending_trade_approvals"]
        self.assertEqual(len(pending), 1)
        decided = trading.decide(self.uid, self.tid, pending[0]["id"], "approved", NOW + 10, lambda m: broker)
        self.assertEqual(decided["status"], "submitted")
        self.assertEqual(broker.orders[0][:2], ("BTCUSDT", "buy"))
        self.assertEqual(len(trading.overview(self.uid, self.tid, NOW + 10)["positions"]), 1)

    def test_approval_expires(self):
        broker = FakeBroker()
        self.go_live(broker)
        order = trading.run(self.uid, self.tid, {"BTCUSDT": rising()}, NOW, broker_for=lambda m: broker)["actions"][0]
        with self.assertRaises(LookupError):
            trading.decide(self.uid, self.tid, order["order_id"], "approved", NOW + trading.APPROVAL_SECONDS + 1, lambda m: broker)
        self.assertEqual(broker.orders, [])

    def test_auto_policy_trades_within_threshold_and_exits_automatically(self):
        broker = FakeBroker()
        self.go_live(broker, live_approval="above_threshold", approval_threshold=20000, max_position_pct=10, stop_loss_pct=2, daily_loss_limit=1000)
        entry = trading.run(self.uid, self.tid, {"BTCUSDT": rising()}, NOW, broker_for=lambda m: broker)
        self.assertEqual(entry["actions"][0]["status"], "submitted")
        exit_ = trading.run(self.uid, self.tid, {"BTCUSDT": rising() + [90.0]}, NOW + 60, broker_for=lambda m: broker)
        self.assertEqual(exit_["actions"][0]["status"], "submitted")
        self.assertEqual([o[1] for o in broker.orders], ["buy", "sell"])

    def test_auto_policy_holds_large_entries(self):
        broker = FakeBroker()
        self.go_live(broker, live_approval="above_threshold", approval_threshold=100, max_position_pct=10)
        result = trading.run(self.uid, self.tid, {"BTCUSDT": rising()}, NOW, broker_for=lambda m: broker)
        self.assertEqual(result["actions"][0]["status"], "requires_approval")
        self.assertEqual(broker.orders, [])

    def test_broker_failure_is_recorded(self):
        broker = FakeBroker(fail=True)
        self.go_live(broker)
        order = trading.run(self.uid, self.tid, {"BTCUSDT": rising()}, NOW, broker_for=lambda m: broker)["actions"][0]
        decided = trading.decide(self.uid, self.tid, order["order_id"], "approved", NOW + 5, lambda m: broker)
        self.assertEqual(decided["status"], "failed")
        self.assertEqual(trading.overview(self.uid, self.tid, NOW + 5)["positions"], [])

    def test_scheduled_run_uses_feeds(self):
        self.configure(auto_run=True, interval_seconds=300)
        quotes = iter([{"NSE:INFY": 1500.0}] * 30)
        ran = trading.run_due(NOW + 1, fetch=lambda symbol, limit: rising(), quote=lambda symbols: next(quotes))
        self.assertEqual(ran, 1)
        view = trading.overview(self.uid, self.tid, NOW + 1)
        self.assertEqual([p["symbol"] for p in view["positions"]], ["BTCUSDT"])
        self.assertEqual(trading.run_due(NOW + 2, fetch=lambda s, l: rising(), quote=lambda s: {}), 0)
        self.assertEqual(trading.run_due(NOW + 302, fetch=lambda s, l: rising(), quote=lambda s: {}), 1)

    def test_tenant_isolation(self):
        self.configure()
        other = identity.register("other@example.test", "long-password-c", "C")
        with self.assertRaises(PermissionError):
            trading.overview(other["user_id"], self.tid)
        with self.assertRaises(PermissionError):
            trading.run(other["user_id"], self.tid, {"BTCUSDT": rising()}, NOW)


class BrokerAdapterTests(unittest.TestCase):
    def test_binance_signs_market_order(self):
        sent = []
        broker = trading_brokers.BinanceSpot("key", "secret", "https://example.test", send=lambda r: sent.append(r) or {"orderId": 42})
        self.assertEqual(broker.place_market_order("BTCUSDT", "buy", 0.0015), "42")
        body = sent[0].data.decode()
        self.assertIn("side=BUY", body)
        self.assertIn("quantity=0.0015", body)
        self.assertRegex(body, r"&signature=[0-9a-f]{64}$")
        self.assertEqual(sent[0].get_header("X-mbx-apikey"), "key")

    def test_kite_places_whole_share_orders(self):
        sent = []
        broker = trading_brokers.KiteConnect("key", "token", send=lambda r: sent.append(r) or {"data": {"order_id": "K1"}})
        self.assertEqual(broker.place_market_order("NSE:INFY", "sell", 3), "K1")
        self.assertIn("tradingsymbol=INFY", sent[0].data.decode())
        with self.assertRaises(trading_brokers.BrokerError):
            broker.place_market_order("NSE:INFY", "buy", 1.5)

    def test_crypto_closes_parses_klines(self):
        rows = [[0, "1", "2", "0.5", "1.5"], [1, "1", "2", "0.5", "1.75"]]
        self.assertEqual(trading_brokers.crypto_closes("BTCUSDT", 2, send=lambda r: rows), [1.5, 1.75])


class TradingApiTests(unittest.TestCase):
    def test_trading_endpoints(self):
        import os
        from fastapi.testclient import TestClient
        from services.core.main import app
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"AADHI_DB_PATH": directory + "/test.db", "AADHI_DATABASE_URL": ""}):
            with TestClient(app) as client:
                credentials = {"email": "t@example.test", "password": "long-password-t"}
                tenant = client.post("/api/register", json={**credentials, "tenant_name": "T"}).json()["tenant_id"]
                headers = {"Authorization": "Bearer " + client.post("/api/login", json=credentials).json()["access_token"]}
                base = f"/api/tenants/{tenant}/trading"
                self.assertEqual(client.get(base).status_code, 401)
                self.assertEqual(client.get(base, headers=headers).json()["settings"]["mode"], "paper")
                bad = client.put(base + "/settings", json={"settings": {"stop_loss_pct": 0}}, headers=headers)
                self.assertEqual(bad.status_code, 422)
                live = client.put(base + "/settings", json={"settings": {"enabled": True, "mode": "live"}, "acknowledge_risk": True}, headers=headers)
                self.assertEqual(live.status_code, 422)
                self.assertIn("broker credentials", live.json()["detail"])
                ok = client.put(base + "/settings", json={"settings": {"enabled": True}}, headers=headers)
                self.assertEqual(ok.status_code, 200)
                run = client.post(base + "/run", json={"prices": {"BTCUSDT": rising()}}, headers=headers)
                self.assertEqual(run.status_code, 200)
                self.assertEqual(run.json()["actions"][0]["status"], "filled")
                missing = client.post(base + "/orders/none/review", json={"decision": "approved"}, headers=headers)
                self.assertEqual(missing.status_code, 404)
                self.assertEqual(client.get("/trading").status_code, 200)


if __name__ == "__main__":
    unittest.main()
