"use strict";

const $ = (id) => document.getElementById(id);
const labels = {active: "Actif", stopped: "Arrêté", transitioning: "En transition", unavailable: "Indisponible", error: "Erreur", unknown: "Non observé"};
let token = "", cards = [], catalog = [], tagKeys = {}, polling = false, savingCards = false;
let offline = false, reloading = false;
const views = new Map(), pending = new Set();

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

class NetworkError extends Error {}

async function api(path, method = "GET", body) {
  const headers = {};
  if (method !== "GET") Object.assign(headers, {"Content-Type": "application/json", "X-CSRF-Token": token});
  let response, data;
  try {
    response = await fetch(path, {method, headers, body: body === undefined ? undefined : JSON.stringify(body), cache: "no-store", signal: AbortSignal.timeout(75000)});
    data = await response.json();
  } catch (error) {
    if (error instanceof TypeError || error.name === "TimeoutError") {
      throw new NetworkError("Connexion au Hub interrompue.");
    }
    throw error;
  }
  if (!response.ok) throw new Error(data.error || `Erreur HTTP ${response.status}`);
  return data;
}

function notice(text, error = false) {
  $("notice").textContent = text;
  $("notice").className = error ? "notice-error" : "";
}

const paths = {
  start: "M6 4L20 12 6 20Z",
  stop: "M5 5H19V19H5Z",
  restart: "M20 10A8.3 8.3 0 1 0 19 16M20 4V10H14",
  logs: "M4 6L10 12 4 18M12 18H20",
  open: "M14 4H20V10M20 4L10 14M10 5H4V20H19V14",
  info: "M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M12 11V16M12 8V8.2",
};

function labelAction(element, label) {
  element.title = label;
  element.setAttribute("aria-label", label);
}

function actionIcon(action, label) {
  const element = action === "open" ? node("a", "open") : node("button");
  if (action !== "open") element.type = "button";
  labelAction(element, label);
  element.dataset.action = action;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", paths[action]);
  svg.append(path);
  element.append(svg);
  return element;
}

function renderIdentity(output, summary, report, stamp) {
  const {source: s, process: p, build: b} = report;
  const file = p.same_file_as_candidate;
  const alerts = [];
  if (s?.dirty) alerts.push("Modifications locales");
  if (s?.behind > 0) alerts.push(`${s.behind} en retard sur ${s.upstream_local} (référence locale)`);
  if (b.candidate_present === false) alerts.push("Binaire candidat absent");
  if (file === false) alerts.push("Exécutable actif différent du candidat");
  if (alerts.length) {
    summary.classList.add("attention");
    summary.title = alerts.join(" · ");
    summary.setAttribute("aria-label", `Détails · ${summary.title}`);
  }

  output.replaceChildren();
  function section(title, rows) {
    const group = node("section"), list = node("dl");
    group.append(node("h4", "", title), list);
    for (const [label, value, tone] of rows) {
      list.append(node("dt", "", label), node("dd", tone, value));
    }
    output.append(group);
  }

  const tracking = s?.upstream_local && !s.detached;
  const gap = tracking
    ? [s.ahead && `${s.ahead} en avance`, s.behind && `${s.behind} en retard`].filter(Boolean).join(" · ") || "À jour"
    : "Non observable";
  section("Source", [
    ["Branche", s?.detached ? "HEAD détachée" : s?.branch ?? "Inconnue", "mono"],
    ["Commit", s?.commit?.slice(0, 7) ?? "Inconnu", "mono"],
    ["Modifications", s?.dirty == null ? "Inconnues" : s.dirty ? "Oui" : "Non", s?.dirty && "warn"],
    [tracking ? `${s.upstream_local} (local)` : "Écart Git", gap, s?.behind > 0 && "warn"],
  ]);
  section("Build", [
    ["Version", b.version ?? "Inconnue"],
    ["Commit", b.commit?.slice(0, 7) ?? "Inconnu", "mono"],
  ]);
  const comparison = b.candidate_present === false ? "Candidat absent"
    : file == null ? "Non comparable" : file ? "Identique au candidat" : "Différent du candidat";
  section("Exécution", [
    ["PID", p.pid ?? "Inconnu", "mono"],
    ["Binaire", comparison, b.candidate_present === false || file === false ? "warn" : file ? "ok" : ""],
  ]);
  output.append(node("small", "", `Identité observée le ${stamp}`));
}

