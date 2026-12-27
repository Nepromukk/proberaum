// Tab „Meldungen“: Protokoll aller Fehler und Hinweise (messages.py), neueste zuerst.
// Der Zähler am Tab zeigt, was dieser Browser noch nicht gesehen hat. Dass es Neues gibt, steht im Live-Status
// (nur eine Zahl), die Liste selbst wird erst dann geholt.

import { $, $$, api, esc, icon, on, toast } from "./core.js";

const SEEN = "messages.seen";
const LEVELS = { error: ["Fehler", "x"], warn: ["Hinweis", "triangle-alert"] };
const POLL_MS = 1000;    // höchstens so oft nachladen, auch wenn ein Fehler ständig wiederkommt

let items = [];
let known = null;        // Stand (seq), der zuletzt vom Server geholt wurde
let seen = 0;            // bis hier hat dieser Browser alles gesehen
let freshFrom = 0;       // alles darüber trägt in der offenen Liste „neu“
let filter = "";
let isOpen = false;
let loading = false;
let html = "";

const visible = () => isOpen && !document.hidden;
const shown = () => items.filter((m) => !filter || m.level === filter);

function saveSeen(seq) {
  seen = seq;
  try { localStorage.setItem(SEEN, String(seq)); } catch { /* dann zählt der Tab nach dem Neuladen nochmal */ }
}

async function refresh() {
  if (loading) return;
  loading = true;
  try {
    const r = await api("GET", `/api/messages?after=${isOpen ? 0 : seen}`);
    known = r.seq;
    if (seen > r.seq) saveSeen(0);   // Protokoll wurde gelöscht und zählt von vorn
    if (isOpen) {
      items = r.items;
      if (visible()) saveSeen(r.seq);
      render();
    }
    count(r.items.filter((m) => m.seq > seen));
  } catch { known = null; /* Verbindung weg: mit dem nächsten Live-Status nochmal */ }
  finally { setTimeout(() => { loading = false; }, POLL_MS); }
}

function count(fresh) {
  const bad = fresh.some((m) => m.level === "error");
  for (const el of [$("#msgCount"), $("#msgCountPick")]) {   // am Reiter und an der Auswahlliste (Tablet, Handy)
    el.hidden = !fresh.length;
    el.textContent = fresh.length > 99 ? "99+" : String(fresh.length);
    el.classList.toggle("bad", bad);
    el.classList.toggle("warn", !bad);
  }
  const btn = $('button[data-tab="meldungen"]');
  btn.title = fresh.length ? `Meldungen: ${fresh.length} neue` : "Meldungen: alle Fehler und Hinweise zum Nachlesen";
}

// ---------- Liste ----------

