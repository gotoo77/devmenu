"use strict";

const $ = (id) => document.getElementById(id);
const labels = {active: "Actif", stopped: "Arrêté", transitioning: "En transition", unavailable: "Indisponible", error: "Erreur", unknown: "Non observé"};
let token = "", cards = [], catalog = [], polling = false;
const views = new Map(), pending = new Set();

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

async function api(path, method = "GET", body) {
  const headers = {};
  if (method !== "GET") Object.assign(headers, {"Content-Type": "application/json", "X-CSRF-Token": token});
  const response = await fetch(path, {method, headers, body: body === undefined ? undefined : JSON.stringify(body), cache: "no-store", signal: AbortSignal.timeout(75000)});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Erreur HTTP ${response.status}`);
  return data;
}

function notice(text, error = false) {
  $("notice").textContent = text;
  $("notice").className = error ? "notice-error" : "";
}

function showState(id, state) {
  const view = views.get(id);
  if (!view) return;
  view.process.textContent = labels[state.process] || "Non observé";
  view.process.dataset.state = state.process;
  view.http.textContent = state.http === null ? "Non observé" : state.http ? "Répond (2xx/3xx)" : "Ne répond pas en 2xx/3xx";
  view.http.dataset.state = state.http === null ? "unknown" : state.http ? "active" : "unavailable";
  view.overall.textContent = labels[state.state] || "Non observé";
  view.overall.dataset.state = state.state;
  const busy = pending.has(id) || state.state === "transitioning";
  view.buttons.forEach((button) => { button.disabled = busy; });
  if (!pending.has(id) && state.error) {
    view.feedback.textContent = state.error;
    view.feedback.className = "feedback error";
  }
}

async function control(id, action) {
  if (pending.has(id)) return;
  pending.add(id);
  const view = views.get(id);
  view.buttons.forEach((button) => { button.disabled = true; });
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
    view.buttons.forEach((button) => { button.disabled = false; });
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

function renderCards() {
  views.clear();
  $("cards").replaceChildren();
  $("empty").hidden = cards.length > 0;
  $("summary").textContent = `${cards.length} application${cards.length > 1 ? "s" : ""} · contrôles locaux`;
  for (const card of cards) {
    const service = catalog.find((item) => item.service_id === card.service_id);
    const element = node("article", "card");
    const top = node("div", "card-top"), title = node("div");
    title.append(node("p", "category", card.category), node("h3", "", card.name));
    top.append(node("span", "icon", card.icon), title);
    const url = node("a", "url", service.url);
    Object.assign(url, {href: service.url, target: "_blank", rel: "noopener noreferrer"});
    const evidence = node("div", "evidence"), fields = {};
    for (const [key, label] of [["overall", "État"], ["process", "Processus géré"], ["http", "Disponibilité HTTP"]]) {
      const line = node("p"), value = node("span", "badge", "Non observé");
      line.append(node("span", "", label), value);
      fields[key] = value;
      evidence.append(line);
    }
    const actions = node("div", "actions"), buttons = [];
    for (const [action, label] of [["start", "Démarrer"], ["stop", "Arrêter"], ["restart", "Redémarrer"]]) {
      const button = node("button", "", label);
      button.type = "button";
      button.addEventListener("click", () => control(card.service_id, action));
      buttons.push(button);
      actions.append(button);
    }
    const logButton = node("button", "", "Logs"), open = node("a", "open", "Ouvrir ↗");
    logButton.type = "button";
    logButton.addEventListener("click", () => logs(card.service_id, card.name));
    Object.assign(open, {href: service.url, target: "_blank", rel: "noopener noreferrer"});
    actions.append(logButton, open);
    const feedback = node("p", "feedback", "En attente de la première observation…");
    feedback.setAttribute("role", "status");
    element.append(top, node("p", "description", card.description), url, evidence, actions, feedback);
    $("cards").append(element);
    views.set(card.service_id, {...fields, feedback, buttons});
  }
}

async function refresh() {
  if (polling) return;
  polling = true;
  try {
    await Promise.all(cards.map(async (card) => {
      try {
        const state = await api(`/api/services/${card.service_id}/status`);
        showState(card.service_id, state);
        const view = views.get(card.service_id);
        if (view && !pending.has(card.service_id) && !state.error) {
          view.feedback.textContent = `Dernière observation : ${new Date().toLocaleTimeString("fr-FR")}`;
          view.feedback.className = "feedback";
        }
      } catch (error) {
        showState(card.service_id, {state: "error", process: "unknown", http: null, error: error.message});
      }
    }));
  } finally { polling = false; }
}

function manageCards() {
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
    checkbox.addEventListener("change", () => fields.querySelectorAll("input,textarea").forEach((input) => { input.required = checkbox.checked; }));
    editor.append(heading, fields);
    $("card-editors").append(editor);
  }
  $("manage-dialog").showModal();
}

$("cards-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (pending.size) { $("save-error").textContent = "Attendez la fin des opérations en cours."; return; }
  const selected = [];
  for (const editor of $("card-editors").children) {
    if (!editor.querySelector("input[type=checkbox]").checked) continue;
    const card = {service_id: editor.dataset.id};
    editor.querySelectorAll("[name]").forEach((input) => { card[input.name] = input.name === "order" ? Number(input.value) : input.value; });
    selected.push(card);
  }
  $("save-cards").disabled = true;
  try {
    const data = await api("/api/cards", "PUT", {schema_version: 1, cards: selected});
    cards = data.cards;
    catalog = data.catalog;
    renderCards();
    $("manage-dialog").close();
    notice("Cartes enregistrées.");
    await refresh();
  } catch (error) { $("save-error").textContent = error.message; }
  finally { $("save-cards").disabled = false; }
});

$("close-logs").addEventListener("click", () => $("logs-dialog").close());
$("close-manage").addEventListener("click", () => $("manage-dialog").close());
$("manage").addEventListener("click", manageCards);
$("refresh").addEventListener("click", refresh);
$("manage").disabled = true;

(async () => {
  try {
    const session = await api("/api/session");
    token = session.csrf_token;
    const data = await api("/api/cards");
    cards = data.cards;
    catalog = data.catalog;
    renderCards();
    $("manage").disabled = false;
    await refresh();
    setInterval(refresh, 5000);
  } catch (error) { notice(`Hub indisponible : ${error.message}`, true); }
})();
