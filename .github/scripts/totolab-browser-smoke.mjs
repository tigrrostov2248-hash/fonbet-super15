import { chromium } from "playwright";

const errors = [];
const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage();
  page.on("pageerror", error => errors.push(error.message));
  page.on("requestfailed", request => {
    if (new URL(request.url()).hostname === "127.0.0.1") {
      errors.push("Local asset request failed: " + request.url() + " (" + request.failure()?.errorText + ")");
    }
  });

  // External feeds are intentionally isolated: this test checks the app itself,
  // not the availability or CORS policy of third-party data providers.
  await page.route("https://**", route => route.abort());
  await page.route("http://super15.ru/**", route => route.abort());

  const response = await page.goto("http://127.0.0.1:4173/", {
    waitUntil: "domcontentloaded",
    timeout: 30000
  });
  if (!response || !response.ok()) {
    throw new Error("Local app did not return a successful HTTP response.");
  }

  const navigation = [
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
    if (await button.count() !== 1) {
      throw new Error("Navigation button not found or duplicated: " + label);
    }
    await button.click();
    if (!(await page.locator(selector).isVisible())) {
      throw new Error("Navigation did not open section " + selector + " (" + label + ").");
    }
  }

  await page.waitForTimeout(500);
  if (errors.length) {
    throw new Error("Uncaught browser errors:\n" + errors.join("\n"));
  }
  console.log("OK: app loaded; all 8 main sections opened; no uncaught browser errors or failed local assets.");
} finally {
  await browser.close();
}