const clock = (t) => new Date(t * 1000).toLocaleTimeString("de-DE");
function day(t) {
  const d = new Date(t * 1000), today = new Date();
  const name = d.toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long" });
  const ago = Math.round((new Date(today).setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86400000);
  return ago === 0 ? `Heute, ${name}` : ago === 1 ? `Gestern, ${name}` : name;
}

function row(m) {
  const [label, ic] = LEVELS[m.level] || LEVELS.error;
  return `<li class="msg ${m.level === "warn" ? "warn" : "bad"}">
    <time class="mono" datetime="${new Date(m.last * 1000).toISOString()}">${clock(m.last)}</time>
    <span class="msg-level">${icon(ic)}${label}</span>
    <div class="msg-body">
      <p class="msg-text">${esc(m.text)}${m.seq > freshFrom ? ` <span class="badge ok">neu</span>` : ""}${m.count > 1
        ? ` <span class="badge" title="zuerst um ${clock(m.first)}">${m.count}×</span>` : ""}</p>
      ${m.details.length ? `<ul>${m.details.map((d) => `<li>${esc(d)}</li>`).join("")}</ul>` : ""}
      ${m.trace ? `<details data-id="${m.id}"><summary>Technische Details</summary><pre class="mono">${esc(m.trace)}</pre></details>` : ""}
      <span class="msg-src">${esc(m.source)}</span>
    </div>
    <button class="btn small icon" data-copy="${m.id}" title="Diese Meldung kopieren" aria-label="Diese Meldung kopieren">${icon("copy")}</button>
  </li>`;
}

function render() {
  const n = { "": items.length, error: 0, warn: 0 };
  for (const m of items) n[m.level] = (n[m.level] || 0) + 1;
  for (const b of $$("[data-msg-level]")) {
    const level = b.dataset.msgLevel;
    b.classList.toggle("active", level === filter);
    b.setAttribute("aria-pressed", String(level === filter));
    b.textContent = `${{ "": "Alle", error: "Fehler", warn: "Hinweise" }[level]} ${n[level]}`;
  }
  const list = shown();
  $("#msgCopy").disabled = !list.length;
  $("#msgClear").disabled = !items.length;
  let last = "";
  const next = list.length ? list.map((m) => {
    const d = day(m.last);
    const head = d !== last ? `${last ? "</ol>" : ""}<h3 class="msg-day">${esc(d)}</h3><ol>` : "";
    last = d;
    return head + row(m);
  }).join("") + "</ol>" : `<p class="muted">${items.length ? "Nichts in dieser Auswahl." : "Keine Meldungen. Fehler und Hinweise, "
    + "die sonst nur kurz unten erscheinen, stehen ab jetzt hier, auch noch nach einem Neustart."}</p>`;
  if (next === html) return;
  html = next;
  const open = new Set($$("#msgList details[open]").map((d) => d.dataset.id));   // Aufgeklapptes bleibt offen
  $("#msgList").innerHTML = next;
  for (const d of $$("#msgList details")) d.open = open.has(d.dataset.id);
}

// ---------- Kopieren und Leeren ----------

const asText = (m) => [`${new Date(m.last * 1000).toLocaleString("de-DE")} · ${(LEVELS[m.level] || LEVELS.error)[0]} · ${m.source}${m.count > 1 ? ` · ${m.count}×` : ""}`,
  m.text, ...m.details.map((d) => `- ${d}`), m.trace.trim()].filter(Boolean).join("\n");

async function copy(list) {
  const text = [`Lichtsteuerung ${$("#appVersion").textContent}`.trim(), ...list.map(asText)].join("\n\n");
  let ok = false;
  if (navigator.clipboard && window.isSecureContext) {
    try { await navigator.clipboard.writeText(text); ok = true; } catch { ok = false; }
  }
  if (!ok) {   // über http im lokalen Netz (z. B. Tablet)
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.className = "msg-clip";
    document.body.append(ta);
    ta.select();
    ok = document.execCommand("copy");
    ta.remove();
  }
  toast(ok ? `${list.length === 1 ? "Meldung" : `${list.length} Meldungen`} kopiert` : "Kopieren ging nicht, bitte von Hand markieren", !ok);
}

async function clear() {
  if (!confirm("Alle Meldungen löschen?")) return;
  try { await api("DELETE", "/api/messages"); items = []; render(); }
  catch (e) { toast(e.message, true); }
}

export function initMessages() {
  try { seen = +localStorage.getItem(SEEN) || 0; } catch { /* privater Modus o. Ä. */ }
  $("#msgCopy").addEventListener("click", () => copy(shown()));
  $("#msgClear").addEventListener("click", clear);
  $("#msgFilter").addEventListener("click", (e) => {
    const b = e.target.closest("[data-msg-level]");
    if (b) { filter = b.dataset.msgLevel; render(); }
  });
  $("#msgList").addEventListener("click", (e) => {
    const b = e.target.closest("[data-copy]");
    if (b) copy(items.filter((m) => m.id === +b.dataset.copy));
  });
  const tab = (name) => {
    const was = isOpen;
    isOpen = name === "meldungen";
    if (!isOpen || was) return;
    freshFrom = seen;
    loading = false;   // beim Öffnen sofort, nicht erst nach der Pause
    refresh();
  };
  on("tab", tab);
  tab(location.hash.slice(1));   // Seite direkt auf diesem Tab geöffnet
  document.addEventListener("visibilitychange", () => { if (visible()) refresh(); });
  on("live", (l) => { if (l && l.messages !== undefined && l.messages !== known) refresh(); });
}