function identityDetails(card, details, summary) {
  const button = node("button", "observe", "Observer l’identité");
  button.type = "button";
  const output = node("div", "identity");
  output.setAttribute("role", "status");
  details.append(button, output);

  button.onclick = async () => {
    const view = views.get(card.service_id);
    if (offline || pending.has(card.service_id) || view.observing) return;
    view.identity = "";
    summary.removeAttribute("title");
    summary.removeAttribute("aria-label");
    summary.classList.remove("attention");
    view.observing = true;
    updateButtons(view);
    const revision = view.revision;
    output.textContent = "Observation en cours…";
    try {
      const report = await api(`/api/services/${card.service_id}/identity`, "POST", {});
      if (revision !== view.revision || offline) {
        output.textContent = "Observation interrompue. Réessayez.";
        return;
      }
      const stamp = new Date().toLocaleString("fr-FR");
      renderIdentity(output, summary, report, stamp);
      view.identity = [`Identité observée le ${stamp}`, JSON.stringify(report, null, 2)].join("\n");
      button.textContent = "Actualiser l’identité";
    } catch (error) {
      output.textContent = error.message;
    } finally {
      view.observing = false;
      updateButtons(view);
    }
  };
  return button;
}

function diagnostic(card, service, view) {
  $("diagnostic-title").textContent = `Diagnostic · ${card.name}`;
  $("diagnostic-text").textContent = [
    card.service_id, service.url || (service.backend === "process" ? "Processus géré (sans URL)" : "Application native Windows"),
    view.observed.textContent, ...Array.from(view.evidence.children,
      line => Array.from(line.children, item => item.textContent).join(" : ")),
    view.feedback.textContent, view.identity || "",
  ].join("\n");
  $("copy-status").textContent = "";
  $("diagnostic").showModal();
}

$("close-diagnostic").onclick = () => $("diagnostic").close();
$("copy").onclick = async () => {
  const output = $("diagnostic-text");
  try {
    await navigator.clipboard.writeText(output.textContent);
    $("copy-status").textContent = "Copié";
  } catch {
    const range = document.createRange();
    range.selectNodeContents(output);
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    $("copy-status").textContent = "Texte sélectionné, utilisez Ctrl+C.";
  }
};

function connectionLost(lost) {
  if (offline === lost) return;
  offline = lost;
  $("connection").hidden = !lost;
  $("manage").disabled = lost;
  $("reload-catalog").disabled = lost || reloading;
  $("save-cards").disabled = lost || savingCards;
  views.forEach(updateButtons);
}

function updateButtons(view) {
  const hardBusy = offline || pending.has(view.element.dataset.id);
  const transitioning = view.lastState?.state === "transitioning";
  // A process unit reported as activating/deactivating must stay stoppable or
  // restartable; only Start remains blocked. If the server action lock is held, the
  // server answers 409 to a click, which is harmless.
  const stuck = view.proc && view.lastState?.process === "transitioning";
  const busy = hardBusy || transitioning;

  if (view.observeButton) view.observeButton.disabled = busy || Boolean(view.observing);
  view.buttons.forEach((button, index) => {
    button.disabled = (hardBusy || (transitioning && !(stuck && index > 0)))
      || (view.native && view.lastState?.process === "active");
  });
}

function showState(id, state) {
  const view = views.get(id);
  if (!view) return;
  view.process.textContent = labels[state.process] || "Non observé";
  view.process.dataset.state = state.process;
  if (view.native) {
    const code = state.exit_code;
    view.exitCode.textContent = Number.isInteger(code)
      ? String(code)
      : state.process === "active" ? "En cours" : "Inconnue";
    view.exitCode.dataset.state = Number.isInteger(code)
      ? code === 0 ? "active" : "error"
      : "unknown";
  } else if (view.http) {
    view.http.textContent = state.http === null ? "Non observé" : state.http ? "Répond (2xx/3xx)" : "Ne répond pas en 2xx/3xx";
    view.http.dataset.state = state.http === null ? "unknown" : state.http ? "active" : "unavailable";
  }
  view.overall.textContent = labels[state.state] || "Non observé";
  view.overall.dataset.state = state.state;
  view.observed.textContent = `Dernière observation : ${new Date().toLocaleTimeString("fr-FR")}`;
  view.lastState = state;
  updateButtons(view);

  if (view.native) {
    labelAction(view.buttons[0], state.process === "active"
      ? "En cours d’exécution"
      : "Lancer");
  }
  if (!pending.has(id) && state.error) {
    view.feedback.textContent = state.error;
    view.feedback.className = "feedback error";
  }
}

