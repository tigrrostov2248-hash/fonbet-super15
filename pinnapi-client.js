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

  function nameSimilarity(left, right) {
    const a = normalizeName(left);
    const b = normalizeName(right);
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
    const result = { ok: false, applied: 0, unmatched: 0, skippedExisting: 0, noEvent: 0, incompleteMarket: 0, ambiguous: 0, reason: "" };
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
        event && event.starts && Date.parse(event.starts) > captured
      );
      const usedEvents = new Set();
      for (const match of matches) {
        if (validVector(match.p)) {
          match.pSource = match.pSource || (Array.isArray(match.odds) && match.odds.length === 3 ? "TotoBrief" : "Pinnacle");
          match.pStatus = match.pSource === "PinnAPI" ? "Есть Pinnacle (PinnAPI)" : "Есть Pinnacle (TotoBrief)";
          result.skippedExisting++;
          continue;
        }
        const [home, away] = splitTeams(match);
        if (!normalizeName(home) || !normalizeName(away) || !match.startAt) {
          match.pStatus = "Не хватает данных для сопоставления";
          result.unmatched++;
          continue;
        }
        const matchesFound = candidates
          .filter((event) => !usedEvents.has(String(event.eventId)) && sameKickoff(event.starts, match.startAt))
          .map((event) => {
            const sameGambiaOpponent =
              nameSimilarity(away, "Gambian Dutch Lions") >= 0.9 &&
              nameSimilarity(event.away, "Gambian Dutch Lions") >= 0.9;
            const gambiaHomeAliases = new Set(["harts", "hearts", "hearts gambia", "hart academy", "hart academy fc"]);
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
        if (!matchesFound.length) {
          match.pStatus = "Нет события в PinnAPI";
          result.noEvent++;
          result.unmatched++;
          continue;
        }
        const best = matchesFound[0];
        const runnerUp = matchesFound[1];
        const bestScore = (best.homeScore + best.awayScore) / 2;
        const runnerScore = runnerUp ? (runnerUp.homeScore + runnerUp.awayScore) / 2 : 0;
        if (runnerUp && bestScore - runnerScore < 0.08) {
          match.pStatus = "Неоднозначное совпадение в PinnAPI";
          result.ambiguous++;
          result.unmatched++;
          continue;
        }
        const event = best.event;
        if (!validVector(event.probabilities) || !Array.isArray(event.odds) ||
            event.odds.length !== 3 || event.odds.some(value => !Number.isFinite(Number(value)) || Number(value) <= 1)) {
          match.pStatus = "Нет полной 1X2-котировки PinnAPI";
          result.incompleteMarket++;
          result.unmatched++;
          continue;
        }
        usedEvents.add(String(event.eventId));
        match.p = event.probabilities.map(Number);
        match.pinnapiOdds = event.odds.map(Number);
        match.pCapturedAt = snapshot.capturedAt;
        match.pSource = "PinnAPI";
        match.pStatus = "Есть Pinnacle (PinnAPI)";
        match.pEventId = event.eventId;
        match.pLeague = event.league || "";
        result.applied++;
      }
      result.ok = true;
      result.reason = "Снимок получен: " + candidates.length + " prematch событий. Добавлено: " + result.applied + "; уже было: " + result.skippedExisting + "; нет события: " + result.noEvent + "; неполная 1X2: " + result.incompleteMarket + "; неоднозначно: " + result.ambiguous + ".";
      return result;
    } catch (error) {
      const message = String(error && error.message || error);
      for (const match of matches) {
        if (!validVector(match?.p)) match.pStatus = /устарел|stale/i.test(message) ? "Снимок PinnAPI устарел" : "PinnAPI недоступен";
      }
      result.reason = "PinnAPI пока недоступен: " + message;
      return result;
    }
  }

  window.TotoPinnAPI = { enrich, normalizeName, nameSimilarity, validVector };
  if (typeof window.refreshPinnAPIForCurrentMatches === "function") {
    window.refreshPinnAPIForCurrentMatches();
  }
})();