# PitchAPI live audit (read-only)

- Separate branch: `feature/pitchapi-live-audit`; no merge to `main`.
- Uses repository secret `API_PITCHAPI`, mapped to process env `PITCHAPI_API_KEY`.
- Calls `GET /v1/date/{UTC-date}?status=all` for the active TotoBrief draw date.
- Strictly compares home/away order and requests `GET /v1/matches/{id}/shots` only for sufficiently strong, unambiguous fixture matches.
- Produces `pitchapi-audit.json` as a GitHub Actions artifact. No forecast, strategy, odds, or application data are modified.
- Does not print or persist the API key.
- The API returns shot-level xG; this audit verifies real availability and coverage before any model integration.