async function control(id, action) {
  if (offline || pending.has(id)) return;
  pending.add(id);
  const view = views.get(id);
  const trigger = document.activeElement;
  const restoreFocus = view.buttons.includes(trigger);
  view.controlFeedback = true;
  view.revision++;
  updateButtons(view);
  view.feedback.className = "feedback";
  view.feedback.textContent = {start: "Démarrage en cours…", stop: "Arrêt en cours…", restart: "Redémarrage en cours…"}[action];
  view.overall.textContent = "En transition";
  view.overall.dataset.state = "transitioning";
  try {
    const state = await api(`/api/services/${id}/${action}`, "POST", {});
    view.feedback.textContent = "Commande terminée. État observé ci-dessus.";
    pending.delete(id);
    showState(id, state);
  } catch (error) {
    view.feedback.textContent = error.message;
    view.feedback.className = "feedback error";
    view.overall.textContent = "Erreur de contrôle";
    view.overall.dataset.state = "error";
  } finally {
    pending.delete(id);
    updateButtons(view);
    if (restoreFocus && document.activeElement === document.body) {
      (trigger.disabled ? view.element.querySelector("summary") : trigger).focus({preventScroll: true});
    }
  }
}

async function logs(id, name) {
  $("logs-title").textContent = `Logs · ${name}`;
  $("logs-output").textContent = "Lecture des dernières lignes…";
  $("logs-info").textContent = "100 lignes au maximum, sans suivi continu.";
  $("logs-dialog").showModal();
  try {
    const data = await api(`/api/services/${id}/logs`);
    $("logs-output").textContent = data.text || "Aucune ligne disponible.";
    if (data.truncated) $("logs-info").textContent += " Sortie tronquée à 16 Kio.";
  } catch (error) { $("logs-output").textContent = error.message; }
}

function cardTags(card) {
  const service = catalog.find((item) => item.service_id === card.service_id);
  const tags = new Map();
  for (const [values, personal] of [[service.tags, false], [card.personal_tags || [], true]]) {
    for (const text of values) {
      const key = tagKeys[text];
      if (!tags.has(key)) tags.set(key, {text, personal, key});
    }
  }
  return [...tags.values()];
}

function filterOptions() {
  const categories = new Map(), tags = new Map();
  for (const card of cards) {
    categories.set(card.category, card.category);
    for (const tag of cardTags(card)) {
      if (!tags.has(tag.key)) tags.set(tag.key, tag.text);
    }
  }
  for (const [id, values, label] of [["category-filter", categories, "Toutes les catégories"], ["tag-filter", tags, "Tous les tags"]]) {
    const select = $(id), previous = select.value;
    select.replaceChildren();
    const all = node("option", "", label);
    all.value = "";
    select.append(all);
    for (const [value, text] of [...values].sort((a, b) => a[1].localeCompare(b[1], "fr"))) {
      const option = node("option", "", text);
      option.value = value;
      select.append(option);
    }
    select.value = values.has(previous) ? previous : "";
  }
}

function filterCards() {
  const query = $("search").value.trim().toLocaleLowerCase("fr");
  const category = $("category-filter").value, tag = $("tag-filter").value;
  const sort = $("sort").value;
  const ranked = cards.map((card, index) => ({card, index}));
  if (sort !== "custom") ranked.sort((a, b) => a.card[sort].localeCompare(b.card[sort], "fr", {sensitivity: "base"}) || a.index - b.index);
  let visible = 0;
  for (const {card} of ranked) {
    const tags = cardTags(card);
    const text = [card.name, card.description, card.category, ...tags.flatMap((tag) => [tag.text, tag.key])].join(" ").toLocaleLowerCase("fr");
    const matches = text.includes(query) && (!category || card.category === category) && (!tag || tags.some((item) => item.key === tag));
    const element = views.get(card.service_id).element;
    element.hidden = !matches;
    $("cards").append(element); // Move the existing node, preserving pending controls and feedback.
    if (matches) visible++;
  }
  $("empty").hidden = cards.length > 0;
  $("no-results").hidden = !cards.length || visible > 0;
  $("summary").textContent = `${visible} / ${cards.length} application${cards.length > 1 ? "s" : ""} · contrôles locaux`;
}

