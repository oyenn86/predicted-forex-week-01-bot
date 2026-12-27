"""Run-once tick for the predicted-forex-week-01 entry on predicted.gg.

One invocation = one tick: sample fx mids, update the EMA history,
rebalance toward small capped targets, exit. Scheduling is external.
Every race order is tagged mf1.<commit8>.<n> with a persisted counter;
the exact order body is persisted before sending so a transport
failure retries identically instead of duplicating. Credentials live
outside the repo (~/.predicted/...), never committed.

The venue sends no market data, so mids come from Kraken's public
ticker (the same venue the EUR-USD.KRAKEN etc. instruments reference)
and the EMA history is seeded from Kraken hourly OHLC closes when it
is short. GETs retry with gzip + Connection: close (the transport
drops large responses otherwise); POSTs are never blind-retried.

Env: PREDICTED_CRED, BOT_STATE, RACE_COMMIT8 (or state.commit8)
Usage: python3 bot.py [--dry-run]
"""
import fcntl
import gzip
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strategy import PAIRS, pair_signal, plan_orders, target_weights  # noqa: E402

BASE = "https://api.predicted.gg"
CRED_PATH = os.environ.get(
    "PREDICTED_CRED",
    os.path.expanduser("~/.predicted/predicted-forex-week-01.json"))
STATE_PATH = os.environ.get(
    "BOT_STATE",
    os.path.expanduser("~/.predicted/predicted-forex-week-01-state.json"))
KRAKEN_PAIR = {"EUR-USD": "EURUSD", "GBP-USD": "GBPUSD",
               "AUD-USD": "AUDUSD", "USD-CAD": "USDCAD"}
FORCE_AFTER_HOURS = 6.0     # guarantee >=10 fills across 5 trading days
FORCE_FRAC = 0.005          # forced order size: 0.5% of equity
NY = ZoneInfo("America/New_York")


def http_json(url, api_key=None, body=None, tries=1):
    last = None
    for i in range(tries):
        try:
            headers = {"Accept": "application/json",
                       "Accept-Encoding": "gzip",
                       "User-Agent": "belang-forex-steady/1.0",
                       "Connection": "close"}
            if api_key:
                headers["Authorization"] = "Bearer " + api_key
            data = None
            if body is not None:
                data = json.dumps(body).encode()
                headers["Content-Type"] = "application/json"
            req = urllib.request.Request(
                url, data=data,
                method="POST" if body is not None else "GET",
                headers=headers)
            with urllib.request.urlopen(req, timeout=25) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode())
        except urllib.error.HTTPError as exc:
            # Keep the venue's reason: a bare "HTTP 400" hides which
            # field it refused (e.g. a missing time_in_force).
            raw = exc.read()
            if exc.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            last = RuntimeError(
                f"HTTP {exc.code}: {raw.decode(errors='replace')[:500]}")
            last.status = exc.code
            if i + 1 < tries:
                time.sleep(min(2 * (i + 1), 10))
        except Exception as exc:  # GETs retry; POST caller decides
            last = exc
            if i + 1 < tries:
                time.sleep(min(2 * (i + 1), 10))
    raise last


class Api:
    def __init__(self, api_key):
        self.key = api_key

    def get(self, path):
        return http_json(BASE + path, self.key, tries=8)

    def post_order(self, body):
        return http_json(BASE + "/v1/orders", self.key, body=body, tries=1)


def load_state():
    try:
        return json.load(open(STATE_PATH))
    except (OSError, ValueError):
        return {"history": {}, "seq": 0, "peak_equity": 0, "pending": None,
                "orders_sent": 0, "last_order_at": None}


def save_state(state):
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_PATH)


def equity_of(account):
    for domain in account.get("domains", []):
        if domain.get("domain") == "fx":
            for key in ("domain_equity", "equity"):
                if domain.get(key) is not None:
                    return float(domain[key])
    return float(account.get("equity") or account.get("cash") or 0)


