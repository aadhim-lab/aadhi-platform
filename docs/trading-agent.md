# Crypto and stock trading agent

The Trading Agent (catalogue role 160, workspace page `/trading`) trades crypto
and stocks automatically under hard risk limits. It starts in **paper trading**
and stays there until an organization owner turns on live trading.

> No trading system can guarantee profit, a minimum daily return, or zero loss.
> The daily profit target is a stop rule, not a promise. Paper results do not
> predict live results. See the risk disclosure on the Trading page.

## How it runs

1. An owner or admin turns the agent on, picks symbols, and sets risk limits.
2. With **Run automatically** on, the worker runs a cycle every *Check every*
   seconds. **Run agent now** runs one cycle on demand. Admins can also run a
   cycle with their own price data.
3. Each cycle:
   - checks the Control Tower stop switch (a stopped organization places nothing);
   - closes open positions that hit their stop-loss or take-profit, or whose
     trend turned down (protective exits run even after the day is halted);
   - halts new entries for the rest of the trading day once realized P&L reaches
     the daily loss limit or the daily profit target;
   - opens new positions on an upward moving-average crossover (fast over slow),
     within the open-position and entries-per-day caps.

The trading day follows the configured time zone (default `Asia/Kolkata`).

## Position sizing

Each entry is the smallest of: the position cap (`max_position_pct` of
capital), available cash, and the size at which hitting the stop-loss would use
up the remaining daily loss allowance after the risk already open. Stock orders
use whole shares; crypto uses up to six decimals.

A stop-loss is checked at each cycle, so prices that gap past it between checks,
and broker fills at a different price, can lose more than the configured limit.

## Live trading

Live trading needs all of the following:

- broker credentials in the **server environment** for every market in use
  (they are never accepted through the API, stored in the database, or sent to
  the browser):

  | Market | Broker | Variables |
  |---|---|---|
  | Crypto | Binance spot | `AADHI_BINANCE_API_KEY`, `AADHI_BINANCE_API_SECRET`, optional `AADHI_BINANCE_BASE_URL` |
  | Stocks | Zerodha Kite Connect v3 | `AADHI_KITE_API_KEY`, `AADHI_KITE_ACCESS_TOKEN` (renew daily), optional `AADHI_KITE_PRODUCT` (default `CNC`) |

- the organization **owner** switching Trading mode to Live and ticking the risk
  acknowledgement.

**Live order approval** sets when a person is needed:

- *Approve every live order* (default): each order waits in Control Tower and on
  the Trading page for an owner or admin. Approvals expire after 15 minutes.
- *Auto within limits, approve large entries*: the agent places orders on its
  own within the risk limits, and holds only entries whose value is above the
  approval threshold. Protective exits are never held.

Use a broker API key restricted to spot or delivery trading, with withdrawals
turned off and an IP allowlist.

## Market data

- Crypto: recent 5-minute candles from the Binance public API
  (`AADHI_CRYPTO_MARKET_DATA_URL` overrides the host). Symbol prices are in the
  pair's quote currency, so set the agent currency to match (for example USDT
  for `BTCUSDT`).
- Stocks: last traded prices from Kite Connect, stored each cycle so the
  strategy builds its own history. It opens stock trades once it has collected
  slow-average-length + 1 samples. Without Kite credentials, supply stock prices
  with **Run with your own price data** or `POST /api/tenants/{tenant}/trading/run`.

## API

| Method | Path | Who |
|---|---|---|
| GET | `/api/tenants/{tenant}/trading` | members |
| PUT | `/api/tenants/{tenant}/trading/settings` | owner/admin; live mode owner only |
| POST | `/api/tenants/{tenant}/trading/run` | owner/admin |
| POST | `/api/tenants/{tenant}/trading/orders/{order}/review` | owner/admin |