function cardHeading(element, card, kind) {
  element.dataset.family = kind;
  element.classList.toggle("windows-card", kind === "native");
  element.classList.toggle("process-card", kind === "process");
  const top = node("div", "card-top"), title = node("div");
  const category = node("p", "category", card.category);
  if (kind === "native") category.append(node("span", "platform", "Windows"));
  if (kind === "process") {
    const badge = node("span", "platform process-badge", " Processus");
    badge.prepend(Object.assign(node("span", "", "⚙"), {ariaHidden: "true"}));
    category.append(badge);
  }
  title.append(category, node("h3", "", card.name));
  top.append(node("span", "icon", card.icon), title);
  return top;
}

// A single Bash argument. No user text outside quotes, including apostrophes.
// Escape non-ASCII and control characters to keep clipboard data on one safe line.
function addCommand(manifest) {
  const arg = JSON.stringify(manifest).replace(/['!\x7f-\uffff]/g,
    ch => "\\u" + ch.charCodeAt(0).toString(16).padStart(4, "0"));
  return "devmenu-hub add '" + arg + "'";
}

const assistant = $("assistant");
let preparedService = null;

function registrationStep(service) {
  preparedService = service;
  const button = $("reload-catalog"), status = $("reload-status");
  $("manual-reload").hidden = Boolean(service);
  button.textContent = service ? "Vérifier l’enregistrement" : "Recharger le catalogue";
  status.textContent = service ? "En attente de confirmation dans le terminal." : "";
  if (service) {
    $("verify-area").append(button, status);
  } else {
    $("manual-reload").append(button);
    $("manual-reload").after(status);
  }
}

function clearDraft() {
  assistant.reset();
  updateDraft();
}

$("discard-draft").addEventListener("click", clearDraft);
function updateDraft() {
  const backend = assistant.elements.namedItem("backend").value;
  for (const label of assistant.querySelectorAll("[data-kind]")) {
    label.hidden = label.dataset.kind !== backend;
    label.querySelector("input").disabled = label.hidden;
  }
  registrationStep(null);
  $("prepared").hidden = true;
  for (const id of ["draft-error", "copy-result", "add-command", "manifest-json"]) $(id).textContent = "";
  const data = Object.fromEntries(new FormData(assistant));
  const card = {icon: data.icon || "📦", name: data.name.trim() || "Mon application", category: data.category.trim() || "Catégorie"};
  const draft = $("draft");
  draft.replaceChildren(cardHeading(draft, card, backend === "native-windows" ? "native" : "web"));
  if (data.description.trim()) draft.append(node("p", "description", data.description));
  return data;
}

assistant.addEventListener("input", updateDraft);
assistant.addEventListener("submit", event => {
  event.preventDefault();
  const data = updateDraft();
  const fail = text => { $("draft-error").textContent = text; };
  if (Object.entries(data).some(([key, value]) => key !== "tags" && !value.trim())) {
    return fail("Remplissez les champs obligatoires.");
  }
  data.tags = data.tags.split(",").map(tag => tag.trim()).filter(Boolean);
  if (data.tags.length > 16 || data.tags.some(tag => [...tag].length > 48)) {
    return fail("16 tags maximum, chacun de 48 caractères au plus.");
  }
  if (data.backend === "systemd") {
    data.url = "http://127.0.0.1:" + Number(data.port);
    delete data.port;
  } else {
    const valid = path => /^\/mnt\/[a-z]\/[^/]/.test(path) && path.split("/").slice(3)
      .every(part => part && !/[. ]$|[\\:*?"<>|]/.test(part));
    if (!valid(data.executable) || !/\.exe$/i.test(data.executable) || !valid(data.working_directory)) {
      return fail("Indiquez un .exe et un dossier au format /mnt/i/Jeux/Mon jeu, sans argument.");
    }
  }
  const manifest = {schema_version: 1, service: data};
  const command = addCommand(manifest);
  $("manifest-json").textContent = JSON.stringify(manifest, null, 2);
  $("prepared").hidden = false;
  registrationStep(data);
  const long = command.length > 4000;
  $("copy-command").disabled = long;
  $("add-command").textContent = long ? "Commande trop longue pour le terminal. Utilisez le manifeste ci-dessous et l’ajout manuel." : command;
  $("add-command").focus();
});
$("copy-command").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("add-command").textContent);
    $("copy-result").textContent = "Commande copiée.";
  } catch {
    $("copy-result").textContent = "Sélectionnez et copiez la commande ci-dessus.";
  }
});
updateDraft();

