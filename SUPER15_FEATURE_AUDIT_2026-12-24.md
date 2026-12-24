# Super15 feature audit — 2026-12-24

## Scope and data quality

- Source: `super15-data.json` and generated `super15-analytics.json`.
- Archive: 76 draws, 1,140 match rows; 1,109 rows have a valid result and bookmaker probability triplet.
- Status distribution: 62 completed, 13 partial, 1 upcoming.
- The 31 rows without a valid final result are excluded from scoring.
- The analytics generator calculates each draw's historical features before adding that draw's results to history. The archived Pool values are excluded from predictive backtests because their capture timestamps are not verified.
- No generator or production prediction logic was changed in this audit.

## Existing full-archive comparison

Metrics from the generated analytics file (1,109 matches):

| Candidate | Brier (lower better) | LogLoss (lower better) | Top-1 |
|---|---:|---:|---:|
| Bookmaker baseline | 0.661643 | 1.091107 | 37.511% |
| + position prior, 10% | 0.661266 | 1.090584 | 37.241% |
| + league prior, 10% | 0.661800 | 1.091514 | 37.421% |
| + team prior, 10% | 0.661781 | 1.091402 | 37.511% |
| Temperature walk-forward | 0.661720 | 1.091242 | 37.511% |

The position blend slightly reduces Brier and LogLoss but reduces Top-1. League, team and temperature candidates do not improve the overall score.

## Chronological holdout experiment

To avoid selecting weights on the test period:
- Sort valid match dates chronologically.
- Use the first two-thirds of dates for weight selection (739 matches).
- Keep the final third untouched for evaluation (370 matches; starts 2026-11-29).
- Select each feature's blend weight on training data only by minimizing Brier, then apply it unchanged to the final third.
- This is a single holdout experiment, not proof of stable predictive edge. Confidence intervals below are approximate draw-cluster intervals; only 25 draw clusters are available in the main holdout.

Baseline on the final third:

- Brier: 0.668416
- LogLoss: 1.101524
- Top-1: 34.865%

| Feature candidate | Training-selected weight | Test Brier | Test LogLoss | Test Top-1 | Test coverage |
|---|---:|---:|---:|---:|---:|
| Position prior | 3% | 0.667987 | 1.100861 | 35.405% | 370/370 |
| League prior (minimum 5 prior league matches) | 0% | 0.668416 | 1.101524 | 34.865% | 370/370 |
| Team prior (minimum 5 prior team matches) | 26% | 0.668074 | 1.101045 | 35.676% | 370/370 |
| Previous-position transition (minimum 1 prior transition) | 0% | 0.668416 | 1.101524 | 34.865% | 370/370 |
| Recent-five team form (at least 6 combined prior team results) | 29% | 0.666776 | 1.099345 | 35.676% | 31/370 |

The recent-form row uses a sparse subset: only 31 test matches qualify. On those same 31 matches, baseline Brier is 0.654432 and adjusted Brier is 0.634852. The sample is too small to promote this rule.

Approximate draw-cluster 95% intervals for mean Brier improvement (baseline minus candidate):
- Position prior: -0.00009 to +0.00097.
- Team prior: -0.00147 to +0.00208.
- Recent-five form on its 31 eligible matches: -0.04008 to +0.07469.

All intervals include zero. The apparent gains are not established.

## Diagnostics and implementation gaps

1. Position history is the only broadly available historical feature with a small, repeatable-looking directional improvement in this one holdout. The uncertainty remains too large for production use.
2. League history is sparse: only 394 evaluated rows have at least five prior matches for the same league in the feature table. Training selected zero weight.
3. Team history is also sparse at useful thresholds. Training selected a nonzero weight, but the test gain is tiny and uncertain.
4. Position-transition history is available in the feature rows, but the training period selected zero weight even with a minimum of one previous transition.
5. Recent-five results are stored in the feature rows but are not part of the official backtest comparison. A preliminary candidate showed a better score on only 31 eligible holdout matches; this is exploratory only.
6. The script maintains separate home/away team counters, but the current exported team prior uses the combined team history. A future experiment can test home-only and away-only histories separately, provided it uses only matches available before the target draw.
7. Pool-versus-bookmaker differences remain descriptive only. They must not enter predictive tests until timestamped pre-match snapshots are available.

## Decision

- Do not change the production generator.
- Do not promote position, league, team, transition, recent-form or Pool-gap adjustments based on this archive alone.
- Keep bookmaker probabilities as the baseline.
- Continue collecting more completed draws, then repeat the same pre-registered chronological evaluation across multiple rolling cutoffs.
- Next research task: implement and test separate home/away team history and recent-form candidates in an isolated research branch, with minimum sample thresholds and draw-level holdouts. Only retain a feature if it improves Brier and LogLoss consistently without materially degrading Top-1 or calibration.
