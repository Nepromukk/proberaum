// Kopfzeile: Auswahlliste der Bereiche (Tablet, Handy), Status links und das Menü ⋯. Immer nur eins davon offen.
// Was in der Kopfzeile steht und was die Knöpfe tun, regelt main.js.

import { $, $$ } from "./core.js";

let nav, pick, menus;

const isOpen = () => nav.classList.contains("open") || menus.some((m) => m.open);

function openNav(open) {
  nav.classList.toggle("open", open);
  pick.setAttribute("aria-expanded", String(open));
}

function closeAll(except) {
  if (except !== nav) openNav(false);
  for (const m of menus) if (m !== except) m.open = false;
}

/** Offener Tab: Name in die Auswahlliste, Markierung für Vorleseprogramme */
export function markTab(name) {
  for (const b of $$("[data-tab]")) {
    const on = b.dataset.tab === name;
    b.classList.toggle("active", on);
    if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  }
  $("#tabPickLabel").textContent = $(`[data-tab="${name}"] .lbl`).textContent;
}

export function initTopbar() {
  nav = $("#tabNav");
  pick = $("#tabPick");
  menus = [$("#topStatus"), $("#topMore")];
  pick.addEventListener("click", () => { const open = !nav.classList.contains("open"); closeAll(); openNav(open); });
  nav.addEventListener("click", (e) => { if (e.target.closest("[data-tab], a")) openNav(false); });
  for (const m of menus) m.addEventListener("toggle", () => { if (m.open) closeAll(m); });
  // Vor der eigentlichen Aktion zu: Ein Fenster, das sie öffnet, gibt den Fokus danach an ⋯ zurück
  const more = $("#topMore");
  more.addEventListener("click", (e) => {
    if (!more.open || !e.target.closest(".menu-pop button:not([data-stay])")) return;
    more.open = false;
    $("summary", more).focus();
  }, true);
  document.addEventListener("click", (e) => {
    if (!isOpen()) return;
    const inside = [nav.parentElement, ...menus].find((x) => x.contains(e.target));
    closeAll(inside === nav.parentElement ? nav : inside);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !isOpen()) return;
    const back = nav.classList.contains("open") ? pick : $("summary", menus.find((m) => m.open));
    closeAll();
    back.focus();
  });
}
