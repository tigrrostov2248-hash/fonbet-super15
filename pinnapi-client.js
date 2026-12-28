(function () {
  "use strict";
  const SNAPSHOT_URL = "./pinnapi-data.json";
  const MAX_SNAPSHOT_AGE_MS = 8 * 60 * 60 * 1000;
  const validVector = (value) => Array.isArray(value) && value.length === 3 &&
    value.every((n) => Number.isFinite(Number(n)) && Number(n) >= 0) &&
    value.reduce((sum, n) => sum + Number(n), 0) >= 99.9 &&
    value.reduce((sum, n) => sum + Number(n), 0) <= 100.1;

  function normalizeName(value) {
    return String(value || "")
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/&/g, " and ")
      .replace(/\b(fc|cf|sc|afc|club)\b/g, " ")
      .replace(/[^a-zа-яё0-9]+/gi, " ")
      .trim()
      .replace(/\s+/g, " ");
  }

  function splitTeams(match) {
    const home = String(match.home || "").trim();
    const away = String(match.away || "").trim();
    if (home && away) return [home, away];
    const name = String(match.name || "");
    const separators = [" — ", " – ", " vs. ", " vs ", " - "];
    for (const separator of separators) {
      const index = name.indexOf(separator);
      if (index > 0) {
        return [name.slice(0, index).trim(), name.slice(index + separator.length).trim()];
      }
    }
    return ["", ""];
  }

  function sameKickoff(a, b) {
    const left = Date.parse(a || "");
    const right = Date.parse(b || "");
    return Number.isFinite(left) && Number.isFinite(right) && Math.abs(left - right) <= 2 * 60 * 60 * 1000;
  }

  async function enrich(matches) {
    const result = { ok: false, applied: 0, unmatched: 0, skippedExisting: 0, reason: "" };
    if (!Array.isArray(matches) || matches.length !== 15) {
      result.reason = "Для сопоставления PinnAPI нужны ровно 15 матчей.";
      return result;
    }
    try {
      const response = await fetch(SNAPSHOT_URL + "?ts=" + Date.now(), {
        cache: "no-store",
        headers: { Accept: "application/json" }
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const snapshot = await response.json();
      if (snapshot.source !== "PinnAPI" || !Array.isArray(snapshot.events)) {
        throw new Error("Неверная структура снимка PinnAPI.");
      }
      const captured = Date.parse(snapshot.capturedAt || "");
      if (!Number.isFinite(captured) || Date.now() - captured > MAX_SNAPSHOT_AGE_MS ||
          captured > Date.now() + 60 * 1000 || snapshot.stale) {
        throw new Error("Снимок PinnAPI устарел или помечен как stale.");
      }
      const candidates = snapshot.events.filter((event) =>
        event && event.starts && Date.parse(event.starts) > captured &&
        validVector(event.probabilities) && Array.isArray(event.odds) && event.odds.length === 3
      );
      for (const match of matches) {
        if (validVector(match.p)) {
          result.skippedExisting++;
          continue;
        }
        const [home, away] = splitTeams(match);
        const homeKey = normalizeName(home);
        const awayKey = normalizeName(away);
        if (!homeKey || !awayKey || !match.startAt) {
          result.unmatched++;
          continue;
        }
        const matchesFound = candidates.filter((event) =>
          normalizeName(event.home) === homeKey &&
          normalizeName(event.away) === awayKey &&
          sameKickoff(event.starts, match.startAt)
        );
        if (matchesFound.length !== 1) {
          result.unmatched++;
          continue;
        }
        const event = matchesFound[0];
        match.p = event.probabilities.map(Number);
        match.pinnapiOdds = event.odds.map(Number);
        match.pCapturedAt = snapshot.capturedAt;
        match.pSource = "PinnAPI";
        match.pEventId = event.eventId;
        match.pLeague = event.league || "";
        result.applied++;
      }
      result.ok = true;
      result.reason = "Снимок получен: " + candidates.length + " трёхисходных prematch событий.";
      return result;
    } catch (error) {
      result.reason = "PinnAPI пока недоступен: " + String(error && error.message || error);
      return result;
    }
  }

  window.TotoPinnAPI = { enrich, normalizeName, validVector };
  if (typeof window.refreshPinnAPIForCurrentMatches === "function") {
    window.refreshPinnAPIForCurrentMatches();
  }
})();