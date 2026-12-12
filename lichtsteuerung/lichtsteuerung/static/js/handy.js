// Handy verbinden: QR-Code mit der fertigen Adresse, zuletzt verbundene Geräte, Prüfung der Windows-Firewall
import { $, api, esc } from "./core.js";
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
  if (fw.ok) return `<p class="handy-ok"><span class="led ok" aria-hidden="true"></span>Firewall in Ordnung: Python ist im Netz „${esc(fw.categories.map((c) => ({ Private: "privat", Public: "öffentlich" })[c] || c).join(", "))}“ freigegeben.</p>`;
  return `<div class="handy-warn"><b>Das blockiert gerade:</b><ol>${fw.problems.map((p) => `<li>${esc(p)}</li>`).join("")}</ol></div>`;
}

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
