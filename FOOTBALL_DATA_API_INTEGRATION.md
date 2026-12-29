# Stage — API-Football match context integration (read-only pilot)

## Goal
Collect independent, timestamped football context for the active TotoBrief/Fonbet 15-match draw. This stage does **not** change forecast probabilities or the 5+10 generator. Data remains isolated in `football-data.json` until real coverage, data quality, and timestamp behavior have been audited.

## Provider choice
API-Football / API-Sports v3 was selected for the first pilot because its published free plan advertises 100 requests/day and lists fixtures, standings, teams, H2H, lineups, injuries/sidelined, statistics, and pre-match odds endpoints. Free-plan season depth and per-competition coverage still require account-level validation.

Official references:
- Pricing: https://www.api-football.com/pricing
- Documentation: https://www.api-football.com/documentation-v3
- Coverage: https://www.api-football.com/coverage

Sportmonks was not selected for this no-cost pilot: its advanced xG and odds capabilities are paid add-ons; its published xG data begins in 2024 and covers selected competitions.

## Initial data collected
- Upcoming fixtures, league/season and kickoff.
- Last five completed fixtures per team, with scores and dates.
- Up to ten completed head-to-head matches.
- Current league standings.
- Injury/suspension records by fixture where supplied.
- Confirmed lineups are requested only within 45 minutes before kickoff, consistent with the provider's stated 20–40 minute availability window.

Not included in this pilot:
- xG: not guaranteed by this provider/plan and not fetched.
- Predicted lineups: not treated as confirmed lineups.
- API-Football predictions: excluded from model inputs.
- Pinnacle odds: remain separate in TotoBrief/PinnAPI.
- Pool and bookmaker archive quotes: remain descriptive unless pre-kickoff timestamps are proven.

## Safety and data integrity
- API key is read only from GitHub Secret `API_FOOTBALL_KEY`.
- Never expose the key in logs, JSON or client-side code.
- The collector has a hard ceiling of 90 requests per run, below the advertised 100/day free quota.
- It matches both home and away teams, including Cyrillic-to-Latin transliteration and common Russian spellings. Weak and ambiguous matches are marked, never guessed.
- All rows carry a UTC `capturedAt` timestamp.
- Recent form and H2H include completed fixtures only and exclude fixtures after the snapshot time.
- The output is read-only research data; no forecasts are altered.
- No changes are made to `main`.

## Current status
1. Provider selected: complete.
2. Isolated branch and collector: implemented in this branch.
3. Unit tests: implemented; run in CI.
4. Live API coverage: blocked until the repository secret is configured by the owner.
5. Competition-by-competition coverage and team matching: pending live run.
6. Model integration: explicitly deferred until the coverage report and chronological holdout show measurable improvement.

## Owner action required
Create a free API-Football account, copy its API key, then add a repository Actions secret:
- Repository → Settings → Secrets and variables → Actions → New repository secret
- Name: `API_FOOTBALL_KEY`
- Value: paste the API key
Do not put the key into chat, source files, commits, or workflow logs.

After adding the secret, a push to this branch triggers `Sync API-Football match context` automatically. The daily schedule becomes active only after the workflow is merged into the default branch. For this pilot, keep it on this branch and do not merge until the live coverage audit is complete.

## Acceptance criteria before model use
- At least 12/15 matches matched unambiguously on a representative draw, with league coverage reported for every unmatched fixture.
- Recent-form records have correct team IDs, dates, scores, and completed status.
- H2H and standings are correctly associated with both teams and the competition.
- Injury and lineup availability are explicitly marked as available / unavailable / not covered.
- UTC capture times are retained; no post-kickoff information is treated as pre-match.
- The provider data is tested against an untouched chronological holdout and improves Brier score or log loss versus the existing Bookmaker/Pinnacle baseline.
- Only then open a separate PR for UI/model use. Never auto-merge.
