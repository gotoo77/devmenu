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
    const firstCard = page.locator(".card").first();
    await firstCard.locator('.badge[data-state="stopped"]').first().waitFor();
    assert.equal(await firstCard.locator("details").evaluate(el => el.open), false);
    assert.equal(await firstCard.locator(".actions svg").count(), 5);
    await firstCard.locator("summary").press("Enter");
    await firstCard.getByText("Dernière observation", {exact: false}).waitFor();
    const info = firstCard.getByRole("button", {name: "Diagnostic"});
    await info.press("Enter");
    await page.locator("#diagnostic").waitFor();
    assert.match(await page.locator("#diagnostic-text").textContent(), /Processus géré/);
    await page.keyboard.press("Escape");
    assert.ok(await info.evaluate(el => document.activeElement === el));
    await firstCard.locator("summary").press("Space");
    assert.equal(await page.locator(".card").count(), 2);
    // Interrupt only the status reads, keeping the last observation on screen.
    const statuses = "**/api/services/*/status";
    const disconnect = route => route.abort("connectionrefused");
    await page.route(statuses, disconnect);
    await page.locator("#refresh").click();
    await page.locator("#connection").waitFor();
    assert.equal(await firstCard.locator(".badge").first().textContent(), "Arrêté");
    assert.equal(await firstCard.locator(".actions button:disabled").count(), 3);
    assert.ok(await page.locator("#manage").isDisabled());
    await page.unroute(statuses, disconnect);
    await page.locator("#connection").waitFor({state: "hidden", timeout: 12000});
    assert.ok(await firstCard.getByRole("button", {name: "Démarrer", exact: true}).isEnabled());
    assert.ok(await page.locator("#manage").isEnabled());
    // Historical cards have no invented manifest tags; personal tags need no registry edit.
    assert.equal(await page.locator(".card .tag").count(), 0);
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
    const video = page.locator('.card[data-id="video"]');
    const hostileTag = "<svg onload=window.hubXss=true>";
    await page.locator("#manage").click();
    const videoEditor = page.locator('.editor[data-id="video"]');
    const tagField = videoEditor.locator('[name="personal_tags"]');
    const unicodeTags = Array.from({length: 16}, (_,index) => String.fromCodePoint(0x1f300 + index).repeat(48)).join("\n");
    await tagField.focus();
    await page.keyboard.insertText(unicodeTags);
    assert.equal(await tagField.inputValue(), unicodeTags, "A valid Unicode paste must not be truncated");
    await page.locator("#save-cards").click();
    await page.locator("#manage-dialog").waitFor({state: "hidden"});
    assert.equal(await video.locator(".tag").count(), 16);
    const beforeInvalidTags = await page.evaluate(async () => (await fetch("/api/cards")).json());
    await page.locator("#manage").click();
    const tooManyTags = Array.from({length: 17}, (_,index) => String(index).padStart(2,"0") + "A".repeat(46)).join("\n");
    await tagField.fill("");
    await tagField.focus();
    await page.keyboard.insertText(tooManyTags);
    assert.equal(await tagField.inputValue(), tooManyTags, "An invalid paste must be refused as a whole, not truncated");
    await page.locator("#save-cards").click();
    await page.locator("#save-error").getByText("16 textes maximum", {exact: false}).waitFor();
    assert.deepEqual(await page.evaluate(async () => (await fetch("/api/cards")).json()), beforeInvalidTags);
    await videoEditor.locator('[name="personal_tags"]').fill(` Mes  outils \nMES OUTILS\nA,B\n${hostileTag}`, {timeout: 2000});
    await page.locator("#save-cards").click();
    await page.locator("#manage-dialog").waitFor({state: "hidden"});
    assert.deepEqual(await video.locator(".tag").allTextContents(), ["Mes outils", "A,B", hostileTag]);
    assert.equal(await video.locator(".tags svg").count(), 0);
    await page.reload();
    await page.locator("#manage:not(:disabled)").waitFor();
    assert.deepEqual(await video.locator(".tag").allTextContents(), ["Mes outils", "A,B", hostileTag]);
    await page.locator("#search").fill("mes outils");
    assert.deepEqual(await page.locator(".card:visible").getAttribute("data-id"), "video");
    await page.locator("#reset-filters").click();
    await page.locator("#tag-filter").selectOption("mes outils");
    assert.equal(await page.locator(".card:visible").count(), 1);
    await page.locator("#reset-filters").click();
    await page.locator("#manage").click();
    assert.equal(await videoEditor.locator('[name="personal_tags"]').inputValue(), `Mes outils\nA,B\n${hostileTag}`);
    await videoEditor.locator('[name="personal_tags"]').fill("Local\nRévisé");
    await page.locator("#save-cards").click();
    await page.locator("#manage-dialog").waitFor({state: "hidden"});
    assert.deepEqual(await video.locator(".tag").allTextContents(), ["Local", "Révisé"]);
    assert.equal(await page.locator('#tag-filter option[value="mes outils"]').count(), 0);
    await page.locator("#search").fill("révisé");
    assert.equal(await page.locator(".card:visible").count(), 1);
    await page.locator("#reset-filters").click();
    // Registering on disk and refreshing statuses never reload the registry.
    await page.locator("#manage").click();
    assert.equal(await page.locator(".editor").count(), 2);
    await page.locator("#close-manage").click();
    const beforeReload = await page.evaluate(async () => (await fetch("/api/cards")).json());
    await page.locator("#add-application").click();
    await page.locator("#reload-catalog").click();
    await page.locator("#manage-dialog").waitFor();
    assert.equal(await page.locator(".editor").count(), 3);
    const afterReload = await page.evaluate(async () => (await fetch("/api/cards")).json());
    assert.deepEqual(afterReload.cards, beforeReload.cards);
    assert.equal(afterReload.catalog.length, 3);
    assert.equal(await page.locator('.editor[data-id="third"] [type="checkbox"]').isChecked(), false);
    await page.locator('.editor[data-id="third"] [type="checkbox"]').check();
    const thirdEditor = page.locator('.editor[data-id="third"]');
    assert.ok((await thirdEditor.locator(".manifest-tags").textContent()).includes("Python"));
    await thirdEditor.locator('[name="personal_tags"]').fill("python\nPersonnel\nSTRASSE\nοσ");
    await page.locator("#save-cards").click();
    await page.locator("#manage-dialog").waitFor({state: "hidden"});
    assert.equal(await page.locator(".card").count(), 3);
    await page.screenshot({path: path.join(screenshots, "desktop-tags.png"), fullPage: true});
    await page.locator("#manage").click();
    await page.screenshot({path: path.join(screenshots, "desktop-manage.png"), fullPage: true});
    await page.locator("#close-manage").click();
    const savedCards = await page.evaluate(async () => (await fetch("/api/cards")).json());
    const mutations = [];
    page.on("request", (request) => { if (request.method() !== "GET") mutations.push(request.url()); });
    const visibleIds = () => page.locator(".card:visible").evaluateAll((elements) => elements.map((element) => element.dataset.id));
    assert.deepEqual(await page.locator('.card[data-id="third"] .tag').allTextContents(), ["Python", "<img src=x onerror=window.hubXss=true>", "Straße", "ΟΣ", "Personnel"]);
    assert.equal(await page.locator('#tag-filter option[value="strasse"], #tag-filter option[value="οσ"]').count(), 2);
    await page.locator("#add-application").click();
    assert.equal(await page.locator("#add-dialog").isVisible(), true);
    assert.ok((await page.locator("#add-dialog").textContent()).includes("register"));
    assert.equal(await page.locator("#add-dialog input, #add-dialog textarea, #add-dialog form").count(), 0);
    await page.screenshot({path: path.join(screenshots, "desktop-add.png"), fullPage: true});
    await page.keyboard.press("Escape");
    for (const [query, ids] of [["générique", ["third"]], ["séjours", ["third"]], ["Organisation", ["third"]], ["python", ["third"]], ["straße", ["third"]], ["strasse", ["third"]], ["οσ", ["third"]], ["no match", []]]) {
      await page.locator("#search").fill(query);
      assert.deepEqual(await visibleIds(), ids);
    }
    await page.locator("#no-results").waitFor({state: "visible"});
    await page.locator("#reset-filters").click();
    assert.equal((await visibleIds()).length, 3);
    await page.locator("#category-filter").selectOption("Organisation");
    assert.deepEqual(await visibleIds(), ["third"]);
    await page.locator("#tag-filter").selectOption("local");
    assert.deepEqual(await visibleIds(), []);
    await page.locator("#reset-filters").click();
    await page.locator("#tag-filter").selectOption("python");
    assert.deepEqual(await visibleIds(), ["third"]);
    await page.locator("#tag-filter").selectOption("strasse");
    assert.deepEqual(await visibleIds(), ["third"]);
    await page.locator("#tag-filter").selectOption("οσ");
    assert.deepEqual(await visibleIds(), ["third"]);
    await page.locator("#reset-filters").click();
    await page.locator("#sort").selectOption("name");
    assert.deepEqual(await visibleIds(), ["third", "transcript", "video"]);
    await page.locator("#sort").selectOption("category");
    assert.deepEqual(await visibleIds(), ["third", "video", "transcript"]);
    await page.locator("#reset-filters").click();
    assert.deepEqual(await visibleIds(), ["video", "transcript", "third"]);
    assert.equal(await page.locator(".tags img").count(), 0);
    assert.ok((await page.locator('.card[data-id="third"] .tags').textContent()).includes("<img"));
    assert.equal(await page.evaluate(() => window.hubXss), undefined);
    assert.deepEqual(mutations, []);
    assert.deepEqual(await page.evaluate(async () => (await fetch("/api/cards")).json()), savedCards);

    // Hold a save response: Close and Escape cannot expose controls before rerender completes.
    await page.locator("#manage").click();
    let releaseSave, saveArrived;
    const heldSave = new Promise((resolve) => { releaseSave = resolve; });
    const saveStarted = new Promise((resolve) => { saveArrived = resolve; });
    await page.route("**/api/cards", async (route) => {
      assert.equal(route.request().method(), "PUT");
      const response = await route.fetch();
      saveArrived();
      await heldSave;
      await route.fulfill({response});
    }, {times: 1});
    await page.locator("#save-cards").click();
    await saveStarted;
    const closeDisabledWhileSaving = await page.locator("#close-manage").isDisabled();
    await page.evaluate(() => document.getElementById("close-manage").click());
    await page.keyboard.press("Escape");
    const modalDuringSave = await page.locator("#manage-dialog").isVisible();
    releaseSave();
    await page.locator("#manage-dialog").waitFor({state: "hidden"});
    assert.equal(closeDisabledWhileSaving, true, "Saving must disable Close until the response is applied");
    assert.equal(modalDuringSave, true, "Saving must prevent Escape from exposing service controls");
    assert.deepEqual(mutations, [origin + "/api/cards"]);
    mutations.length = 0;

    // Hold one control response while filtering; the card node and pending state survive.
    const third = page.locator('.card[data-id="third"]');
    await third.evaluate((element) => { window.pendingCard = element; });
    let release, arrived;
    const held = new Promise((resolve) => { release = resolve; });
    const started = new Promise((resolve) => { arrived = resolve; });
    await page.route("**/api/services/third/start", async (route) => {
      const response = await route.fetch();
      arrived();
      await held;
      await route.fulfill({response});
    });
    await third.getByRole("button", {name: "Démarrer", exact: true}).click();
    await started;
    // Help and failed personalization save must not replace a pending card or execute controls.
    await page.locator("#add-application").click();
    await page.locator("#close-add").click();
    await page.locator("#manage").click();
    await thirdEditor.locator('[name="personal_tags"]').fill("Unsaved");
    await page.locator("#save-cards").click();
    await page.locator("#save-error").getByText("Attendez la fin", {exact: false}).waitFor();
    await page.locator("#close-manage").click();
    assert.deepEqual(await page.evaluate(async () => (await fetch("/api/cards")).json()), savedCards);
    assert.deepEqual(mutations, [origin + "/api/services/third/start"]);
    await page.locator("#search").fill("Vidéo");
    await page.locator("#sort").selectOption("name");
    assert.equal(await third.isVisible(), false);
    assert.equal(await third.locator(".actions button").first().isDisabled(), true);
    release();
    await page.waitForFunction(() => window.pendingCard.querySelector(".feedback").textContent.startsWith("Commande terminée."));
    // Let an ordinary successful status refresh happen while the card stays hidden.
    await page.locator("#refresh").click();
    await page.waitForFunction(() => !polling);
    await page.locator("#reset-filters").click();
    assert.equal(await third.evaluate((element) => element === window.pendingCard), true);
    assert.equal(await third.getByRole("button", {name: "Démarrer", exact: true}).isDisabled(), false);
    await third.getByText("Commande terminée.", {exact: false}).waitFor();
    assert.equal(await third.locator(".badge").first().textContent(), "Actif");
    assert.equal(mutations.filter((url) => url.endsWith("/third/start")).length, 1);
    await third.getByRole("button", {name: "Redémarrer", exact: true}).click();
    await third.getByText("Commande terminée.", {exact: false}).waitFor();
    await third.getByRole("button", {name: "Logs", exact: true}).click();
    await page.getByText("Journal factice", {exact: false}).waitFor();
    await page.locator("#close-logs").click();
    let releaseError, errorArrived;
    const heldError = new Promise((resolve) => { releaseError = resolve; });
    const errorStarted = new Promise((resolve) => { errorArrived = resolve; });
    await page.route("**/api/services/third/stop", async (route) => {
      errorArrived();
      await heldError;
      await route.fulfill({status: 503, contentType: "application/json", body: '{"error":"Échec factice"}'});
    }, {times: 1});
    await third.getByRole("button", {name: "Arrêter", exact: true}).click();
    await errorStarted;
    await page.locator("#search").fill("Vidéo");
    releaseError();
    await page.waitForFunction(() => window.pendingCard.querySelector(".feedback").textContent === "Échec factice");
    await page.locator("#refresh").click();
    await page.waitForFunction(() => !polling);
    await page.locator("#reset-filters").click();
    assert.equal(await third.locator(".feedback").textContent(), "Échec factice");
    await third.getByRole("button", {name: "Arrêter", exact: true}).click();
    await third.locator(".badge").first().filter({hasText: "Arrêté"}).waitFor();
    // Clearing personal tags preserves manifest tags, and removes stale filter/search entries.
    await page.locator("#manage").click();
    await thirdEditor.locator('[name="personal_tags"]').fill("");
    await videoEditor.locator('[name="personal_tags"]').fill("");
    await page.locator("#save-cards").click();
    await page.locator("#manage-dialog").waitFor({state: "hidden"});
    await page.reload();
    await page.locator("#manage:not(:disabled)").waitFor();
    assert.equal(await video.locator(".tag").count(), 0);
    assert.deepEqual(await third.locator(".tag").allTextContents(), ["Python", "<img src=x onerror=window.hubXss=true>", "Straße", "ΟΣ"]);
    assert.equal(await page.locator('#tag-filter option[value="personnel"], #tag-filter option[value="révisé"]').count(), 0);
    await page.locator("#search").fill("révisé");
    assert.deepEqual(await visibleIds(), []);
    await page.locator("#reset-filters").click();
    await page.locator("#manage").click();
    await page.locator('.editor[data-id="third"] [type="checkbox"]').uncheck();
    await page.locator("#save-cards").click();
    await page.locator("#manage-dialog").waitFor({state: "hidden"});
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
    await page.locator("#add-application").click();
    await page.screenshot({path: path.join(screenshots, "mobile-add.png"), fullPage: true});
    assert.ok(await page.locator("#add-dialog").evaluate((element) => element.scrollWidth <= element.clientWidth));
    await page.locator("#close-add").click();
    await page.locator("#manage").click();
    await videoEditor.locator('[name="personal_tags"]').fill("Mobile");
    await page.screenshot({path: path.join(screenshots, "mobile-manage.png"), fullPage: true});
    assert.ok(await page.locator("#manage-dialog").evaluate((element) => element.scrollWidth <= element.clientWidth));
    await page.locator("#save-cards").click();
    await page.locator("#manage-dialog").waitFor({state: "hidden"});
    await page.locator("#tag-filter").selectOption("mobile");
    assert.deepEqual(await visibleIds(), ["video"]);
    await page.reload();
    await page.locator("#manage:not(:disabled)").waitFor();
    assert.deepEqual(await video.locator(".tag").allTextContents(), ["Mobile"]);
    await page.screenshot({path: path.join(screenshots, "mobile.png"), fullPage: true});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    const targets = await video.locator(".actions > *").evaluateAll(items =>
      items.map(item => [item.offsetWidth, item.offsetHeight, item.title, item.getAttribute("aria-label")]));
    assert.equal(targets.length, 5);
    assert.ok(targets.every(([w, h, title, label]) => w >= 44 && h >= 44 && title && title === label));

    // A Git lag must never become a build claim. Only a click may start a probe.
    let observations = 0;
    await page.route(origin + "/api/cards", async route => {
      const response = await route.fetch();
      const json = await response.json();
      json.identity_service_ids = ["video"];
      await route.fulfill({response, json});
    }, {times: 1});
    await page.route(origin + "/api/services/video/identity", route => {
      observations++;
      assert.equal(route.request().method(), "POST");
      assert.deepEqual(route.request().postDataJSON(), {});
      return route.fulfill({json: {
        source: observations === 1
          ? {branch: "<img src=x>", commit: "a".repeat(40), dirty: true, upstream_local: "origin/main", ahead: 0, behind: 10}
          : {detached: true, dirty: false, commit: "b".repeat(40)},
        build: {commit: null, version: null, candidate_present: true},
        process: {pid: 123, executable: "<img src=x>", same_file_as_candidate: true},
      }});
    });
    await page.reload();
    await video.locator("summary").click();
    await page.locator("#refresh").click();
    await page.waitForFunction(() => !polling);
    assert.equal(observations, 0);
    await video.getByRole("button", {name: "Observer l’identité"}).click();
    await video.locator(".identity").filter({hasText: "10 en retard"}).waitFor();
    const identity = video.locator(".identity");
    assert.deepEqual(await identity.locator("h4").allTextContents(), ["Source", "Build", "Exécution"]);
    const buildRows = identity.locator("section").filter({hasText: "Build"});
    assert.deepEqual(await buildRows.locator("dt").allTextContents(), ["Version", "Commit"]);
    assert.deepEqual(await buildRows.locator("dd").allTextContents(), ["Inconnue", "Inconnu"]);
    assert.match(await video.locator("summary").getAttribute("title"), /10 en retard sur origin\/main/);
    assert.ok(await identity.evaluate(el => el.scrollWidth <= el.clientWidth));
    await page.screenshot({path: path.join(screenshots, "mobile-identity.png"), fullPage: true});
    assert.equal(await video.locator(".identity img").count(), 0);
    await video.getByRole("button", {name: "Diagnostic"}).click();
    assert.match(await page.locator("#diagnostic-text").textContent(), /"same_file_as_candidate": true/);
    await page.keyboard.press("Escape");
    assert.equal(observations, 1);
    await video.getByRole("button", {name: "Actualiser l’identité"}).click();
    await identity.filter({hasText: "HEAD détachée"}).waitFor();
    assert.equal(await video.locator("summary").getAttribute("title"), null);
    assert.equal(await video.locator("summary").getAttribute("aria-label"), null);
    assert.doesNotMatch(await identity.textContent(), /en retard|À jour/);
    assert.equal(observations, 2);
    // UI fixture only. No native launcher or personal application is involved.
    const game = {service_id: "game", name: "Jeu", description: "Test", icon: "G", category: "Jeux"};
    await page.route(origin + "/api/cards", route => route.fulfill({json: {
      cards: [game], catalog: [{...game, backend: "native-windows", tags: []}], tag_keys: {},
    }}));
    await page.route(origin + "/api/services/game/status", route => route.fulfill({
      json: {process: "active", state: "active", exit_code: null},
    }));
    await page.reload();
    const gameCard = page.locator('.card[data-id="game"]');
    await gameCard.getByRole("button", {name: "En cours d’exécution"}).waitFor();
    assert.equal(await gameCard.locator(".actions > *").count(), 1);
    assert.ok(await gameCard.locator(".actions button").isDisabled());
    assert.equal(await gameCard.locator(".actions svg").count(), 1);
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
})().catch((error) => { console.error(error); process.exitCode = 1; });