function renderCards(identityIds = []) {
  views.clear();
  $("cards").replaceChildren();
  $("empty").hidden = cards.length > 0;
  $("summary").textContent = `${cards.length} application${cards.length > 1 ? "s" : ""} · contrôles locaux`;
  for (const card of cards) {
    const service = catalog.find((item) => item.service_id === card.service_id);
    const element = node("article", "card");
    element.dataset.id = card.service_id;
    const kind = {"native-windows": "native", process: "process"}[service.backend] || "web";
    const native = kind === "native";
    const proc = kind === "process";
    const top = cardHeading(element, card, kind);
    const url = service.url
      ? node("a", "url", service.url)
      : node("p", "url", native ? "Application native Windows" : "Processus géré · systemd --user");

    if (service.url) {
      Object.assign(url, {href: service.url, target: "_blank", rel: "noopener noreferrer"});
    }
    const evidence = node("div", "evidence"), fields = {};
    const evidenceFields = native
      ? [["overall", "État"], ["process", "Processus suivi"], ["exitCode", "Dernière sortie"]]
      : [["overall", "État"], ["process", "Processus géré"], ...(service.url || !proc ? [["http", "Disponibilité HTTP"]] : [])];

    for (const [key, label] of evidenceFields) {
      const line = node("p"), value = node("span", "badge", "Non observé");
      line.append(node("span", "", label), value);
      fields[key] = value;
      evidence.append(line);
    }
    const actions = node("div", "actions"), buttons = [];
    const controls = native
      ? [["start", "Lancer"]]
      : [["start", "Démarrer"], ["stop", "Arrêter"], ["restart", "Redémarrer"]];

    for (const [action, label] of controls) {
      const button = actionIcon(action, label);
      button.addEventListener("click", () => control(card.service_id, action));
      buttons.push(button);
      actions.append(button);
    }
    if (!native) {
      const logButton = actionIcon("logs", "Logs"), open = actionIcon("open", "Ouvrir");
      logButton.addEventListener("click", () => logs(card.service_id, card.name));
      if (service.url) Object.assign(open, {href: service.url, target: "_blank", rel: "noopener noreferrer"});
      actions.append(logButton);
      if (service.url) actions.append(open);
    }
    const feedback = node("p", "feedback", "En attente de la première observation…");
    feedback.setAttribute("role", "status");
    const tags = node("div", "tags");
    for (const tag of cardTags(card)) {
      const badge = node("span", tag.personal ? "tag personal-tag" : "tag", tag.text);
      badge.title = tag.personal ? "Tag personnel" : "Tag du manifeste";
      tags.append(badge);
    }
    const details = node("details"), observed = node("p", "observed");
    const info = actionIcon("info", "Diagnostic");
    info.onclick = () => diagnostic(card, service, views.get(card.service_id));

    const summary = node("summary", "", "Détails");
    details.append(summary, node("p", "description", card.description), tags, url, observed, info);
    const observeButton = identityIds.includes(card.service_id) && !native
      ? identityDetails(card, details, summary) : null;
    element.setAttribute("aria-label", proc ? `${card.name} · processus géré` : card.name);
    element.append(top, evidence, actions, feedback, details);
    if (native) {
      details.append(node(
        "p",
        "feedback",
        "Fermez l’application depuis Windows. Seuls les processus lancés par cette instance du Hub sont suivis."
      ));
    }

    $("cards").append(element);
    views.set(card.service_id, {
      ...fields, observeButton, observed, evidence, feedback, buttons, element, native, proc,
      revision: 0, lastState: null
    });
  }
  filterOptions();
  filterCards();
}

