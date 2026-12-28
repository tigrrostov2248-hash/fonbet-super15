# FootyStats xG pilot — read-only evaluation

## Status

- Separate branch: \`feature/footystats-xg-pilot\`.
- Draft PR only; no merge to \`main\`.
- No forecast, probability, or generator changes.
- A live test against the Toto 15 competitions requires a paid FootyStats API key in GitHub Actions secret \`FOOTYSTATS_API_KEY\`.
- The public example key is restricted to English Premier League 2018/19; it cannot prove coverage for the user's lower-division fixtures.

## Provider evidence

FootyStats documents a JSON API with:
- match-level xG and pre-match xG fields;
- shots, shots on target, possession, fouls, dangerous attacks, corners and cards;
- H2H, lineups, team form and pre-match potentials;
- match-by-day endpoint and a league/season catalogue.

The API's match response sample includes \`team_a_xg\`, \`team_b_xg\`, \`team_a_xg_prematch\`, \`team_b_xg_prematch\`, shots, possession, dangerous attacks, H2H, lineups and odds comparison. The API does not document an injuries endpoint. The provider states its database is maintained daily to weekly and match statistics usually appear within about 20 minutes after full time.

Official docs:
- https://footystats.org/api
- https://footystats.org/api/documentations
- https://footystats.org/api/documentations/faq
- https://footystats.org/api/tutorials

## Cost and access

The published Hobby plan is £29.99/month and permits selecting up to 50 leagues. This is enough for the seven league groups identified below, but it is a paid subscription. Do not purchase or activate it without the user's explicit approval.

The public \`example\` key only serves the English Premier League 2018/19 sample. It cannot retrieve the user's target competitions. The pilot therefore needs a real subscription key to complete a live coverage audit.

## Preliminary coverage audit for TotoBrief draw 79 (2026-12-28)

The percentages below are FootyStats' published share of completed matches in the 2026/27 season with that data. They are league-level coverage rates, not a guarantee that the exact upcoming fixture already has xG.

| TotoBrief positions | Competition | Current-season xG coverage | Current-season shots coverage | Assessment |
|---|---|---:|---:|---|
| 1 (and possibly 2; see note) | Egypt Premier League | 100% | 100% | Strong league-level coverage |
| 3–4 | England National League | 100% | 100% | Strong league-level coverage |
| 5–8 | England National League North | 95% | 99% | Strong league-level coverage |
| 9–12 | England National League South | 97% | 99% | Strong league-level coverage |
| 13 | England Isthmian Premier Division | 39% | 39% | Weak; many matches may lack xG/shots |
| 14 | Israel Liga Alef South | 96% | 97% | Strong league-level coverage |
| 15 | Gambia GFA League | No 2026/27 season listed; historical 2024/25 data exists | Not verified for 2026/27 | No current-season xG confirmation |

Position 2 needs fixture-level reconciliation: TotoBrief labels it Egypt Premier League, while the public FootyStats team page lists Olympic El Qanah vs Petrojet as an upcoming fixture on 29 December, not the TotoBrief start time on 28 December. Do not join these records without exact team and kickoff validation.

Position 15 is listed in the 2026/27 Gambia GFA League by other fixture sources as Hart Academy vs Dutch Lions. FootyStats' GFA League page currently exposes historical seasons through 2024/25, not the 2026/27 season. Historical GFA League xG must not be presented as current-season form.

## Collection safeguards

- Reads only the active 15-match TotoBrief draw.
- Matches both home and away teams in the correct order and checks kickoff proximity.
- Ambiguous, missing, and time-mismatched fixtures remain unmatched.
- Stores provider capture timestamp and source kickoff interpretation.
- Stores pre-match xG separately from actual post-match xG.
- Pre-match xG is marked usable only when the snapshot was captured before kickoff and both values are present.
- Post-match xG and match stats are stored separately and explicitly excluded from prediction.
- Does not overwrite TotoBrief Pinnacle odds or Bookmaker/Pool values.
- Does not alter \`forecast-15.js\`, strategy code, or generator.
- Injury data is explicitly marked unsupported by this provider.

## Next live-test step

1. User decides whether to activate FootyStats Hobby (£29.99/month) or use another source.
2. If approved, select the relevant leagues in the FootyStats dashboard.
3. Add the API key as GitHub Actions secret \`FOOTYSTATS_API_KEY\`; never paste the key into chat.
4. Trigger the branch workflow and inspect the saved \`footystats-data.json\` for all 15 positions.
5. Keep the provider disabled in forecasting until exact coverage, timestamp integrity, and chronological holdout tests pass.
