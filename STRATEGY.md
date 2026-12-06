# BTC Ledger v5 — "Dip Rider + Confirmed Breakout" (causal dip-buying, confirmed breakout)

Entry for [BTC Ledger: Trade 3 Assets, Keep the Most BTC](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
(make.fun, $50, top 3 paid). Practice-window result, local backtest:
**score 1.2081 BTC, final 1.2284 BTC, drawdown 1.65%, 7 round trips**
(RAY ×6, SOL ×1, ETH 0). Deterministic: 0 decision divergences over 864
lines when re-run as a subprocess. Built on the v4 "Dip Rider + Breakout"
base (score 1.2081) with one change: a breakout now has to *confirm* —
its close must break the highest close of the previous 4 steps.

## The game

Start with 1 BTC. Each 15-minute step the harness sends one candle per
asset (ETH, SOL, RAY, quoted in pBTC) and the bot answers exactly one
decision per line: hold, buy pct% or sell pct% (pct 20–100 of total
holdings). Fills execute at the next candle's open with a 0.3% fee; any
position left at the end is force-sold with the same fee. Score is
`final BTC × (1 − worst drawdown)`. The final window (11–14 Dec) replays
on data recorded after entries close, so nothing here is fitted to the
final window — it cannot be.

## Strategy

Causal, one position at a time, all-in:

- **Dip entry.** Buy the asset that prints a *fresh* 4-step dip below
  −1.2% or a fresh 1-step drop below −1.0%, provided its 24-step trend
  is not down more than −1%. "Fresh" means the condition newly holds
  this step; a dip that is already old does not re-trigger. The first
  asset in line order with a fresh dip wins.
- **Breakout entry (confirmed, new in v5).** Buy on a *fresh* 4-step
  rise above +1.7% or a fresh 1-step jump above +1.1%, only while the
  24-step trend is positive AND the close breaks the highest close of
  the previous 4 steps. A jump that does not even exceed the recent
  high is noise, not a breakout — the unconfirmed jumps tested here
  lose money in sub-window validation.
- **Exit.** Sell everything on a +6% take-profit (from the fill open),
  after 16 steps held for a dip entry (12 for a breakout entry), or at
  step 268 (forced flat before the choppy end zone; nothing is held or
  entered into the final steps, where a gap could not be recovered
  from). No trade is taken on the last step.
- **Ledger mirror.** Fills land at the next candle's open, so the bot
  keeps an exact integer mirror of its own ledger (cash in pBTC,
  quantities in 10^-12 units, pending fills), using the same integer
  flooring as the harness. A buy is only sized when every fill is
  settled in the mirror, so the harness never rejects it. A sell can
  leave a few 10^-12 units behind (the sell amount floors below the
  position); the bot re-sells on the asset's next line.

## Why this shape

- 15-minute returns on the practice window are **mean-reverting**
  (lag-1 autocorrelation ≈ −0.13…−0.16). Dip-buying wins — dips recover
  ≈ +2% on average over the next 16 steps — while cross-sectional
  momentum loses. The breakout entry is the exception that proves the
  rule: it is only taken on a large, fresh, trend-confirmed jump, and
  it added one round trip on the practice window (step 114) worth
  +0.025 BTC over v3.
- The v3 drawdown (2.22%) came from **one 15-minute gap candle**. A
  stop-loss cannot prevent a gap, so the defence is structural: one
  position at a time, entry only on a fresh signal, a hard
  take-profit, a fixed maximum hold, and a forced flat at step 268.
  v4's drawdown fell to 1.65% because the shorter hold and the
  breakout's earlier exit spend less time exposed.
- **The practice leaderboard top is not the target.** Ranks 1–5 share
  byte-identical score/final/drawdown (1.4295 BTC) — one
  perfect-foresight schedule replayed (offline DP / beam search over
  the whole window). 1.4295 BTC is the offline optimum, not something
  a causal strategy can reach, and a fixed replayed schedule cannot
  generalise to the final window's unseen data. This bot is built for
  that final window instead: it only ever uses candles already seen,
  its worst 96-step fresh-start sub-window still scores ≈ 0.99, and
  both halves of the practice window score above 1.00.

## What was tested and rejected

Fresh-start 96-step windows (193 of them) plus split-half validation,
not just the full-window score. The v4 base was already at the optimum
of this family on the practice window — every change below made the
full-window score worse, and the confirmation rule is the only one
that kept the full score while improving the sub-windows:

- Trailing stops (0.8–2.0%, armed or not): far worse (1.03–1.12) —
  they exit winners early and churn re-entries.
- Stricter dip trend filters (dip1-only entries needing a non-negative
  24-step trend; trend floor −0.5% / 0%): worse (1.15–1.17) — removing
  the one flat trade frees the bot to take a worse dip next.
- Dynamic hold extension while in profit and trending up: worse
  (1.14–1.17) — the extra hold rides reversals.
- Higher take-profit (+7% / +8%, per-asset or global): worse (1.13) —
  the +6% winners give their gains back; lower (+5%): worse (1.17).
- Volatility-adaptive thresholds: far worse (0.97).
- Dip confirmation (close undercutting the recent low): far worse
  (1.07) — the dip edge is in the bounce, not in making new lows.
- Two positions / split capital, volatility-regime sizing, partial
  take-profit, ETH-specific thresholds, flat step 260/276, hold
  12/20/24, looser/tighter dip and breakout thresholds: all tested in
  v3/v4 or here, none improves on the base.
- DP schedule / beam search / fixed schedules: need future data,
  cannot generalise. Not attempted.

## What v5 changes vs v4

One rule only: breakout entries must confirm by closing above the
highest close of the previous 4 steps. On the practice window the
full-window result is unchanged (score 1.2081, final 1.2284,
drawdown 1.6468%, 21 fills, same 7 trades — the genuine step-114
breakout still passes confirmation), while the sub-window robustness
improves: second-half split 1.1370 → 1.1598 and fresh-start mean
1.0393 → 1.0397 (p10 1.0002, min 0.9858 unchanged). The rule blocks
weak, unconfirmed breakouts — e.g. the step-146 jump, which loses
money whenever the bot is flat to take it.

## Files

- `main.py` — the entry. Stdlib only, no network, no files, no clock.
  Reads JSON candle lines on stdin, writes one JSON decision per line.
- `STRATEGY.md` — this file.
- `LICENSE` — MIT.

## Run locally

```sh
python3 main.py < candles.jsonl
```

Each input line is one candle:
`{"asset":"ETH","t":<close ms>,"open":"…","high":"…","low":"…","close":"…","volume":"0"}`
with prices as decimal integer strings in pBTC. The bot answers one
line per input line: `{"action":"hold"}` or
`{"action":"buy","pct":100}` / `{"action":"sell","pct":100}`.

## Local verification

- Research backtest (exact engine mirror of the kit harness):
  score 1.2081, final 1.2284, drawdown 1.6468%, 21 fills.
- Subprocess test (`main.py` as a child process over the same 864
  lines): identical decisions, **0 divergences**.
- Split-half: first half (chop) 1.0094, second half (rally) 1.1598.
  Worst 96-step fresh-start sub-window 0.9858; mean over all 193
  windows 1.0397 (v4: 1.0393).