async function refresh() {
  if (polling) return;
  polling = true;
  try {
    if (offline) {
      // A restarted Hub has a new token and may serve a different catalog.
      // Never replay a mutation or discard an open editor.
      let session;
      try { session = await api("/api/session"); }
      catch { return; }
      if (session.csrf_token !== token) {
        if ($("manage-dialog").open) {
          $("save-error").textContent = "Hub redémarré. Copiez vos modifications avant de fermer pour recharger.";
        } else if (!pending.size && !savingCards) {
          location.reload();
        }
        return;
      }
    }
    const failures = [];
    let responses = 0;
    await Promise.all(cards.map(async (card) => {
      const view = views.get(card.service_id);
      if (!view || pending.has(card.service_id)) return;

      const revision = view.revision;
      const isCurrent = () => views.get(card.service_id) === view
        && view.revision === revision
        && !pending.has(card.service_id);

      try {
        const state = await api(`/api/services/${card.service_id}/status`);
        if (!isCurrent()) return;

        responses++;
        showState(card.service_id, state);

        if ((view.native || !view.controlFeedback) && !state.error) {
          view.feedback.textContent = "";
          view.feedback.className = "feedback";
        }
      } catch (error) {
        if (!isCurrent()) return;
        if (error instanceof NetworkError) {
          failures.push({id: card.service_id, isCurrent});
          return;
        }
        responses++;
        showState(card.service_id, {state: "error", process: "unknown", http: null, error: error.message});
      }
    }));
    const missed = failures.filter(item => item.isCurrent());
    if (!responses && missed.length) {
      connectionLost(true);
      return;
    }
    if (responses) connectionLost(false);
    for (const {id} of missed) {
      showState(id, {state: "error", process: "unknown", http: null, error: "Observation impossible."});
    }
  } finally { polling = false; }
}

function manageCards() {
  $("catalog-result").textContent = "";
  $("card-editors").replaceChildren();
  $("save-error").textContent = "";
  for (const [index, service] of catalog.entries()) {
    const current = cards.find((card) => card.service_id === service.service_id);
    const editor = node("section", "editor");
    editor.dataset.id = service.service_id;
    const heading = node("label", "editor-title"), checkbox = node("input");
    checkbox.type = "checkbox";
    checkbox.checked = Boolean(current);
    heading.append(checkbox, document.createTextNode(service.name));
    const fields = node("div", "editor-fields");
    for (const [key, label, maximum] of [["name", "Nom", 200], ["category", "Catégorie", 100], ["icon", "Icône (texte ou emoji)", 32], ["order", "Ordre", 9999], ["description", "Description", 1000]]) {
      const wrapper = node("label", key === "description" ? "wide" : "", label);
      const input = node(key === "description" ? "textarea" : "input");
      input.name = key;
      input.value = current ? current[key] : key === "order" ? index : service[key];
      input.required = checkbox.checked;
      if (key === "order") { input.type = "number"; input.min = "0"; input.max = "9999"; input.step = "1"; }
      else input.maxLength = maximum;
      wrapper.append(input);
      fields.append(wrapper);
    }
    const manifestTags = node("p", "manifest-tags", `Tags du manifeste (lecture seule) : ${service.tags.length ? service.tags.join(" · ") : "aucun"}`);
    const tagLabel = node("label", "wide", "Tags personnels (un par ligne, 16 maximum, 48 caractères par tag)");
    const tagInput = node("textarea");
    tagInput.name = "personal_tags";
    tagInput.value = (current?.personal_tags || []).join("\n");
    tagInput.placeholder = "Ex. : Favori\nTravail";
    tagLabel.append(tagInput, node("span", "", "Laissez vide pour supprimer vos tags personnels. Les tags du manifeste sont conservés."));
    fields.append(manifestTags, tagLabel);
    checkbox.addEventListener("change", () => fields.querySelectorAll("input,textarea").forEach((input) => { input.required = checkbox.checked && input.name !== "personal_tags"; }));
    editor.append(heading, fields);
    $("card-editors").append(editor);
  }
  $("manage-dialog").showModal();
}

$("cards-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (offline || savingCards) return;
  if (pending.size) { $("save-error").textContent = "Attendez la fin des opérations en cours."; return; }
  const selected = [];
  for (const editor of $("card-editors").children) {
    if (!editor.querySelector("input[type=checkbox]").checked) continue;
    const card = {service_id: editor.dataset.id};
    editor.querySelectorAll("[name]").forEach((input) => {
      if (input.name === "personal_tags") {
        const values = input.value.split(/\r?\n/).filter((value) => value.trim());
        const current = cards.find((item) => item.service_id === card.service_id);
        if (values.length || current?.personal_tags) card.personal_tags = values;
      } else card[input.name] = input.name === "order" ? Number(input.value) : input.value;
    });
    selected.push(card);
  }
  savingCards = true;
  $("save-cards").disabled = true;
  $("close-manage").disabled = true;
  try {
    const data = await api("/api/cards", "PUT", {schema_version: 1, cards: selected});
    cards = data.cards;
    catalog = data.catalog;
    tagKeys = data.tag_keys;
    renderCards(data.identity_service_ids);
    $("manage-dialog").close();
    notice("Cartes enregistrées.");
    await refresh();
  } catch (error) { $("save-error").textContent = error.message; }
  finally {
    savingCards = false;
    $("save-cards").disabled = offline;
    $("close-manage").disabled = false;
  }
});

