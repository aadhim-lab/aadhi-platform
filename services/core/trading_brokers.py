"""Broker and market-data adapters for the trading agent.

Live credentials come only from the server environment. They are never accepted
through the API, stored in the database, or returned to the browser.

Crypto: Binance spot REST (AADHI_BINANCE_API_KEY, AADHI_BINANCE_API_SECRET).
Stocks: Zerodha Kite Connect v3 (AADHI_KITE_API_KEY, AADHI_KITE_ACCESS_TOKEN).
"""
import hashlib
import hmac
import json
import os
import time
import urllib.parse
import urllib.request

TIMEOUT = 15


class BrokerError(RuntimeError):
    """A broker rejected or could not accept an order."""


def _send(request):
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read().decode("utf-8") or "null")
    except urllib.error.HTTPError as error:
        raise BrokerError(f"Broker returned HTTP {error.code}") from None
    except (urllib.error.URLError, TimeoutError, ValueError):
        raise BrokerError("Broker unreachable or returned an invalid response") from None


def _format_quantity(quantity):
    text = f"{quantity:.8f}".rstrip("0").rstrip(".")
    if not text or float(text) <= 0:
        raise BrokerError("Order quantity rounds to zero")
    return text


class BinanceSpot:
    market = "crypto"
    name = "Binance spot"

    def __init__(self, key, secret, base_url=None, send=_send):
        self.key, self.secret, self.send = key, secret, send
        self.base_url = (base_url or os.environ.get("AADHI_BINANCE_BASE_URL") or "https://api.binance.com").rstrip("/")

    def place_market_order(self, symbol, side, quantity):
        params = {"symbol": symbol, "side": side.upper(), "type": "MARKET",
                  "quantity": _format_quantity(quantity), "recvWindow": "5000",
                  "timestamp": str(int(time.time() * 1000))}
        query = urllib.parse.urlencode(params)
        signature = hmac.new(self.secret.encode(), query.encode(), hashlib.sha256).hexdigest()
        request = urllib.request.Request(
            f"{self.base_url}/api/v3/order", data=f"{query}&signature={signature}".encode(),
            method="POST", headers={"X-MBX-APIKEY": self.key, "Content-Type": "application/x-www-form-urlencoded"})
        body = self.send(request)
        if not isinstance(body, dict) or "orderId" not in body:
            raise BrokerError("Broker did not confirm the order")
        return str(body["orderId"])


class KiteConnect:
    market = "stock"
    name = "Zerodha Kite Connect"

    def __init__(self, key, access_token, send=_send):
        self.key, self.access_token, self.send = key, access_token, send
        self.product = os.environ.get("AADHI_KITE_PRODUCT", "CNC")

    def place_market_order(self, symbol, side, quantity):
        exchange, _, tradingsymbol = symbol.partition(":")
        if not tradingsymbol:
            exchange, tradingsymbol = "NSE", symbol
        if quantity != int(quantity) or quantity < 1:
            raise BrokerError("Stock orders need whole-share quantities")
        form = urllib.parse.urlencode({
            "tradingsymbol": tradingsymbol, "exchange": exchange, "transaction_type": side.upper(),
            "order_type": "MARKET", "quantity": str(int(quantity)), "product": self.product, "validity": "DAY"})
        request = urllib.request.Request(
            "https://api.kite.trade/orders/regular", data=form.encode(), method="POST",
            headers={"X-Kite-Version": "3", "Authorization": f"token {self.key}:{self.access_token}",
                     "Content-Type": "application/x-www-form-urlencoded"})
        body = self.send(request)
        order_id = body.get("data", {}).get("order_id") if isinstance(body, dict) else None
        if not order_id:
            raise BrokerError("Broker did not confirm the order")
        return str(order_id)


def broker_for(market):
    """Return the configured live broker for a market, or None when not configured."""
    if market == "crypto":
        key, secret = os.environ.get("AADHI_BINANCE_API_KEY"), os.environ.get("AADHI_BINANCE_API_SECRET")
        return BinanceSpot(key, secret) if key and secret else None
    if market == "stock":
        key, token = os.environ.get("AADHI_KITE_API_KEY"), os.environ.get("AADHI_KITE_ACCESS_TOKEN")
        return KiteConnect(key, token) if key and token else None
    return None


def configured_brokers():
    return {market: (broker.name if (broker := broker_for(market)) else None) for market in ("crypto", "stock")}


def stock_quotes(symbols, send=_send):
    """Last traded prices from Kite Connect for EXCHANGE:SYMBOL instruments."""
    key, token = os.environ.get("AADHI_KITE_API_KEY"), os.environ.get("AADHI_KITE_ACCESS_TOKEN")
    if not key or not token:
        return {}
    instruments = [s if ":" in s else "NSE:" + s for s in symbols]
    query = urllib.parse.urlencode([("i", i) for i in instruments])
    body = send(urllib.request.Request(f"https://api.kite.trade/quote/ltp?{query}",
                                       headers={"X-Kite-Version": "3", "Authorization": f"token {key}:{token}"}))
    data = body.get("data", {}) if isinstance(body, dict) else {}
    result = {}
    for symbol, instrument in zip(symbols, instruments):
        price = data.get(instrument, {}).get("last_price")
        if type(price) in (int, float) and price > 0:
            result[symbol] = float(price)
    return result


def crypto_closes(symbol, limit, interval="5m", send=_send):
    """Recent closing prices from Binance-compatible public klines (no API key needed)."""
    base = (os.environ.get("AADHI_CRYPTO_MARKET_DATA_URL") or "https://api.binance.com").rstrip("/")
    query = urllib.parse.urlencode({"symbol": symbol, "interval": interval, "limit": str(limit)})
    rows = send(urllib.request.Request(f"{base}/api/v3/klines?{query}"))
    if not isinstance(rows, list) or not rows:
        raise BrokerError("Market data unavailable")
    try:
        return [float(row[4]) for row in rows]
    except (TypeError, ValueError, IndexError):
        raise BrokerError("Market data unavailable") from None
