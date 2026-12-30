(function (root) {
  "use strict";
  const KEY = "totolab_forecast_archive_v1";
  const SIGNS = ["1", "X", "2"];

  function clone(value) {
    return JSON.parse(JSON.stringify(value));
  }
  function read(storage) {
    try {
      const parsed = JSON.parse((storage || root.localStorage).getItem(KEY) || "[]");
      return Array.isArray(parsed) ? parsed : [];
    } catch (_) {
      return [];
    }
  }
  function write(records, storage) {
    (storage || root.localStorage).setItem(KEY, JSON.stringify(records));
  }
  function append(forecast, context, storage) {
    if (!forecast || forecast.ok !== true || !Array.isArray(forecast.entries) || forecast.entries.length !== 15) {
      throw new Error("В архив можно сохранить только полный прогноз на 15 матчей.");
    }
    const records = read(storage);
    const createdAt = forecast.createdAt || new Date().toISOString();
    const drawNumber = String(context && context.drawNumber || forecast.draw || "").trim();
    const record = {
      id: "forecast-" + Date.parse(createdAt) + "-" + (records.length + 1),
      drawNumber: drawNumber || null,
      createdAt,
      method: forecast.method || "",
      warning: forecast.warning || null,
      backtestEligible: forecast.backtestEligible === true,
      verifiedPreMatchCount: Number(forecast.verifiedPreMatchCount) || 0,
      entries: clone(forecast.entries),
      matchSnapshot: clone((context && context.matches) || [])
    };
    records.push(record);
    // Keep a generous browser-side archive without allowing unbounded growth.
    write(records.slice(-1000), storage);
    return record;
  }
  function migrateLegacy(storage) {
    const target = storage || root.localStorage;
    let legacy;
    try {
      legacy = JSON.parse(target.getItem("totolab_forecast15") || "null");
    } catch (_) {
      return null;
    }
    if (!legacy || !Array.isArray(legacy.entries) || legacy.entries.length !== 15) return null;
    const records = read(target);
    const createdAt = legacy.createdAt || null;
    const drawNumber = String(legacy.draw || legacy.drawNumber || "").trim() || null;
    const id = "legacy-" + (createdAt || "undated") + "-" + (drawNumber || "unknown");
    if (records.some(record => record.id === id)) return null;
    const record = {
      id,
      drawNumber,
      createdAt,
      method: legacy.method || "",
      warning: legacy.warning || null,
      backtestEligible: legacy.backtestEligible === true,
      verifiedPreMatchCount: Number(legacy.verifiedPreMatchCount) || 0,
      entries: clone(legacy.entries),
      matchSnapshot: [],
      legacy: true
    };
    records.push(record);
    write(records.slice(-1000), target);
    return record;
  }
  function normalizeName(value) {
    return String(value || "").toLowerCase().normalize("NFKC")
      .replace(/[–—-]/g, " ").replace(/[^\p{L}\p{N}]+/gu, " ")
      .trim().replace(/\s+/g, " ");
  }
  function normalizeResult(value) {
    const result = String(value == null ? "" : value).trim().toUpperCase();
    return SIGNS.includes(result) ? result : null;
  }
  function evaluate(record, draw) {
    const source = Array.isArray(draw && draw.matches) ? draw.matches : [];
    const entries = Array.isArray(record && record.entries) ? record.entries : [];
    const items = entries.map((entry, index) => {
      const actualMatch = source[index];
      const sameName = actualMatch && normalizeName(entry.name) &&
        normalizeName(entry.name) === normalizeName(actualMatch.name);
      const actual = sameName ? normalizeResult(actualMatch.result) : null;
      const prediction = normalizeResult(entry.sign);
      return {
        index: index + 1,
        name: String(entry.name || ""),
        prediction,
        actual,
        hit: actual && prediction ? actual === prediction : null,
        resultAvailable: !!actual,
        nameMatched: !!sameName
      };
    });
    const checked = items.filter(item => item.resultAvailable && item.nameMatched);
    const hits = checked.filter(item => item.hit).length;
    return {
      items,
      checked: checked.length,
      hits,
      accuracy: checked.length ? hits / checked.length : null,
      complete: checked.length === 15
    };
  }
  function forDraw(records, draw) {
    const number = String(draw && draw.number || "").trim();
    const year = draw && Date.parse(draw.date || "");
    return (Array.isArray(records) ? records : []).filter(record => {
      if (!number || String(record.drawNumber || "").trim() !== number) return false;
      const created = Date.parse(record.createdAt || "");
      return !Number.isFinite(year) || !Number.isFinite(created) ||
        new Date(year).getFullYear() === new Date(created).getFullYear();
    });
  }

  const api = { KEY, read, append, migrateLegacy, evaluate, forDraw, normalizeName, normalizeResult };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.TotoForecastArchive = api;
})(typeof window !== "undefined" ? window : globalThis);
