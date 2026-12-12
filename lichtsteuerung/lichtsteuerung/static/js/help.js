// Fenster „Hilfe“: Seiten aus lichtsteuerung/hilfe/*.md (über /api/help), im Editor und in der Live-Ansicht.
// Schalter „Kurz (ADHS)“ | „Ausführlich“, gemerkt pro Browser. „?“ öffnet die Seite zum aktuellen Tab.

import { esc, icon } from "./core.js";

const MODE_KEY = "help.mode";
let pages = null;
let current = null;
let query = "";
let dlg = null;
let contextOf = () => "";

function getMode() {
  try { return localStorage.getItem(MODE_KEY) === "long" ? "long" : "short"; } catch { return "short"; }
}
function setMode(m) {
  try { localStorage.setItem(MODE_KEY, m); } catch { /* dann nur für jetzt */ }
  render();
}

const titleOf = (id) => (pages.find((p) => p.id === id) || {}).title || id;

/** **fett**, `code`, [[seite|Text]] als Sprung zu einer anderen Hilfe-Seite. */
function inline(t) {
  return esc(t)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\[\[([a-z0-9-]+)(?:\|([^\]]+))?\]\]/g, (_, id, text) =>
      `<a href="#" class="help-link" data-help="${id}">${text || esc(titleOf(id))}</a>`);
}

/** Kleiner Markdown-Umsetzer für „Ausführlich“: ##/### Überschriften, Absätze, Listen. */
function blocks(md) {
  const out = [];
  let para = [];
  let list = null;
  const flush = () => {
    if (para.length) out.push(`<p>${inline(para.join(" "))}</p>`);
    para = [];
    if (list) out.push(`<${list.tag}>${list.items.map((i) => `<li>${inline(i)}</li>`).join("")}</${list.tag}>`);
    list = null;
  };
  for (const raw of md.split("\n")) {
    const line = raw.trim();
    let m;
    if (!line) flush();
    else if (line.startsWith("### ")) { flush(); out.push(`<h4>${inline(line.slice(4))}</h4>`); }
    else if (line.startsWith("## ")) { flush(); out.push(`<h3>${inline(line.slice(3))}</h3>`); }
    else if ((m = line.match(/^(-|\d+\.)\s+(.*)$/))) {
      const tag = m[1] === "-" ? "ul" : "ol";
      if (para.length || (list && list.tag !== tag)) flush();
      if (!list) list = { tag, items: [] };
      list.items.push(m[2]);
    } else if (list) list.items[list.items.length - 1] += " " + line;
    else para.push(line);
  }
  flush();
  return out.join("");
}

function shortHtml(p) {
  const s = p.short;
  return `<div class="help-key"><div class="help-label">Das Wichtigste</div><p>${inline(s.key)}</p></div>
    <div class="help-label">So geht's</div>
    <ol class="help-steps">${s.steps.map((st, i) => `<li><span class="help-num mono">${i + 1}</span><span>${inline(st)}</span></li>`).join("")}</ol>
    ${s.facts.length ? `<div class="help-label">Gut zu wissen</div><dl class="help-facts">${s.facts.map((f) =>
      `<div><dt class="mono">${esc(f.key)}</dt><dd>${inline(f.text)}</dd></div>`).join("")}</dl>` : ""}`;
}

const haystack = (p) => [p.title, p.search, p.short.key, ...p.short.steps, ...p.short.facts.map((f) => f.key + " " + f.text), p.long]
  .join(" ").toLowerCase();

function matching() {
  const q = query.trim().toLowerCase();
  return q ? pages.filter((p) => q.split(/\s+/).every((w) => haystack(p).includes(w))) : pages;
}

function navHtml() {
  const list = matching();
  if (!list.length) return `<p class="muted small help-none">Nichts gefunden.</p>`;
  return list.map((p) => `<button type="button" class="help-nav-item${p.id === current ? " active" : ""}" data-help="${p.id}"
    ${p.id === current ? 'aria-current="page"' : ""}>${esc(p.title)}</button>`).join("");
}

