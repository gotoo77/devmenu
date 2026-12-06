"use strict";
const assert = require("node:assert/strict");
const path = require("node:path");
const [origin, modulePath, browserPath, screenshots] = process.argv.slice(2);
const {chromium} = require(modulePath);

(async () => {
  const browser = await chromium.launch({executablePath: browserPath, headless: true, args: ["--no-sandbox"]});
  const page = await browser.newPage({viewport: {width: 1280, height: 900}});
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  // Fail closed on any network request outside this throwaway Hub.
  await page.route("**/*", (route) => route.request().url().startsWith(origin + "/") ? route.continue() : route.abort());
  try {
    await page.goto(origin);
    await page.locator(".card").first().getByText("Dernière observation", {exact: false}).waitFor();
    assert.equal(await page.locator(".card").count(), 2);
    await page.screenshot({path: path.join(screenshots, "desktop.png"), fullPage: true});
    for (let i = 0; i < 2; i++) {
      const card = page.locator(".card").nth(i);
      await card.getByRole("button", {name: "Démarrer", exact: true}).click();
      await card.locator(".badge").first().filter({hasText: "Actif"}).waitFor();
      assert.equal(await card.locator(".evidence p").nth(2).locator(".badge").textContent(), "Répond (2xx/3xx)");
      await card.getByRole("button", {name: "Logs", exact: true}).click();
      await page.getByText("Journal factice", {exact: false}).waitFor();
      assert.ok((await page.locator("#logs-output").textContent()).includes("<script>window.hubXss=true</script>"));
      assert.equal(await page.evaluate(() => window.hubXss), undefined);
      await page.locator("#close-logs").click();
      await card.getByRole("button", {name: "Redémarrer", exact: true}).click();
      await card.getByText("Commande terminée.", {exact: false}).waitFor();
      await card.getByRole("button", {name: "Arrêter", exact: true}).click();
      await card.locator(".badge").first().filter({hasText: "Arrêté"}).waitFor();
    }
    await page.locator("#manage").click();
    const first = page.locator(".editor").first();
    await first.locator('[name="name"]').fill("Carte <script>window.hubXss=true</script>");
    await first.locator('[name="description"]').fill("Description personnalisée");
    await first.locator('[name="category"]').fill("Mes outils");
    await first.locator('[name="icon"]').fill("✨");
    await first.locator('[name="order"]').fill("0");
    await page.locator(".editor").nth(1).locator('[type="checkbox"]').uncheck();
    await page.locator("#save-cards").click();
    await page.locator("#manage-dialog").waitFor({state: "hidden"});
    assert.equal(await page.locator(".card").count(), 1);
    await page.reload();
    await page.getByRole("heading", {name: "Carte <script>window.hubXss=true</script>", exact: true}).waitFor();
    assert.equal(await page.evaluate(() => window.hubXss), undefined);
    await page.locator("#manage").click();
    await page.locator(".editor").nth(1).locator('[type="checkbox"]').check();
    await page.locator("#save-cards").click();
    await page.locator("#manage-dialog").waitFor({state: "hidden"});
    assert.equal(await page.locator(".card").count(), 2);
    await page.setViewportSize({width: 390, height: 844});
    await page.screenshot({path: path.join(screenshots, "mobile.png"), fullPage: true});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
})().catch((error) => { console.error(error); process.exitCode = 1; });
