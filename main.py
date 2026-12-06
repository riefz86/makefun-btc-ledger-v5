#!/usr/bin/env python3
"""BTC Ledger v5 — "Dip Rider + Confirmed Breakout" (make.fun).

Causal, one position at a time, all-in. Starts with 1 BTC; each
15-minute step the harness sends one candle per asset (ETH, SOL, RAY,
quoted in pBTC) and this bot answers exactly one decision per line:
hold, buy pct% or sell pct% of total holdings. Fills execute at the
next candle's open with a 0.3% fee; any position left at the end is
force-sold with the same fee. Score is final BTC x (1 - worst
drawdown). The final window (11-14 Dec) replays on data recorded after
entries close, so nothing here is fitted to it.

Strategy (only past candles are ever used):
- Dip entry: buy the asset that prints a *fresh* 4-step dip below
  -1.2% or a fresh 1-step drop below -1.0%, provided its 24-step trend
  is not down more than -1%. "Fresh" means the condition newly holds
  this step. First asset in line order with a fresh dip wins.
- Breakout entry: buy on a *fresh* 4-step rise above +1.7% or a fresh
  1-step jump above +1.1%, only while the 24-step trend is positive
  AND the close breaks the highest close of the previous 4 steps
  (confirmation: a jump that does not even exceed the recent high is
  noise, not a breakout).
- Exit: sell everything on a +6% take-profit (from the fill open),
  after 16 steps held for a dip entry (12 for a breakout entry), or at
  step 268 (forced flat before the choppy end zone; nothing is held or
  entered into the final steps). No trade is taken on the last step.
- Ledger mirror: fills land at the next candle's open, so the bot
  keeps an exact integer mirror of its own ledger (cash in pBTC,
  quantities in 10^-12 units, pending fills), using the same integer
  flooring as the harness. A buy is only sized when every fill is
  settled in the mirror, so the harness never rejects it. A sell can
  leave a few 10^-12 units behind (the sell amount floors below the
  position); the bot re-sells on the asset's next line.

Stdlib only, no network, no files, no clock. Reads JSON candle lines
on stdin, writes one JSON decision per line.
"""
import sys
import json

ASSETS = ("ETH", "SOL", "RAY")
START = 10**12
FEE_NUM = 9970
FEE_DEN = 10000

# Strategy constants (v5 = v4 + breakout confirmation).
DIP4 = -12000       # ppm: fresh 4-step dip below -1.2%
DIP1 = -10000       # ppm: fresh 1-step drop below -1.0%
TREND_MIN = -10000  # ppm: dip entries need 24-step trend >= -1%
BO4 = 17000         # ppm: fresh 4-step rise above +1.7%
BO1 = 11000         # ppm: fresh 1-step jump above +1.1%
BO_TREND = 0        # ppm: breakouts need a positive 24-step trend
BO_CONFIRM_N = 4    # breakout close must beat the highest close of the
                    # previous 4 steps
TP = 6              # percent take-profit from the fill open
HOLD_DIP = 16       # max steps held after a dip entry
HOLD_BO = 12        # max steps held after a breakout entry
FLAT_STEP = 268     # forced flat from this step on; no new entries
LAST_STEP = 287     # no trade is taken on the last step

# --- ledger state ---
balance = START
pos = {a: 0 for a in ASSETS}
pending = []  # ("buy", asset, spend) / ("sell", asset, qty), in order
closes = {a: [] for a in ASSETS}
prev_cond = {a: {} for a in ASSETS}
dust_flag = {a: False for a in ASSETS}
held = None          # asset currently held (or committed via pending buy)
entry_step = None    # step the entry was decided on
entry_fill_open = None  # open price the entry filled at
entry_kind = None    # "dip" | "bo"
hold_deadline = None
cur_t = None
step = -1


def value(qty, price):
    return qty * price // 10**12


def total_holdings():
    e = balance
    for a in ASSETS:
        if pos[a]:
            e += value(pos[a], closes[a][-1])
    return e


def clear_entry():
    global held, entry_step, entry_fill_open, entry_kind, hold_deadline
    held = None
    entry_step = None
    entry_fill_open = None
    entry_kind = None
    hold_deadline = None


