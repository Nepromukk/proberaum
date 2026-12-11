// Fenster „Neuigkeiten“ (CHANGELOG.md): nach einem Update einmal pro Browser, sonst über den Knopf oben rechts.
// Gemerkt wird pro Punkt ein kurzer Fingerabdruck. Neue oder geänderte Punkte gelten als neu.

import { $, api, esc } from "./core.js";

const KEY = "news.seen";
let entries = [];

function hash(s) {   // FNV-1a, reicht zum Wiedererkennen
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193); }
  return (h >>> 0).toString(36);
}
const keyOf = (entry, item) => hash(`${entry.date}|${item}`);
const allKeys = () => entries.flatMap((e) => e.groups.flatMap((g) => g.items.map((it) => keyOf(e, it))));

/** null = noch nie geöffnet, undefined = Speicher nicht nutzbar (dann nicht von selbst öffnen). */
function loadSeen() {
  try {
    const v = JSON.parse(localStorage.getItem(KEY));
    return Array.isArray(v) ? new Set(v) : null;
  } catch { return undefined; }
}
function saveSeen() {
  try { localStorage.setItem(KEY, JSON.stringify(allKeys())); } catch { /* dann eben beim nächsten Mal wieder */ }
}

const inline = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "<code>$1</code>");

function entryHtml(e, open, fresh) {
  const groups = e.groups.map((g) => `<section>${g.name ? `<h4>${esc(g.name)}</h4>` : ""}<ul>${g.items.map((it) =>
    `<li>${inline(it)}${fresh && fresh.has(keyOf(e, it)) ? ` <span class="badge ok">neu</span>` : ""}</li>`).join("")}</ul></section>`).join("");
  return `<details class="news-entry" ${open ? "open" : ""}>
    <summary><span class="news-date">${esc(e.date)}</span>${e.title ? `<span class="news-title">${esc(e.title)}</span>` : ""}${e.version ? `<span class="news-version mono">v${esc(e.version)}</span>` : ""}</summary>
    ${e.intro ? `<p class="muted">${inline(e.intro)}</p>` : ""}<div class="news-groups">${groups}</div></details>`;
}

/** Neue Punkte über alle Updates hinweg, nach Bereich zusammengefasst. */
function freshHtml(fresh) {
  const byGroup = new Map();
  for (const e of entries) for (const g of e.groups) for (const it of g.items) {
    if (!fresh.has(keyOf(e, it))) continue;
    if (!byGroup.has(g.name)) byGroup.set(g.name, []);
    byGroup.get(g.name).push(it);
  }
  return `<div class="news-fresh"><h4 class="news-fresh-title">Neu seit dem letzten Mal</h4><div class="news-groups">${[...byGroup].map(([name, items]) =>
    `<section>${name ? `<h4>${esc(name)}</h4>` : ""}<ul>${items.map((it) => `<li>${inline(it)}</li>`).join("")}</ul></section>`).join("")}</div></div>`;
}

function open(seen) {
  const fresh = seen ? new Set(allKeys().filter((k) => !seen.has(k))) : null;
  const parts = [];
  if (!seen) {
    parts.push(`<p class="muted">Hier steht ab jetzt nach jedem Update, was neu ist. Unten die ganze Geschichte bisher, neueste zuerst.</p>`);
    parts.push(entries.map((e, i) => entryHtml(e, i === 0, null)).join(""));
  } else if (fresh.size) {
    parts.push(freshHtml(fresh));
    parts.push(`<h4 class="news-history-title">Ganze Geschichte</h4>`);
    parts.push(entries.map((e) => entryHtml(e, false, fresh)).join(""));
  } else {
    parts.push(entries.map((e, i) => entryHtml(e, i === 0, null)).join(""));
  }
  $("#newsBody").innerHTML = parts.join("");
  const dlg = $("#newsDialog");
  if (!dlg.open) dlg.showModal();
  $("#newsBody").scrollTop = 0;
}

export async function initNews() {
  $("#newsDialog").addEventListener("close", saveSeen);
  $("#newsBtn").addEventListener("click", async () => {
    if (!entries.length) await load();
    if (entries.length) open(loadSeen() || new Set(allKeys()));
  });
  await load();
  if (!entries.length) return;
  const seen = loadSeen();
  if (seen === undefined) return;
  if (seen === null || allKeys().some((k) => !seen.has(k))) open(seen);
}

async function load() {
  try { entries = (await api("GET", "/api/changelog")).entries || []; } catch { entries = []; }
}