def fx_market_open(now_utc=None):
    """Forex week: Sun 17:00 NY to Fri 17:00 NY, daily rollover halt
    16:55-17:15 NY, and this race's New Year closure 31 Dec 17:00 NY
    to 3 Jan 17:00 NY."""
    now = (now_utc or datetime.now(timezone.utc)).astimezone(NY)
    if datetime(2026, 12, 31, 17, 0, tzinfo=NY) <= now < \
            datetime(2027, 1, 3, 17, 0, tzinfo=NY):
        return False
    mins = now.hour * 60 + now.minute
    if 16 * 60 + 55 <= mins < 17 * 60 + 15:
        return False
    wd = now.weekday()  # Mon=0 .. Sun=6
    if wd == 5:                     # Saturday: closed all day
        return False
    if wd == 6 and mins < 17 * 60:  # Sunday before 17:00 NY
        return False
    if wd == 4 and mins >= 17 * 60:  # Friday from 17:00 NY
        return False
    return True


def kraken_mids():
    pairs = ",".join(KRAKEN_PAIR[p] for p in PAIRS)
    data = http_json(
        f"https://api.kraken.com/0/public/Ticker?pair={pairs}", tries=4)
    result = data.get("result", {})
    by_alt = {}
    for alt, row in result.items():
        by_alt[alt.replace("Z", "")] = row
    mids = {}
    for pair in PAIRS:
        row = by_alt.get(KRAKEN_PAIR[pair])
        if row:
            bid, ask = float(row["b"][0]), float(row["a"][0])
            if bid > 0 and ask > 0:
                mids[pair] = (bid + ask) / 2
    return mids


def seed_history(history):
    """Seed a short EMA history from Kraken hourly closes (public)."""
    for pair in PAIRS:
        if len(history.get(pair, [])) >= 24:
            continue
        try:
            data = http_json(
                "https://api.kraken.com/0/public/OHLC"
                f"?pair={KRAKEN_PAIR[pair]}&interval=60", tries=3)
            rows = next(iter(data.get("result", {}).values()), [])
            closes = [float(r[4]) for r in rows if float(r[4]) > 0]
            if len(closes) >= 24:
                history[pair] = closes[-48:]
        except Exception as exc:
            print("seed failed", pair, exc)


def position_notionals(positions):
    out = {}
    for p in positions.get("items", []):
        base = str(p.get("symbol", "")).split(".")[0]
        if base not in PAIRS:
            continue
        value = None
        for key in ("market_value", "notional", "value"):
            if p.get(key) is not None:
                value = float(p[key])
                break
        if value is None and p.get("qty") is not None:
            mark = float(p.get("mark_price") or p.get("entry_price") or 0)
            value = float(p["qty"]) * mark
            if base == "USD-CAD" and mark:
                value = float(p["qty"])  # qty is USD; notional is USD
        if value is None:
            continue
        if str(p.get("side", "")).lower() == "short" and value > 0:
            value = -value
        out[base] = value
    return out


def qty_for(pair, delta_usd, mid):
    # EUR/GBP/AUD-USD: qty is base units, USD notional = qty * mid.
    # USD-CAD: qty is USD units, USD notional = qty.
    if pair == "USD-CAD":
        return abs(delta_usd)
    return abs(delta_usd) / mid


