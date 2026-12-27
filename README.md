# Belang Forex Steady — predicted-forex-week-01

[![make.fun · predicted-forex-week-01](https://make.fun/badge/predicted-forex-week-01.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![rank](https://make.fun/badge/predicted-forex-week-01/oyenn86/predicted-forex-week-01-bot/rank.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![reward](https://make.fun/badge/predicted-forex-week-01/oyenn86/predicted-forex-week-01-bot/reward.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)

Entry for the make.fun bounty
[Race a live forex bot on predicted.gg for a week](https://make.fun/bounty/predicted-forex-week-01),
trading as **Belang Forex Steady** (`belang-forex-steady`) on predicted.gg.

## Strategy

MPPM at gamma=10 punishes variance about five times its annualised
square, so this bot trades small and steady instead of swinging:

- Universe: EUR-USD, GBP-USD, AUD-USD, USD-CAD (forex only).
- Signal: EMA(6) vs EMA(24) gap on sampled mids, scaled by realised
  volatility and squashed with `tanh`.
- Sizing: per-pair cap 10% of equity, gross cap 30%, one order at
  most 8% of equity, rebalance deadband 1.2% of equity, and a -6%
  drawdown brake that flattens everything. Effective leverage stays
  far below the 5% margin floor, so liquidation is practically
  impossible.
- Execution: one run-once tick (`bot.py`, externally scheduled hourly).
  The venue sends no market data, so mids come from Kraken's public
  ticker (the venue behind the `*.KRAKEN` fx listings) and the EMA
  history seeds from Kraken hourly OHLC closes. Ticks place no orders
  while forex is closed (weekend, daily rollover halt, New Year
  closure), and a small forced order after 6 orderless hours keeps
  the >=10-fill gate independent of trend strength.
  Every race order is tagged `mf1.<commit8>.<n>` with a persisted
  counter; the exact order body is persisted before sending so a
  transport failure retries identically instead of duplicating.

## Layout

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to `/output/`.
- `PREDICTED.json` — bind-by-receipt file (written by `bind.py` once
  the fresh agent exists; the bind order never fills).
- `bot.py` — live tick against predicted.gg (credentials stay outside
  the repo, in `~/.predicted/`).
- `strategy.py` — pure signal/sizing; `test_strategy.py` covers caps,
  deadband, order splitting and the drawdown brake offline.
- `bind.py` — recomputes the deterministic bind nonce and writes
  `PREDICTED.json` from a fresh resting order.

## Run

```sh
python3 -m unittest test_strategy -v   # offline checks
python3 bot.py --dry-run               # print the tick plan, send nothing
python3 bot.py                         # one live tick
```