function render() {
  if (!dlg || !pages) return;
  const p = pages.find((x) => x.id === current) || pages[0];
  if (!p) { dlg.querySelector(".help-content").innerHTML = `<p class="muted">Keine Hilfe-Seiten gefunden.</p>`; return; }
  current = p.id;
  const mode = getMode();
  dlg.querySelector(".help-nav-list").innerHTML = navHtml();
  dlg.querySelectorAll(".help-mode button").forEach((b) => {
    const on = b.dataset.mode === mode;
    b.classList.toggle("active", on);
    b.setAttribute("aria-pressed", on);
  });
  dlg.querySelector(".help-page-title").textContent = p.title;
  const body = dlg.querySelector(".help-body");
  body.innerHTML = mode === "short" ? shortHtml(p) : blocks(p.long);
  body.classList.toggle("help-long", mode === "long");
  body.scrollTop = 0;
}

function build() {
  dlg = document.createElement("dialog");
  dlg.className = "help-dialog";
  dlg.id = "helpDialog";
  dlg.setAttribute("aria-labelledby", "helpTitle");
  dlg.innerHTML = `
    <div class="help-head">
      <h3 id="helpTitle">${icon("circle-help")}Hilfe</h3>
      <button type="button" class="btn icon help-close" aria-label="Hilfe schließen" title="Schließen (Esc)">${icon("x")}</button>
    </div>
    <div class="help-grid">
      <nav class="help-nav" aria-label="Hilfe-Seiten">
        <input type="search" class="help-search" placeholder="Hilfe durchsuchen …" aria-label="Hilfe durchsuchen">
        <div class="help-nav-list"></div>
      </nav>
      <article class="help-content">
        <div class="help-top">
          <h2 class="help-page-title"></h2>
          <div class="seg help-mode" role="group" aria-label="Darstellung">
            <button type="button" class="btn small" data-mode="short" title="Das Wichtigste, 5 Schritte, Fakten">Kurz (ADHS)</button>
            <button type="button" class="btn small" data-mode="long" title="Mit Erklärungen">Ausführlich</button>
          </div>
        </div>
        <div class="help-body"></div>
      </article>
    </div>`;
  document.body.appendChild(dlg);
  dlg.querySelector(".help-close").addEventListener("click", () => dlg.close());
  dlg.addEventListener("click", (e) => {
    if (e.target === dlg) { dlg.close(); return; }   // Klick neben das Fenster
    const link = e.target.closest("[data-help]");
    if (link) { e.preventDefault(); current = link.dataset.help; render(); return; }
    const m = e.target.closest(".help-mode [data-mode]");
    if (m) setMode(m.dataset.mode);
  });
  dlg.querySelector(".help-search").addEventListener("input", (e) => {
    query = e.target.value;
    const hits = matching();
    if (hits.length && !hits.some((p) => p.id === current)) current = hits[0].id;
    render();
  });
}

/** Seite zum Tab (bzw. „live“) suchen, sonst die erste. */
function pageFor(ctx) {
  const hit = pages.find((p) => p.tabs.includes(ctx));
  return (hit || pages[0] || {}).id;
}

export async function openHelp(target) {
  if (!dlg) build();
  if (!pages) {
    try {
      const r = await fetch("/api/help", { cache: "no-store" });
      pages = (await r.json()).pages || [];
    } catch {
      pages = null;
      dlg.querySelector(".help-content").innerHTML = `<p class="muted">Hilfe konnte nicht geladen werden. Läuft das Programm?</p>`;
      if (!dlg.open) dlg.showModal();
      return;
    }
  }
  current = pages.some((p) => p.id === target) ? target : pageFor(target ?? contextOf());
  query = "";
  dlg.querySelector(".help-search").value = "";
  render();
  if (!dlg.open) dlg.showModal();
}

/** context(): Tab, für den „?“ die passende Seite öffnet (Editor: Tab-Name, Live-Ansicht: „live“). */
export function initHelp(context) {
  contextOf = context;
  document.querySelectorAll("[data-help-open]").forEach((b) => b.addEventListener("click", (e) => { e.preventDefault(); openHelp(); }));
  document.addEventListener("keydown", (e) => {
    const t = document.activeElement;
    const typing = t && (["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName) || t.isContentEditable);
    if (e.key === "F1" || (e.key === "?" && !typing && !e.ctrlKey && !e.metaKey && !e.altKey)) {
      if (document.querySelector("dialog[open]:not(#helpDialog)")) return;
      e.preventDefault();
      openHelp();
    }
  });
}