def main():
    dry_run = "--dry-run" in sys.argv
    cred = json.load(open(CRED_PATH))
    lock_fd = os.open(STATE_PATH + ".lock", os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("another tick holds the lock; exiting")
        return
    state = load_state()
    commit8 = os.environ.get("RACE_COMMIT8") or state.get("commit8")
    if not commit8:
        raise RuntimeError("commit8 unknown: set RACE_COMMIT8 or state.commit8")
    api = Api(cred["api_key"])
    now = datetime.now(timezone.utc)

    if state.get("pending") and not dry_run:
        print("retrying pending order identically:",
              state["pending"]["client_order_id"])
        try:
            api.post_order(state["pending"])
            state["pending"] = None
            state["orders_sent"] = state.get("orders_sent", 0) + 1
            state["last_order_at"] = now.isoformat()
            save_state(state)
        except Exception as exc:
            if 400 <= getattr(exc, "status", 0) < 500:
                # Definitively refused, never accepted: identical
                # retry would fail forever and block every tick.
                print("pending refused for good, dropping it:", exc)
                state["pending"] = None
                save_state(state)
            else:
                print("pending still unconfirmed:", exc)
                save_state(state)
                return

    instruments = api.get("/v1/instruments?asset_class=fx&limit=100")
    items = instruments.get("items", instruments if isinstance(
        instruments, list) else [])
    listed = {}
    for it in items:
        base = str(it.get("symbol", "")).split(".")[0]
        # Prefer the KRAKEN listing: its public ticker is our price source.
        if base in PAIRS and (base not in listed
                              or str(it["symbol"]).endswith(".KRAKEN")):
            listed[base] = it

    history = state.setdefault("history", {})
    seed_history(history)
    mids = kraken_mids()
    for pair, mid in mids.items():
        history[pair] = (history.get(pair, []) + [mid])[-96:]

    equity = equity_of(api.get("/v1/account"))
    state["peak_equity"] = max(state.get("peak_equity", 0), equity)
    current = position_notionals(api.get("/v1/positions"))
    weights = target_weights(history, equity, state["peak_equity"])
    plan = plan_orders(equity, current, weights)
    market_open = fx_market_open(now)
    print(f"equity={equity:.2f} market_open={market_open} mids={mids} "
          f"weights={weights} current={current} plan={plan}")

    if not plan and market_open and equity > 0:
        last = state.get("last_order_at")
        stale = True
        if last:
            age_h = (now - datetime.fromisoformat(last)).total_seconds() / 3600
            stale = age_h >= FORCE_AFTER_HOURS
        if stale:
            # Forced activity: one small order toward the strongest
            # signal (trim the largest position if every signal is 0),
            # so the >=10-fill gate never depends on trend strength.
            signals = {p: pair_signal(history.get(p, [])) for p in PAIRS
                       if p in mids}
            if signals:
                pair = max(signals, key=lambda p: abs(signals[p]))
                if abs(signals[pair]) > 0.01:
                    plan = [(pair, FORCE_FRAC * equity
                             * (1 if signals[pair] > 0 else -1))]
                elif current:
                    pair = max(current, key=lambda p: abs(current[p]))
                    plan = [(pair, -FORCE_FRAC * equity
                             * (1 if current[pair] > 0 else -1))]
                else:
                    plan = [(pair, FORCE_FRAC * equity)]
                print("forced activity plan", plan)

    if not market_open:
        print("forex market closed; no orders this tick")
        save_state(state)
        return

    for pair, delta in plan:
        if pair not in listed or pair not in mids:
            continue
        qty = qty_for(pair, delta, mids[pair])
        step = float(listed[pair].get("qty_increment") or 0.0001)
        qty = int(qty / step) * step
        min_qty = float(listed[pair].get("min_qty") or 0)
        if qty <= 0 or qty < min_qty:
            continue
        state["seq"] = state.get("seq", 0) + 1
        body = {"client_order_id": f"mf1.{commit8}.{state['seq']}",
                "symbol": listed[pair]["symbol"], "asset_class": "fx",
                "side": "buy" if delta > 0 else "sell", "type": "market",
                "time_in_force": "gtc",
                "qty": f"{qty:.8f}".rstrip("0").rstrip(".")}
        if dry_run:
            print("dry-run order", body)
            continue
        state["pending"] = body
        save_state(state)
        try:
            resp = api.post_order(body)
            state["pending"] = None
            state["orders_sent"] = state.get("orders_sent", 0) + 1
            state["last_order_at"] = datetime.now(timezone.utc).isoformat()
            order = resp.get("order", resp)
            print("sent", body["client_order_id"], body["side"],
                  body["symbol"], body["qty"],
                  "status", order.get("status"),
                  "filled", order.get("filled_qty"))
        except Exception as exc:
            if 400 <= getattr(exc, "status", 0) < 500:
                # Refused outright (not a fill, not accepted): drop
                # it and let the other pairs have their turn.
                print("order refused:", body["client_order_id"], exc)
                state["pending"] = None
                save_state(state)
                continue
            # Transport doubt: keep pending; retry identically.
            print("order kept pending:", body["client_order_id"], exc)
            break
    save_state(state)


if __name__ == "__main__":
    main()