$("close-logs").addEventListener("click", () => $("logs-dialog").close());
$("close-manage").addEventListener("click", () => { if (!savingCards) $("manage-dialog").close(); });
$("manage-dialog").addEventListener("cancel", (event) => { if (savingCards) event.preventDefault(); });
$("manage").addEventListener("click", manageCards);
$("add-application").addEventListener("click", () => {
  if (!preparedService) $("reload-status").textContent = "";
  $("add-dialog").showModal();
});
$("add-dialog").addEventListener("cancel", event => { if (reloading) event.preventDefault(); });
$("reload-catalog").addEventListener("click", async () => {
  if (offline || reloading) return;
  const status = $("reload-status");
  const expected = preparedService;
  reloading = true;
  assistant.inert = true;
  $("discard-draft").disabled = true;
  $("reload-catalog").disabled = true;
  $("close-add").disabled = true;
  status.textContent = "Lecture du catalogue…";
  try {
    const data = await api("/api/catalog/reload", "POST", {});
    // Existing definitions cannot change. Keep live cards, filters and pending controls.
    catalog = data.catalog;
    if (expected) {
      const match = catalog.find(item => item.service_id === expected.id);
      if (!match) {
        status.textContent = expected.name + " est absent du catalogue. Exécutez la commande, confirmez avec oui puis réessayez. Si vous l’avez déjà fait, vérifiez le registre cible.";
        return;
      }
      if (match.name !== expected.name || (match.backend || "systemd") !== expected.backend
          || (match.url || null) !== (expected.url || null)) {
        status.textContent = "Cet identifiant désigne déjà une autre application. Vérifiez la définition dans le terminal.";
        return;
      }
      clearDraft();
    }
    $("add-dialog").close();
    manageCards();
    if (expected) {
      const checkbox = $("card-editors").querySelector('.editor[data-id="' + expected.id + '"] input[type=checkbox]');
      $("catalog-result").textContent = expected.name + (checkbox.checked
        ? " est déjà sélectionnée." : " figure au catalogue. Cochez sa carte puis enregistrez.");
      checkbox.focus();
      return;
    }
    $("catalog-result").textContent = data.added
      ? `Applications ajoutées au catalogue : ${data.added}. Cochez celles à afficher.`
      : "Catalogue à jour. Sélectionnez les applications à afficher.";
  } catch (error) {
    status.textContent = `Rechargement non confirmé. ${error.message}`;
  } finally {
    reloading = false;
    assistant.inert = false;
    $("discard-draft").disabled = false;
    $("reload-catalog").disabled = offline;
    $("close-add").disabled = false;
  }
});
$("close-add").addEventListener("click", () => $("add-dialog").close());
$("refresh").addEventListener("click", refresh);
$("manage").disabled = true;
$("search").addEventListener("input", filterCards);
for (const id of ["category-filter", "tag-filter", "sort"]) $(id).addEventListener("change", filterCards);
$("reset-filters").addEventListener("click", () => {
  $("search").value = "";
  $("category-filter").value = "";
  $("tag-filter").value = "";
  $("sort").value = "custom";
  filterCards();
});

(async () => {
  try {
    const session = await api("/api/session");
    token = session.csrf_token;
    if (session.build) {
      const b = session.build;
      $("build-info").textContent = `DevMenu Hub v${b.version} · ${b.commit.slice(0, 7)} · ${b.state} · ${b.provenance} · ${b.mode} · Python ${b.python} · ${b.platform}`;
      $("build-info").title = `Commit: ${b.commit} | Build: ${b.built_at}`;
    }
    const data = await api("/api/cards");
    cards = data.cards;
    catalog = data.catalog;
    tagKeys = data.tag_keys;
    renderCards(data.identity_service_ids);
    $("manage").disabled = false;
    $("reload-catalog").disabled = false;
    await refresh();
    setInterval(refresh, 5000);
  } catch (error) { notice(`Hub indisponible : ${error.message}`, true); }
})();
