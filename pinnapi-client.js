(function () {
  "use strict";
  const SNAPSHOT_URL = "./pinnapi-data.json";
  const MAX_SNAPSHOT_AGE_MS = 8 * 60 * 60 * 1000;
  const validVector = (value) => Array.isArray(value) && value.length === 3 &&
    value.every((n) => Number.isFinite(Number(n)) && Number(n) >= 0) &&
    value.reduce((sum, n) => sum + Number(n), 0) >= 99.9 &&
    value.reduce((sum, n) => sum + Number(n), 0) <= 100.1;

  function normalizeName(value) {
    const transliteration = {
      "а":"a","б":"b","в":"v","г":"g","д":"d","е":"e","ё":"e","ж":"zh",
      "з":"z","и":"i","й":"y","к":"k","л":"l","м":"m","н":"n","о":"o",
      "п":"p","р":"r","с":"s","т":"t","у":"u","ф":"f","х":"kh","ц":"ts",
      "ч":"ch","ш":"sh","щ":"shch","ъ":"","ы":"y","ь":"","э":"e","ю":"yu","я":"ya"
    };
    return String(value || "")
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/[а-яё]/g, (char) => transliteration[char] ?? char)
      .replace(/&/g, " and ")
      .replace(/\b(fc|cf|sc|afc|club)\b/g, " ")
      .replace(/[^a-z0-9]+/g, " ")
      .trim()
      .replace(/\s+/g, " ");
  }

  const TEAM_ALIASES = new Map([
    ["karrik reindzhers", "carrick rangers"],
    ["benfika 2", "benfica ii"],
    ["sporting 2 lissabon", "sporting lisbon ii"],
    ["leiriya", "ud leiria"],
    ["vidad kasablanka", "wydad ac"]
  ]);

  function canonicalTeamName(value) {
    const normalized = normalizeName(value);
    return TEAM_ALIASES.get(normalized) || normalized;
  }

  function nameSimilarity(left, right) {
    const a = canonicalTeamName(left);
    const b = canonicalTeamName(right);
    if (!a || !b) return 0;
    if (a === b) return 1;
    const aTokens = a.split(" ");
    const bTokens = b.split(" ");
    const aSet = new Set(aTokens);
    const bSet = new Set(bTokens);
    const shorter = a.length <= b.length ? a : b;
    const subset = ([...aSet].every((token) => bSet.has(token)) ||
      [...bSet].every((token) => aSet.has(token))) && shorter.length >= 8;
    if (subset) return 0.92;
    let previous = Array.from({ length: b.length + 1 }, (_, index) => index);
    for (let i = 1; i <= a.length; i++) {
      const current = [i];
      for (let j = 1; j <= b.length; j++) {
        current[j] = Math.min(
          current[j - 1] + 1,
          previous[j] + 1,
          previous[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)
        );
      }
      previous = current;
    }
    const edit = 1 - previous[b.length] / Math.max(a.length, b.length, 1);
    const intersection = [...aSet].filter((token) => bSet.has(token)).length;
    const jaccard = intersection / new Set([...aTokens, ...bTokens]).size;
    return Math.max(edit, jaccard);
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
    return Number.isFinite(left) && Number.isFinite(right) && Math.abs(left - right) <= 4 * 60 * 60 * 1000;
  }

  async function enrich(matches) {
    const result = { ok: false, applied: 0, unmatched: 0, skippedExisting: 0, statuses: [], reason: "" };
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
      const fixtures = snapshot.events.filter((event) =>
        event && event.starts && Date.parse(event.starts) > captured
      );
      const candidates = fixtures.filter((event) =>
        validVector(event.probabilities) && Array.isArray(event.odds) &&
        event.odds.length === 3 && event.odds.every((odd) => Number.isFinite(Number(odd)) && Number(odd) > 1)
      );
      result.statuses = [];
      const usedEvents = new Set();
      for (let index = 0; index < matches.length; index++) {
        const match = matches[index];
        if (validVector(match.p)) {
          result.skippedExisting++;
          const source = match.pSource === "PinnAPI" ? "Pinnacle (PinnAPI)" :
            (Array.isArray(match.odds) && match.odds.length === 3 ? "Pinnacle (TotoBrief)" : "Pinnacle (сохранённые данные)");
          match.pinnapiStatus = { code: "present", label: "Есть " + source };
          result.statuses.push({ index: index + 1, code: "present", label: match.pinnapiStatus.label });
          continue;
        }
        const [home, away] = splitTeams(match);
        if (!normalizeName(home) || !normalizeName(away) || !match.startAt) {
          match.pinnapiStatus = { code: "insufficient", label: "Не хватает названия матча или времени начала для поиска PinnAPI" };
          result.unmatched++;
          result.statuses.push({ index: index + 1, ...match.pinnapiStatus });
          continue;
        }
        const fixturesFound = fixtures
          .filter((event) => !usedEvents.has(String(event.eventId)) && sameKickoff(event.starts, match.startAt))
          .map((event) => {
            const sameGambiaOpponent =
              nameSimilarity(away, "Gambian Dutch Lions") >= 0.9 &&
              nameSimilarity(event.away, "Gambian Dutch Lions") >= 0.9;
            const gambiaHomeAliases = new Set([
              "harts", "hearts", "hearts gambia", "hart academy", "hart academy fc"
            ]);
            const gambiaAliasMatch = sameGambiaOpponent &&
              gambiaHomeAliases.has(normalizeName(home)) &&
              gambiaHomeAliases.has(normalizeName(event.home));
            return {
              event,
              homeScore: gambiaAliasMatch ? 0.9 : nameSimilarity(home, event.home),
              awayScore: nameSimilarity(away, event.away)
            };
          })
          .filter((item) => item.homeScore >= 0.68 && item.awayScore >= 0.68)
          .sort((a, b) => (b.homeScore + b.awayScore) - (a.homeScore + a.awayScore));
        if (!fixturesFound.length) {
          match.pinnapiStatus = { code: "not-found", label: "Нет события в PinnAPI" };
          result.unmatched++;
          result.statuses.push({ index: index + 1, ...match.pinnapiStatus });
          continue;
        }
        const best = fixturesFound[0];
        const runnerUp = fixturesFound[1];
        const bestScore = (best.homeScore + best.awayScore) / 2;
        const runnerScore = runnerUp ? (runnerUp.homeScore + runnerUp.awayScore) / 2 : 0;
        if (runnerUp && bestScore - runnerScore < 0.08) {
          match.pinnapiStatus = { code: "ambiguous", label: "Неоднозначное совпадение в PinnAPI — котировка не применена" };
          result.unmatched++;
          result.statuses.push({ index: index + 1, ...match.pinnapiStatus });
          continue;
        }
        const event = best.event;
        usedEvents.add(String(event.eventId));
        if (!validVector(event.probabilities) || !Array.isArray(event.odds) ||
            event.odds.length !== 3 || !event.odds.every((odd) => Number.isFinite(Number(odd)) && Number(odd) > 1)) {
          match.pinnapiStatus = { code: "no-market", label: "Событие найдено, но нет полной котировки 1X2 Pinnacle" };
          result.unmatched++;
          result.statuses.push({ index: index + 1, ...match.pinnapiStatus });
          continue;
        }
        match.p = event.probabilities.map(Number);
        match.pinnapiOdds = event.odds.map(Number);
        match.pCapturedAt = snapshot.capturedAt;
        match.pSource = "PinnAPI";
        match.pEventId = event.eventId;
        match.pLeague = event.league || "";
        match.pinnapiStatus = { code: "present", label: "Есть Pinnacle (PinnAPI)" };
        result.applied++;
        result.statuses.push({ index: index + 1, ...match.pinnapiStatus });
      }
      result.ok = true;
      result.reason = "Снимок получен: " + candidates.length + " событий с полной prematch-котировкой 1X2 из " + fixtures.length + " найденных событий.";
      return result;
    } catch (error) {
      const reason = String(error && error.message || error);
      const stale = /устарел|stale/i.test(reason);
      for (let index = 0; index < matches.length; index++) {
        const match = matches[index];
        if (validVector(match.p)) continue;
        match.pinnapiStatus = { code: stale ? "stale" : "unavailable", label: stale ? "Снимок PinnAPI устарел — обновите данные" : "PinnAPI недоступен: " + reason };
        result.statuses.push({ index: index + 1, ...match.pinnapiStatus });
      }
      result.reason = "PinnAPI пока недоступен: " + reason;
      return result;
    }
  }

  window.TotoPinnAPI = { enrich, normalizeName, nameSimilarity, validVector };
  if (typeof window.refreshPinnAPIForCurrentMatches === "function") {
    window.refreshPinnAPIForCurrentMatches();
  }
})();