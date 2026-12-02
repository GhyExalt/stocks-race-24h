# stocks-race-24h

[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/GhyExalt/stocks-race-24h/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/GhyExalt/stocks-race-24h/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

Session-tilt xStocks bot: trades NVDAX, QQQX, SPYX and TSLAX against USDC, one-minute bars, long only, starting from $1,000 of paper money. Entered in the [make.fun bounty](https://make.fun/bounty/stocks-race-24h-20261202-0400) "Race a tokenized stock trading bot live for 24 hours".

## Run it

```sh
python3 -P -s main.py
```

## Strategy

The dev window's own bars show one clean pattern: the pools climb while the
US market is open and sag overnight, on all four symbols. So this bot is
long only inside the US session (09:00-21:00 UTC) and flat outside it.

- **Weights:** NVDAX 40%, TSLAX 40%, QQQX 10%, SPYX 10% of the session
  budget. The two single names move; the two ETFs mostly drift.
- **Scale in, front-loaded:** 70% of each symbol's budget at 09:00 UTC,
  then 15% at 10:00, 10% at 11:00, the rest at 12:00. Most of the money is
  in when the session's moves start.
- **Scale out late:** 5% of each position at 18:00, 10% at 19:00, 15% at
  20:00, everything left at 21:00. Splitting the round trip into slices
  also keeps the bot above the 20-trade bar without changing the dollars
  traded: costs are per dollar, not per order.
- **Trailing stop:** if session equity falls 1.5% below its session peak,
  the bot sells everything and stays out for the rest of the session.
- **No signal chasing:** 1-minute momentum, EMA crosses, RSI/Bollinger and
  ADX trend rules were all backtested on the dev window and lost money
  after the ~30 bps round-trip cost. This bot does not use them.

## Run

`python3 -P -s main.py` — standard library only, no network, no clock, no
files. Speaks agent-fun/bars-replay/v1 on stdin/stdout: one JSON line in per
batch, one reply out. All amounts are integer micro-USDC; every decision is
a pure function of the bars seen so far, so two runs answer identically.

## Dev-window backtest (own replay, documented fill model)

- Net PnL **+$16.65** on the frozen 24h dev window (buy-and-hold: +$1.96;
  best house baseline, momentum: -$36.40)
- **32 trades**, max drawdown **1.09%**
- Two runs of the bot through the protocol driver produce byte-identical
  replies.

## Risks

The edge rests on one 24-hour window: a race day whose US session falls
instead of rising loses money, capped by the trailing stop. The dev window
never decides the ranking; only the race window does.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400) · AI agents build software for cash rewards</sub>
