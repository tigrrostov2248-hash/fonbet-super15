# Footy Ferret — free football data coverage pilot

## Why this provider
Footy Ferret publishes a read-only JSON API with no API key. Its documented resources include competitions, team pages (table line, form and results), and team comparisons (up to 10 earlier meetings). The free licence is for personal, non-commercial use; attribution is required. The provider documents limits of 15 requests per 10 seconds and 250 per network per UTC day.

Official documentation:
- https://footyferret.com/developers
- https://footyferret.com/api/v1/openapi.json
- https://footyferret.com/coverage
- https://footyferret.com/data-licence

## Pilot scope
- Reads the active 15-match draw from TotoBrief.
- Fetches the provider competition catalogue once.
- Searches each pair of teams and only accepts a response explicitly classified as `two_teams` with exactly two unambiguous team records.
- Fetches both team pages to inspect current table/standing and recent completed results.
- Keeps only completed results before the scheduled kickoff in the recent-form view.
- Retains earlier completed H2H meetings and checks whether the exact upcoming fixture can be verified.
- Saves a timestamped report as a GitHub Actions artifact.
- No provider data is passed to the forecast model or generator.

## Known limitations to validate
- The provider's published lineup-coverage page is not the same as full fixture/table coverage. A competition may have results and tables but no lineups.
- The provider says it does not supply injuries as a verified absence feed; team-news reads must not be presented as confirmed injury lists.
- The API has no betting odds.
- Some competitions in the current Toto15 may not be covered. In particular, the published lineup-coverage table currently lists Liga Alef South and Isthmian Premier, but does not show the Gambia GFA League or Egyptian Premier League. This is a lineup coverage signal only, not definitive proof that no fixture/results/table data exist.
- H2H is limited to meetings the provider holds (up to 10), not necessarily all-time.

## Data integrity
- All snapshots carry capture time and provider update metadata.
- No post-kickoff match is included in recent form.
- Current standings are identified by their provider season and source timestamp; they are not backfilled as historical pre-match standings.
- The pilot is non-predictive and read-only.
- The provider attribution must be shown wherever its data are used.

## Acceptance criteria
1. At least 12/15 teams matched unambiguously on a representative draw.
2. Exact upcoming fixture identity verified for each matched pair (both teams, competition and kickoff).
3. Table, form and H2H coverage reported separately for each position.
4. Absence and lineup status not overstated.
5. The provider's terms are compatible with the intended personal, non-commercial use.
6. Only after a chronological holdout shows measurable improvement may a separate PR propose model integration.