def apply_fills(asset, open_price):
    """Apply this asset's pending fills at this line's open.

    Fills land at the next candle's open; the harness applies them
    before the step's first line, and this bot applies each asset's
    fill when that asset's line arrives (the same open price).
    """
    global balance, pending, held, entry_fill_open
    remaining = []
    for kind, a, x in pending:
        if a != asset:
            remaining.append((kind, a, x))
            continue
        if kind == "buy":
            qty = (x * FEE_NUM // FEE_DEN) * 10**12 // open_price
            if qty == 0:
                if held == asset:
                    clear_entry()
                continue
            balance -= x
            pos[asset] += qty
            held = asset
            entry_fill_open = open_price
        else:  # sell
            if x <= 0 or pos[asset] <= 0:
                continue
            qty = min(x, pos[asset])
            proceeds = value(qty, open_price) * FEE_NUM // FEE_DEN
            balance += proceeds
            pos[asset] -= qty
            if pos[asset] > 0:
                dust_flag[asset] = True
            elif held == asset:
                clear_entry()
    pending = remaining


def ret(asset, n):
    """Return over the last n closes, in ppm (None if not enough history)."""
    h = closes[asset]
    if len(h) <= n:
        return None
    return h[-1] * 10**6 // h[-1 - n] - 10**6


def decide(asset):
    """One decision for this line's asset. Returns (action, pct, why)."""
    global hold_deadline
    close = closes[asset][-1]
    dip4 = ret(asset, 4)
    dip1 = ret(asset, 1)
    ret24 = ret(asset, 24)
    cond = {
        "dip4": dip4 is not None and dip4 < DIP4,
        "dip1": dip1 is not None and dip1 < DIP1,
        "bo4": dip4 is not None and dip4 > BO4,
        "bo1": dip1 is not None and dip1 > BO1,
    }
    prev = prev_cond[asset]
    fresh = {k: cond[k] and not prev.get(k, False) for k in cond}
    prev_cond[asset] = cond
    trend_ok_dip = ret24 is None or ret24 >= TREND_MIN
    trend_ok_bo = ret24 is not None and ret24 > BO_TREND
    h = closes[asset]
    bo_conf_ok = len(h) > BO_CONFIRM_N and close > max(h[-1 - BO_CONFIRM_N:-1])

    # Exits first: if we hold this asset, check TP / hold / flat.
    if held == asset and pos[asset] > 0:
        tp_hit = (
            entry_fill_open is not None
            and close * 100 >= entry_fill_open * (100 + TP)
        )
        if hold_deadline is None:
            hold_deadline = entry_step + (HOLD_DIP if entry_kind == "dip" else HOLD_BO)
        hold_hit = step >= hold_deadline
        if tp_hit or hold_hit or step >= FLAT_STEP:
            if step < LAST_STEP:
                return ("sell", 100, "tp" if tp_hit else ("hold" if hold_hit else "flat"))
        return ("hold", None, None)
    # Dust clearing: a previous sell left a remainder; re-sell it.
    if dust_flag[asset] and pos[asset] > 0:
        if step < LAST_STEP:
            return ("sell", 100, "dust")
        return ("hold", None, None)
    # Entries: only when flat (no position, no pending order), and
    # before the forced-flat step.
    if held is None and not pending:
        if step < LAST_STEP and step < FLAT_STEP:
            if (fresh["dip4"] or fresh["dip1"]) and trend_ok_dip:
                return ("buy", 100, "dip")
            if (fresh["bo4"] or fresh["bo1"]) and trend_ok_bo and bo_conf_ok:
                return ("buy", 100, "bo")
    return ("hold", None, None)


def apply_decision(asset, action, pct, why):
    """Record a decision in the pending queue (fills come later)."""
    global held, entry_step, entry_kind, hold_deadline, pending
    if action == "hold":
        return
    e = total_holdings()
    if action == "buy":
        spend = e * pct // 100
        reserved = sum(x for k, _, x in pending if k == "buy")
        if spend > balance - reserved:
            return
        pending.append(("buy", asset, spend))
        entry_step = step
        entry_kind = why
        held = asset
        hold_deadline = None
    else:  # sell
        if pos[asset] <= 0:
            return
        amt = e * pct // 100
        qty = amt * 10**12 // closes[asset][-1]
        if qty <= 0:
            return
        if qty >= pos[asset]:
            qty = pos[asset]
        pending.append(("sell", asset, qty))
        if why == "dust":
            dust_flag[asset] = False


def main():
    global cur_t, step
    out = sys.stdout
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        c = json.loads(line)
        asset = c["asset"]
        if c["t"] != cur_t:
            step += 1
            cur_t = c["t"]
        open_price = int(c["open"])
        close_price = int(c["close"])
        apply_fills(asset, open_price)
        closes[asset].append(close_price)
        action, pct, _why = decide(asset)
        apply_decision(asset, action, pct, _why)
        if action == "hold":
            out.write('{"action":"hold"}\n')
        else:
            out.write('{"action":"%s","pct":%d}\n' % (action, pct))
        out.flush()


if __name__ == "__main__":
    main()
