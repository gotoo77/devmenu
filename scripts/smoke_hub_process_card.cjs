"use strict";
const assert = require("node:assert/strict");
const path = require("node:path");
const [origin, modulePath, browserPath, screenshots] = process.argv.slice(2);
const {chromium} = require(modulePath);

function luminance([r, g, b]) {
  const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}
const rgb = (css) => css.match(/\d+(\.\d+)?/g).slice(0, 3).map(Number);

(async () => {
  const browser = await chromium.launch({executablePath: browserPath, headless: true, args: ["--no-sandbox"]});
  const page = await browser.newPage({viewport: {width: 1280, height: 900}});
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.route("**/*", (route) => route.request().url().startsWith(origin + "/") ? route.continue() : route.abort());
  try {
    await page.goto(origin);
    await page.locator(".card").nth(2).locator(".badge").first().waitFor();
    assert.equal(await page.locator(".card").count(), 3);
    const web = page.locator('.card[data-id="web"]');
    const withUrl = page.locator('.card[data-id="proc-url"]');
    const bare = page.locator('.card[data-id="proc-bare"]');

    // Family is exposed as an attribute and as visible text, never by color alone.
    assert.equal(await web.getAttribute("data-family"), "web");
    for (const card of [withUrl, bare]) {
      assert.equal(await card.getAttribute("data-family"), "process");
      assert.match(await card.locator(".process-badge").textContent(), /Processus/);
      assert.match(await card.getAttribute("aria-label"), /processus géré/);
    }
    assert.equal(await web.locator(".process-badge").count(), 0);
    assert.equal(await web.getAttribute("aria-label"), "Web factice");

    // Without URL: no HTTP evidence row and no Open button; with URL: both present.
    assert.equal(await bare.locator(".evidence p").count(), 2);
    assert.equal(await withUrl.locator(".evidence p").count(), 3);
    assert.equal(await bare.getByText("Disponibilité HTTP").count(), 0);
    assert.equal(await bare.locator("a.url").count(), 0);
    assert.equal(await withUrl.locator("a.url").count(), 1);

    // Badge text keeps readable contrast on the card background (WCAG AA, 4.5).
    const colors = await withUrl.locator(".process-badge").evaluate((el) => {
      const own = getComputedStyle(el).color;
      const card = getComputedStyle(el.closest(".card")).backgroundImage;
      return {own, card};
    });
    const cardStart = colors.card.match(/rgb\([^)]*\)/)[0];
    const ratio = (a, b) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    const contrast = ratio(luminance(rgb(colors.own)), luminance(rgb(cardStart)));
    assert.ok(contrast >= 4.5, `contraste de la pastille ${contrast.toFixed(2)} < 4.5`);

    // Start and stop through the UI against the fake runner.
    await bare.getByRole("button", {name: "Démarrer", exact: true}).click();
    await bare.locator('.badge[data-state="active"]').first().waitFor();
    await bare.getByRole("button", {name: "Arrêter", exact: true}).click();
    await bare.locator('.badge[data-state="stopped"]').first().waitFor();

    // A unit stuck in a real systemd transition stays stoppable and restartable (not startable).
    const stuck = (route) => route.fulfill({json: {process: "transitioning", state: "transitioning", http: null, error: ""}});
    await page.route("**/api/services/proc-bare/status", stuck);
    await page.locator("#refresh").click();
    await bare.locator('.badge[data-state="transitioning"]').first().waitFor();
    const enabled = async (name) => !(await bare.getByRole("button", {name, exact: true}).isDisabled());
    assert.equal(await enabled("Démarrer"), false);
    assert.equal(await enabled("Arrêter"), true);
    assert.equal(await enabled("Redémarrer"), true);
    await page.unroute("**/api/services/proc-bare/status", stuck);

    await page.screenshot({path: path.join(screenshots, "process-families.png"), fullPage: true});
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exit(1); });
