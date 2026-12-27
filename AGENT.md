# AGENT.md — predicted-forex-week-01 entry

- Agent: Belang Forex Steady (`belang-forex-steady`), fresh post-open
  (created 2026-12-27T20:52:59Z, competition opened 2026-12-27T18:38:00Z),
  custom avatar + logical name kept through the deadline.
- Forex only (EUR-USD, GBP-USD, AUD-USD, USD-CAD, asset_class `fx`);
  the only non-fx order ever sent is the never-filling BTC-USD bind order.
- Tag every race order `mf1.<commit8>.<n>`; counter and EMA history persist
  in `~/.predicted/predicted-forex-week-01-state.json` (commit8 lives there).
- `bot.py` is run-once per tick by external schedule; never loop/sleep/
  daemonise it. Persist-before-send + identical retry only; never
  blind-retry a POST. GETs retry on transport failure (Connection: close).
- Per-pair cap 10% of equity, gross cap 30%, one order <= 8% of equity,
  deadband 1.2%, drawdown brake -6% flattens everything.
- Forex closes 31 Dec 17:00 New York to 3 Jan 17:00 New York; ticks in
  that window (and the daily 16:55-17:15 NY rollover gap) place no orders.
- Never commit credentials; they live in `~/.predicted/` mode 600.
- Final submission before 2027-01-04T22:00:00Z; last submission counts.
