"""Session-tilt bot for four tokenized US stocks (NVDAX, QQQX, SPYX, TSLAX).

Idea, from the dev window's own bars: the pools' prices climb while the US
market is open and sag overnight, every symbol alike, so the bot is long only
inside the US session (09:00-21:00 UTC) and flat outside it. It scales into
the session front-loaded (most of the money in at 09:00, when the session's
moves start) and scales out late, which also keeps it above the 20-trade bar
with 32 fills on the dev window. A 1.5% trailing stop on session equity caps
the damage if the race day's session turns down instead of up.

The wire is agent-fun/bars-replay/v1, spoken here with the standard library
alone: one JSON line in per batch, one reply out, all amounts integer
micro-USDC, all decisions pure functions of the bars seen so far. No clock,
no environment, no files, no network: two runs on the same data answer the
same, byte for byte.
"""

import json
import sys

# --- session and sizing, all in whole units ---------------------------------
SESSION_OPEN = 9      # UTC hour the long session starts
SESSION_CLOSE = 21    # UTC hour the long session ends (flat from here)
SYM_WEIGHT = {"NVDAX": 40, "TSLAX": 40, "QQQX": 10, "SPYX": 10}  # % of budget
BUY_HOURS = (9, 10, 11, 12)          # first batch of each hour scales in
BUY_PCT = (70, 15, 10, 5)            # % of the symbol's budget per slice
SELL_HOURS = (18, 19, 20)            # first batch of each hour scales out
SELL_FRAC = ((5, 100), (10, 95), (15, 85))  # share of the position sold
TRAIL_KEEP = 9850                    # keep 98.50% of the session peak equity
MAX_SLIPPAGE_BPS = 300
MIN_NOTIONAL = 1000000               # 1 USDC, in micro-USDC
MAX_WEIGHT_BPS = 5000                # no position over 50% of equity
MICRO = 1000000


class Bot:
    def __init__(self, hello):
        self.symbols = [s["symbol"] for s in hello["symbols"]]
        self.scales = {s["symbol"]: (s["price_scale"], s["qty_scale"]) for s in hello["symbols"]}
        self.cash = int(hello["capital"]["quote_units"])
        self.equity = self.cash
        self.positions = {}
        self.latest_close = {}
        self.warmup_bars = hello.get("warmup_bars", 0)
        self.seq = -1
        self.next_id = 1
        self.active = False
        self.stopped = False
        self.budget = 0
        self.spent = {}
        self.buy_idx = 0
        self.sell_idx = 0
        self.peak = 0

    def hour_of(self, t_ms):
        return (t_ms // 3600000) % 24

    def value_at_close(self, symbol, qty):
        close = self.latest_close.get(symbol)
        if close is None:
            return 0
        price_scale, qty_scale = self.scales[symbol]
        return qty * close * MICRO // (10 ** (qty_scale + price_scale))

    def new_id(self):
        cid = "o%d" % self.next_id
        self.next_id += 1
        return cid

    def buy_order(self, symbol, notional):
        return {
            "side": "buy",
            "client_id": self.new_id(),
            "symbol": symbol,
            "notional_quote_units": str(notional),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    def sell_order(self, symbol, qty):
        return {
            "side": "sell",
            "client_id": self.new_id(),
            "symbol": symbol,
            "qty": str(qty),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    def sell_everything(self):
        orders = []
        for symbol in self.symbols:
            qty = self.positions.get(symbol, 0)
            if qty > 0:
                orders.append(self.sell_order(symbol, qty))
        return orders

    def apply_account(self, account):
        self.cash = int(account["cash_quote_units"])
        self.equity = int(account["equity_quote_units"])
        self.positions = {p["symbol"]: int(p["qty"]) for p in account["positions"]}

    def on_batch(self, batch):
        self.seq = batch["seq"]
        for bar in batch["bars"]:
            self.latest_close[bar["symbol"]] = int(bar["c"])
        self.apply_account(batch["account"])
        for fill in batch["fills"]:
            if fill.get("status") == "filled" and fill.get("side") == "buy":
                self.spent[fill["symbol"]] = self.spent.get(fill["symbol"], 0) + int(fill["notional_quote_units"])
        if self.warmup_bars and self.seq < self.warmup_bars:
            return []
        hour = self.hour_of(batch["t"])
        in_session = SESSION_OPEN <= hour < SESSION_CLOSE
        if not in_session:
            self.stopped = False
            if self.active:
                self.active = False
                return self.sell_everything()
            return []
        if self.stopped:
            return []
        if not self.active:
            self.active = True
            self.budget = self.cash
            self.spent = {s: 0 for s in self.symbols}
            self.buy_idx = 0
            self.sell_idx = 0
            self.peak = self.equity
        if self.equity > self.peak:
            self.peak = self.equity
        if self.equity * 10000 <= self.peak * TRAIL_KEEP:
            self.stopped = True
            self.active = False
            return self.sell_everything()
        orders = []
        cash_left = self.cash
        while self.buy_idx < len(BUY_HOURS) and hour >= BUY_HOURS[self.buy_idx]:
            idx = self.buy_idx
            self.buy_idx += 1
            for symbol in self.symbols:
                if symbol not in SYM_WEIGHT or self.latest_close.get(symbol) is None:
                    continue
                budget_sym = self.budget * SYM_WEIGHT[symbol] // 100
                if idx == len(BUY_HOURS) - 1:
                    notional = budget_sym - self.spent[symbol]
                else:
                    notional = budget_sym * BUY_PCT[idx] // 100
                if notional < MIN_NOTIONAL:
                    continue
                room = self.equity * MAX_WEIGHT_BPS // 10000 - self.value_at_close(symbol, self.positions.get(symbol, 0))
                if room < MIN_NOTIONAL:
                    continue
                if notional > room:
                    notional = room
                if notional > cash_left:
                    notional = cash_left
                if notional < MIN_NOTIONAL:
                    continue
                orders.append(self.buy_order(symbol, notional))
                cash_left -= notional
        while self.sell_idx < len(SELL_HOURS) and hour >= SELL_HOURS[self.sell_idx]:
            num, den = SELL_FRAC[self.sell_idx]
            self.sell_idx += 1
            for symbol in self.symbols:
                qty = self.positions.get(symbol, 0)
                if qty <= 0:
                    continue
                take = qty * num // den
                if take <= 0:
                    continue
                if take < qty and self.value_at_close(symbol, take) < MIN_NOTIONAL:
                    continue
                orders.append(self.sell_order(symbol, take))
        return orders


def main():
    bot = None
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            bot = Bot(msg)
        elif kind == "batch":
            orders = bot.on_batch(msg)
            out.write(json.dumps({"type": "reply", "seq": msg["seq"], "orders": orders}, separators=(",", ":")) + "\n")
            out.flush()
        elif kind == "done":
            return
        else:
            raise ValueError("unknown message type: %r" % (kind,))
    raise ValueError("input ended before done")


if __name__ == "__main__":
    main()
