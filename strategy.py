"""Pure signal/sizing for the predicted-forex-week-01 entry.

MPPM(gamma=10) punishes variance hard, so targets stay small: per-pair
cap 10% of equity, gross cap 30%, and a drawdown brake that flattens
everything. No I/O here; bot.py owns the network and state.
"""
import math

PAIRS = ["EUR-USD", "GBP-USD", "AUD-USD", "USD-CAD"]
PER_PAIR_CAP = 0.10
GROSS_CAP = 0.30
ORDER_CAP = 0.08
DEADBAND = 0.012
BRAKE_DRAWDOWN = -0.06


def ema(values, span):
    if not values:
        return None
    k = 2.0 / (span + 1.0)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1.0 - k)
    return out


def pair_signal(mids):
    """Trend strength in [-1, 1] from sampled mids; 0 until warmed up."""
    if len(mids) < 12:
        return 0.0
    fast, slow = ema(mids, 6), ema(mids, 24)
    if not slow:
        return 0.0
    diffs = [abs(b - a) / a for a, b in zip(mids, mids[1:]) if a]
    vol = math.sqrt(sum(d * d for d in diffs) / max(len(diffs), 1)) or 1e-6
    gap = (fast - slow) / slow
    return math.tanh(gap / (4.0 * vol))


def target_weights(history, equity, peak_equity):
    """history: {pair: [mid, ...]} -> {pair: weight of equity, signed}."""
    if peak_equity and equity / peak_equity - 1.0 <= BRAKE_DRAWDOWN:
        return {p: 0.0 for p in PAIRS}
    raw = {p: PER_PAIR_CAP * pair_signal(history.get(p, [])) for p in PAIRS}
    gross = sum(abs(w) for w in raw.values())
    if gross > GROSS_CAP:
        raw = {p: w * GROSS_CAP / gross for p, w in raw.items()}
    return raw


def plan_orders(equity, current, weights):
    """current/weights in USD notional / weight -> [(pair, delta_usd)].

    Skips deltas inside the deadband and splits anything above the
    per-order cap; the caller re-plans next tick for the remainder.
    """
    plan = []
    for pair in PAIRS:
        delta = weights.get(pair, 0.0) * equity - current.get(pair, 0.0)
        if abs(delta) < DEADBAND * equity:
            continue
        delta = max(-ORDER_CAP * equity, min(ORDER_CAP * equity, delta))
        plan.append((pair, delta))
    return plan
