# Tickflare's rules, written down before testing

Every rule below was fixed and committed **before** its first test run (6 Dec 2026). Change one
only by adding a new rule with a new name and a new date. Never edit a rule after seeing its results.

## What all rules share

- The 15-minute opening range is the high and low of the first three 5-minute bars.
- The entry is the first 5-minute close above the range high (long only).
- Each rule is tested in **60 versions**:
  - 2 stops: the range middle or the range low;
  - 5 targets: 1R, 1.5R, 2R, 3R or hold to the close;
  - 3 entry deadlines: 1 hour after the open, 2 hours after, or 30 minutes before the close;
  - 2 stock lists: every stock, or only stocks that made money on the older sessions.
- A bar that touches both the stop and the target counts as the stop. Anything still open exits at the last bar's close.
- Costs per round trip: US 0.05%; ASX, NSE and EU 0.1%; UK 0.6%, which includes the 0.5% stamp duty.
- Each version is judged on the older sessions, then on the **newest 20 sessions it never saw**.
- A rule "holds up" in a market only if all three are true:
  - at least 10 of its 60 versions made money in both periods;
  - the version that did best on the older sessions (trading every stock) also made money on the newest 20;
  - this was measured after costs.
- Every filter uses only information available at the moment of the trade. Nothing from later in the day or later days.

## The rules

| key | name | extra condition on top of the breakout |
| --- | --- | --- |
| `orb` | Breakout | none (the original rule) |
| `market` | Breakout + market up | the market's first 15 minutes were up: the average of every tested stock's return from the first bar's open to the third bar's close is above 0 |
| `volume` | Breakout + volume | the breakout bar's volume is at least 2x that stock's average volume in the same 5-minute slot over its previous sessions (needs 5 or more of them) |
| `gap` | Gap and go | the session opened at least 1% above the stock's previous session close |
| `combo` | Market up + volume | both the `market` and the `volume` conditions |

## Why these

Most failed breakouts in the original rule came on down days, on thin volume, or in stocks with no
reason to move. Each filter tests one of those explanations. If none holds up, the dashboard says
so: a filter that fails is a result, not something to tweak until it passes.
