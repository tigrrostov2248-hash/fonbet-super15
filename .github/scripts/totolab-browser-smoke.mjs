import { chromium } from "playwright";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";

const errors = [];
const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage({ acceptDownloads: true });
  page.on("pageerror", error => errors.push("pageerror: " + error.message));
  page.on("console", message => {
    if (message.type() === "error") errors.push("console: " + message.text());
  });
  page.on("requestfailed", request => {
    if (new URL(request.url()).hostname === "127.0.0.1") {
      errors.push("Local asset request failed: " + request.url() + " (" + request.failure()?.errorText + ")");
    }
  });

  // Isolate third-party feeds: the test verifies app logic and local assets.
  await page.route("https://**", route => route.abort());
  await page.route("http://super15.ru/**", route => route.abort());

  const response = await page.goto("http://127.0.0.1:4173/", {
    waitUntil: "domcontentloaded",
    timeout: 30000
  });
  if (!response || !response.ok()) throw new Error("Local app did not return a successful HTTP response.");

  const navigation = [
    ["Тираж", "#draw"],
    ["Купон", "#coupon"],
    ["Аналитика", "#analysis"],
    ["История", "#history"],
    ["Анализ истории", "#history-analysis"],
    ["Историческое тестирование", "#stage7-backtest"],
    ["Настройки", "#settings"],
    ["Диагностика Super15", "#super15-diagnostics"],
    ["Стратегия 5+10", "#strategy-510"]
  ];
  for (const [label, selector] of navigation) {
    const button = page.locator('nav[aria-label="Основная навигация ТотоЛаб"] button')
      .filter({ hasText: label }).first();
    if (await button.count() !== 1) throw new Error("Navigation button not found: " + label);
    await button.click();
    if (!(await page.locator(selector).isVisible())) throw new Error("Navigation did not open " + selector);
  }

  // Exercise the four History sub-tabs.
  await page.locator('nav[aria-label="Основная навигация ТотоЛаб"] button')
    .filter({ hasText: "История" }).click();
  const historyTabs = page.locator("#history .history-tabs button");
  if (await historyTabs.count() !== 4) throw new Error("Expected four History sub-tabs.");
  for (let i = 0; i < 4; i++) {
    const button = historyTabs.nth(i);
    const target = await button.getAttribute("aria-controls");
    await button.click();
    if (!target || !(await page.locator("#" + target).isVisible())) {
      throw new Error("History sub-tab did not open: " + target);
    }
  }

  // Import 15 deterministic rows and verify probability calculations.
  await page.locator('nav[aria-label="Основная навигация ТотоЛаб"] button')
    .filter({ hasText: "Тираж" }).click();
  const rows = Array.from({ length: 15 }, (_, i) =>
    (i + 1) + ";Команда " + (i + 1) + "A;Команда " + (i + 1) + "B;45;30;25;40;30;30"
  );
  await page.locator("#bulkInput").fill(rows.join("\n"));
  await page.getByRole("button", { name: "Проверить и заполнить 15 матчей" }).click();
  if (!(await page.locator("#bulkStatus").innerText()).includes("Готово!")) {
    throw new Error("Bulk import of 15 matches failed: " + await page.locator("#bulkStatus").innerText());
  }

  await page.locator("#drawNo").fill("stage9-smoke-777");
  await page.locator('nav[aria-label="Основная навигация ТотоЛаб"] button')
    .filter({ hasText: "Аналитика" }).click();
  await page.getByRole("button", { name: "Проверить один матч" }).click();
  if (!(await page.locator("#testResult").innerText()).includes("Проверка: пройдена")) {
    throw new Error("Single-match probability calculation did not pass.");
  }
  await page.getByRole("button", { name: "Рассчитать заполненные матчи" }).click();
  if (!(await page.locator("#analysisView").innerText()).includes("15. Команда 15A")) {
    throw new Error("Full-draw analysis did not render the 15th match.");
  }

  await page.locator('nav[aria-label="Основная навигация ТотоЛаб"] button')
    .filter({ hasText: "Тираж" }).click();
  await page.getByRole("button", { name: "Сформировать прогноз на 15 матчей" }).click();
  if (!(await page.locator("#forecast15Status").innerText()).includes("15/15")) {
    throw new Error("Forecast builder did not produce 15 picks.");
  }
  const forecastCheck = await page.evaluate(() => {
    const value = JSON.parse(localStorage.getItem("totolab_forecast15") || "null");
    return value?.entries?.length === 15 &&
      value.entries.every(x => Math.abs(x.probs.reduce((a, b) => a + b, 0) - 1) < 1e-9);
  });
  if (!forecastCheck) throw new Error("Forecast probabilities do not normalize to 100%.");

  await page.getByRole("button", { name: "Передать прогноз в Стратегию 5+10" }).click();
  await page.locator('nav[aria-label="Основная навигация ТотоЛаб"] button').filter({ hasText: "Стратегия 5+10" }).click();
  if (!(await page.locator("#strategy-510").isVisible())) throw new Error("Strategy 5+10 section did not open.");
  const strategyCounts = await page.evaluate(() => {
    const forecast = JSON.parse(localStorage.getItem("totolab_forecast15") || "null");
    const result = window.TotoStrategy510?.buildStrategyFromForecast(forecast);
    return result?.ok ? { singles: result.singles.length, doubles: result.doubles.length } : null;
  });
  if (strategyCounts?.singles !== 5 || strategyCounts?.doubles !== 10) {
    throw new Error("Strategy 5+10 did not create exactly 5 singles and 10 doubles.");
  }

  // Verify parser and exact one-match pair compression.
  const strategyMath = await page.evaluate(() => {
    const api = window.TotoStrategy510;
    const parsed = api.parseColumn("Х 1 1 1 1 1 1 1 1 1 1 1 1 1 1");
    const compressed = api.pairCompress([
      [..."111111111111111"],
      [..."211111111111111"]
    ]);
    return { parsed: parsed?.length, groups: compressed.groups.length, covered: compressed.covered };
  });
  if (strategyMath.parsed !== 15 || strategyMath.groups !== 1 || strategyMath.covered !== 2) {
    throw new Error("Strategy parser or pair-compression calculation failed.");
  }

  // Save and check two strategy columns, then retain them in its separate store.
  const strategyVisibility = await page.locator("#s510-columns").evaluate(el => {
    const chain = [];
    for (let node = el; node && node.nodeType === 1; node = node.parentElement) {
      const style = getComputedStyle(node);
      chain.push({ tag: node.tagName, id: node.id, className: node.className,
        display: style.display, visibility: style.visibility, opacity: style.opacity });
    }
    return chain;
  });
  if (!(await page.locator("#s510-columns").isVisible())) {
    throw new Error("Strategy input is hidden: " + JSON.stringify(strategyVisibility));
  }
  await page.locator("#s510-columns").fill("111111111111111\n211111111111111");
  await page.locator('#strategy-510-root button[data-action="save-columns"]').click();
  if (!(await page.locator("#s510-columns-status").innerText()).includes("Сохранено вариантов: 2")) {
    throw new Error("Strategy columns were not saved.");
  }
  await page.locator('#strategy-510-root button[data-action="optimize"]').click();
  await page.locator("#s510-results").fill("2 1 1 1 1 1 1 1 1 1 1 1 1 1 1");
  await page.locator('#strategy-510-root button[data-action="check-results"]').click();
  if (!(await page.locator("#s510-results-view").innerText()).includes("Проверено колонок: 2")) {
    throw new Error("Strategy result calculation failed.");
  }

  // Generate a 20-column, 1,000-ruble coupon and verify uniqueness and price.
  await page.locator('nav[aria-label="Основная навигация ТотоЛаб"] button')
    .filter({ hasText: "Купон" }).click();
  await page.getByRole("button", { name: "Сгенерировать колонки" }).click();
  const couponText = await page.locator("#coupons").innerText();
  if (!couponText.includes("Уникальных колонок: 20 из 20") ||
      !couponText.includes("Стоимость: 1000 ₽") ||
      !couponText.includes("Дубликатов: 0")) {
    throw new Error("Coupon generator failed its 20 × 50 ₽ uniqueness/budget check: " + couponText.slice(0, 500));
  }

  // Save a complete draw and verify it survives a page reload.
  await page.locator('nav[aria-label="Основная навигация ТотоЛаб"] button')
    .filter({ hasText: "Тираж" }).click();
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("button", { name: "Сохранить тираж" }).click();
  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem("totolab") || "{}").draws || []);
  if (!saved.some(d => d.number === "stage9-smoke-777")) throw new Error("Saved draw was not written to localStorage.");
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.locator('nav[aria-label="Основная навигация ТотоЛаб"] button')
    .filter({ hasText: "История" }).click();
  if (!(await page.locator("#historyView").innerText()).includes("stage9-smoke-777")) {
    throw new Error("Saved draw did not survive reload.");
  }

  // Export and restore the complete backup, including the separate 5+10 store.
  await page.locator("#history .history-tabs button").filter({ hasText: "Резервные копии" }).click();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Экспорт JSON" }).click();
  const download = await downloadPromise;
  const backupPath = path.join(os.tmpdir(), "totolab-stage9-backup.json");
  await download.saveAs(backupPath);
  const backup = JSON.parse(await fs.readFile(backupPath, "utf8"));
  if (!backup.strategy510 || !Array.isArray(backup.strategy510.columns) ||
      backup.strategy510.columns.length !== 2 || backup.version !== 3) {
    throw new Error("Export backup does not contain Strategy 5+10 state.");
  }

  await page.evaluate(() => localStorage.clear());
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.locator('nav[aria-label="Основная навигация ТотоЛаб"] button')
    .filter({ hasText: "История" }).click();
  await page.locator("#history .history-tabs button").filter({ hasText: "Резервные копии" }).click();
  await page.locator("#importFile").setInputFiles(backupPath);
  const importDialogs = [];
  page.on("dialog", dialog => { importDialogs.push(dialog.message()); dialog.accept(); });
  await page.getByRole("button", { name: "Загрузить данные" }).click();
  await page.waitForFunction(() => localStorage.getItem("totolab_strategy510_v1") !== null, { timeout: 10000 }).catch(() => {});
  const restored = await page.evaluate(() => JSON.parse(localStorage.getItem("totolab_strategy510_v1") || "null"));
  if (!restored || restored.columns?.length !== 2 || !restored.result?.length) {
    throw new Error("Import did not restore Strategy 5+10 state. Stored=" + JSON.stringify(restored) + "; dialogs=" + JSON.stringify(importDialogs));
  }
  const restoredDraws = await page.evaluate(() => JSON.parse(localStorage.getItem("totolab") || "{}").draws || []);
  if (!restoredDraws.some(d => d.number === "stage9-smoke-777")) {
    throw new Error("Import did not restore saved draw history.");
  }

  // Responsive mobile browser emulation (Android-sized viewport and touch input).
  const mobile = await browser.newPage({
    viewport: { width: 393, height: 852 },
    deviceScaleFactor: 2,
    isMobile: true,
    hasTouch: true
  });
  mobile.on("pageerror", error => errors.push("mobile pageerror: " + error.message));
  mobile.on("console", message => {
    if (message.type() === "error") errors.push("mobile console: " + message.text());
  });
  mobile.on("requestfailed", request => {
    if (new URL(request.url()).hostname === "127.0.0.1") {
      errors.push("Mobile local asset request failed: " + request.url());
    }
  });
  await mobile.route("https://**", route => route.abort());
  await mobile.route("http://super15.ru/**", route => route.abort());
  const mobileResponse = await mobile.goto("http://127.0.0.1:4173/", { waitUntil: "domcontentloaded" });
  if (!mobileResponse?.ok()) throw new Error("Mobile viewport did not load the app.");
  for (const [label, selector] of navigation) {
    await mobile.locator('nav[aria-label="Основная навигация ТотоЛаб"] button')
      .filter({ hasText: label }).first().click();
    if (!(await mobile.locator(selector).isVisible())) {
      throw new Error("Mobile navigation did not open " + selector);
    }
  }
  await mobile.locator('nav[aria-label="Основная навигация ТотоЛаб"] button')
    .filter({ hasText: "Купон" }).click();
  await mobile.locator('nav[aria-label="Основная навигация ТотоЛаб"] button')
    .filter({ hasText: "Стратегия 5+10" }).click();
  if (!(await mobile.locator("#s510-columns").isVisible())) {
    throw new Error("Strategy 5+10 inner panel is hidden on mobile after navigation.");
  }
  const mobileLayout = await mobile.evaluate(() => ({
    viewport: window.innerWidth,
    document: document.documentElement.scrollWidth
  }));
  if (mobileLayout.document > mobileLayout.viewport) {
    throw new Error("Mobile layout has horizontal page overflow: " + JSON.stringify(mobileLayout));
  }
  await mobile.close();

  await page.waitForTimeout(300);
  if (errors.length) throw new Error("Browser errors:\n" + errors.join("\n"));
  console.log("OK: 9 main sections; 4 History tabs; 15-match import; 1X2 calculations; forecast; 5+10 strategy; unique 20-column/1,000-ruble generator; save/reload; JSON export/import including strategy; Android-sized touch viewport; no browser errors or failed local assets.");
} finally {
  await browser.close();
}
