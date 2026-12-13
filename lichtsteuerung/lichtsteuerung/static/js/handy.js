// Handy verbinden: QR-Code mit der fertigen Adresse, zuletzt verbundene Geräte, Prüfung der Windows-Firewall
import { $, api, esc, openForm } from "./core.js";
import qrcode from "./qrcode.mjs";

function qrSvg(text) {
  const qr = qrcode(0, "M");
  qr.addData(text);
  qr.make();
  return qr.createSvgTag({ cellSize: 6, margin: 2, scalable: true, alt: "QR-Code: " + text });
}

const ago = (s) => s < 60 ? "gerade eben" : s < 3600 ? `vor ${Math.round(s / 60)} min` : "vor über einer Stunde";

function renderSeen(seen) {
  if (!seen.length) return `<p class="muted small">Noch kein Handy war in den letzten 15 Minuten verbunden.</p>`;
  return `<ul class="handy-seen">${seen.map((d) => `<li><span class="led ok" aria-hidden="true"></span>${esc(d.ip)} · ${ago(d.ago_s)}</li>`).join("")}</ul>`;
}

function renderFirewall(fw) {
  if (!fw) return "";
  if (!fw.supported) return `<p class="muted small">${esc(fw.note)}</p>`;
  if (fw.ok === null) return `<p class="handy-warn">${esc(fw.note)}</p>`;
  if (fw.ok) return `<p class="handy-ok"><span class="led ok" aria-hidden="true"></span>Firewall in Ordnung: Python ist im Netz „${esc(fw.categories.map((c) => ({ Private: "privat", Public: "öffentlich" })[c] || c).join(", "))}“ freigegeben.</p>
    <p class="small muted">Klappt es trotzdem nicht? <button type="button" class="btn small" id="handyRepair">Firewall trotzdem reparieren …</button></p>`;
  return `<div class="handy-warn"><b>Das blockiert gerade:</b><ol>${fw.problems.map((p) => `<li>${esc(p)}</li>`).join("")}</ol>
    <button type="button" class="btn small" id="handyRepair">Firewall reparieren …</button></div>`;
}

function renderRepair(r) {
  if (!r.supported) return `<p class="muted small">${esc(r.note)}</p>`;
  const steps = r.steps.length ? `<ul>${r.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>` : "";
  const head = r.ok ? `<p class="handy-ok"><span class="led ok" aria-hidden="true"></span>Firewall repariert.</p>`
    : `<p class="handy-warn">${esc(r.error || "Reparatur hat nicht geklappt.")}</p>`;
  return head + steps + (r.note ? `<p class="handy-warn">${esc(r.note)}</p>` : "") + (r.after ? renderFirewall(r.after) : "");
}

function askRepair(fw) {
  const isPublic = (fw.categories || []).includes("Public");
  openForm("Firewall reparieren", [
    { type: "info", value: "Windows fragt gleich am Rechner nach Adminrechten: dort auf „Ja“ klicken. Danach: Sperr-Regeln für das Python dieses Programms aus, eigene Freigaben (Python und Port) an, „Alle eingehenden Verbindungen blocken“ aus." },
    { name: "private", type: "checkbox", value: isPublic, label: "WLAN in Windows auf „Privat“ stellen (empfohlen, wenn es dein eigenes Netz ist)" },
    { name: "public", type: "checkbox", value: false, label: "Auch in öffentlichen Netzen erlauben (nur nötig, wenn das WLAN „Öffentlich“ bleiben soll)" },
  ], async (v) => {
    $("#handyFw").innerHTML = `<p class="muted">Warte auf die Adminabfrage am Rechner …</p>`;
    const r = await api("POST", "/api/handy/firewall", { private: !!v.private, public: !!v.public });
    if (r.after) lastFw = r.after;
    $("#handyFw").innerHTML = renderRepair(r);
  }, { okLabel: "Reparieren" });
}

let lastFw = null;

async function load(firewall = false) {
  const body = $("#handyBody");
  try {
    const h = await api("GET", "/api/handy" + (firewall ? "?firewall=1" : ""));
    body.innerHTML = h.url
      ? `<div class="handy-qr">${qrSvg(h.url)}</div>
         <p class="handy-url"><code>${esc(h.url)}</code></p>
         <ol class="handy-steps">
           <li>Handy ins selbe WLAN wie dieser Rechner (nicht mobile Daten).</li>
           <li>Kamera auf den Code halten und den Link öffnen.</li>
           <li>Dort „Zum Home-Bildschirm“ wählen, dann startet es wie eine App.</li>
         </ol>
         <h4>Zuletzt verbunden</h4>${renderSeen(h.seen)}
         <div id="handyFw">${renderFirewall(h.firewall)}</div>`
      : `<p class="handy-warn">Dieser Rechner hat gerade keine Netzwerk-Adresse. WLAN oder Kabel prüfen.</p>`;
    lastFw = h.firewall || null;
  } catch (e) {
    body.innerHTML = `<p class="handy-warn">${esc(e.message)}</p>`;
  }
}

export function initHandy() {
  const dlg = $("#handyDialog");
  $("#handyBtn").addEventListener("click", () => {
    $("#handyBody").innerHTML = `<p class="muted">Lade …</p>`;
    dlg.showModal();
    load(false);
  });
  $("#handyBody").addEventListener("click", (e) => {
    if (e.target.closest("#handyRepair") && lastFw) askRepair(lastFw);
  });
  $("#handyCheck").addEventListener("click", async (e) => {
    e.preventDefault();
    const b = e.currentTarget;
    b.disabled = true;
    b.textContent = "Prüfe …";
    await load(true);
    b.disabled = false;
    b.textContent = "Firewall prüfen";
  });
}
