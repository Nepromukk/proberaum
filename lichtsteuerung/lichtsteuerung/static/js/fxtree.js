// Ordnerbaum der Effekt-Bibliothek: Hilfsfunktionen und Ziehen mit Maus oder Finger.
// Baum wie in effect-folders.json: Strings = Effekt-IDs, Objekte = Ordner {id, name, items}.

export const isFolder = (n) => n !== null && typeof n === "object";

export function newFolderId() {
  const b = new Uint8Array(4);
  crypto.getRandomValues(b);
  return Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
}

/** Alle Ordner als Liste [{id, path, node}] in Baum-Reihenfolge. skip: Ordner-ID, die samt Inhalt fehlen soll. */
export function folderList(items, skip = null, prefix = "", out = []) {
  for (const it of items) {
    if (!isFolder(it) || it.id === skip) continue;
    const path = prefix ? `${prefix} / ${it.name}` : it.name;
    out.push({ id: it.id, path, node: it });
    folderList(it.items, skip, path, out);
  }
  return out;
}

/** Ordner-ID, in dem der Effekt liegt ("" = oberste Ebene). */
export function folderOf(items, effectId, parent = "") {
  for (const it of items) {
    if (it === effectId) return parent;
    if (isFolder(it)) {
      const r = folderOf(it.items, effectId, it.id);
      if (r !== null) return r;
    }
  }
  return parent === "" ? "" : null;
}

/** Einträge eines Ordners ("" = oberste Ebene) im Baum tree ({items}). */
export function itemsOf(tree, folderId) {
  if (!folderId) return tree.items;
  const f = folderList(tree.items).find((x) => x.id === folderId);
  return f ? f.node.items : null;
}

const keyOf = (n) => (isFolder(n) ? `f:${n.id}` : `e:${n}`);

/** {arr, idx} des Eintrags mit Schlüssel "e:<effekt>" oder "f:<ordner>". */
export function locate(items, key) {
  for (let i = 0; i < items.length; i++) {
    if (keyOf(items[i]) === key) return { arr: items, idx: i };
    if (isFolder(items[i])) {
      const r = locate(items[i].items, key);
      if (r) return r;
    }
  }
  return null;
}

/** Eintrag key an die Stelle drop = {key, pos: before|after|into|into-start} oder {pos: "end"} verschieben. Neuer Baum. */
export function moveNode(tree, key, drop) {
  const t = structuredClone(tree);
  const from = locate(t.items, key);
  if (!from) return t;
  const [node] = from.arr.splice(from.idx, 1);
  if (drop.pos === "end") { t.items.push(node); return t; }
  const at = locate(t.items, drop.key);
  if (!at) { from.arr.splice(from.idx, 0, node); return t; }
  if (drop.pos === "into" || drop.pos === "into-start") {
    const target = at.arr[at.idx].items;
    if (drop.pos === "into") target.push(node); else target.unshift(node);
  } else {
    at.arr.splice(at.idx + (drop.pos === "after" ? 1 : 0), 0, node);
  }
  return t;
}

/** Liegt Schlüssel inner im Ordner outerId (oder ist es der Ordner selbst)? */
function inside(tree, outerId, innerKey) {
  const f = folderList(tree.items).find((x) => x.id === outerId);
  if (!f) return false;
  return innerKey === `f:${outerId}` || !!locate(f.node.items, innerKey);
}

/**
 * Ziehen an den Griffen [data-grip] in container. Zeilen tragen data-key (Effekt oder Ordnerkopf),
 * leere Ordner einen Hinweis mit data-into. onDrop(neuerBaum) nach dem Loslassen.
 */
export function initDrag(container, getTree, onDrop) {
  let drag = null;

  const clearMarks = () => $$q(container, ".drop-before, .drop-after, .drop-into")
    .forEach((el) => el.classList.remove("drop-before", "drop-after", "drop-into"));

  function scroller() {
    const list = container.closest(".fx-list");
    return list && list.scrollHeight > list.clientHeight + 4 ? list : null;
  }

  function target(x, y) {
    const el = document.elementFromPoint(x, y);
    if (!el || !container.contains(el)) {
      const r = container.getBoundingClientRect();
      return y > r.bottom - 4 && x > r.left && x < r.right ? { pos: "end" } : null;
    }
    const hint = el.closest("[data-into]");
    if (hint) return { key: `f:${hint.dataset.into}`, pos: "into", el: hint };
    const row = el.closest("[data-key]");
    if (!row) return container.lastElementChild && y > container.lastElementChild.getBoundingClientRect().bottom ? { pos: "end" } : null;
    const r = row.getBoundingClientRect();
    const rel = (y - r.top) / r.height;
    const key = row.dataset.key;
    if (key.startsWith("f:")) {
      const open = row.parentElement.classList.contains("open");
      const hasKids = !!row.parentElement.querySelector(".fx-folder-body [data-key]");
      if (rel < 0.25) return { key, pos: "before", el: row };
      if (rel > 0.75) return open && hasKids ? { key, pos: "into-start", el: row } : { key, pos: "after", el: row };
      return { key, pos: "into", el: row };
    }
    return { key, pos: rel < 0.5 ? "before" : "after", el: row };
  }

  function valid(t) {
    if (!t || !drag) return false;
    if (t.key === drag.key) return false;
    if (drag.key.startsWith("f:")) {
      const id = drag.key.slice(2);
      // Ordner nicht in sich selbst oder einen eigenen Unterordner
      if (t.key && inside(getTree(), id, t.key)) return false;
    }
    return true;
  }

  function move(e) {
    if (!drag) return;
    const dx = e.clientX - drag.x0, dy = e.clientY - drag.y0;
    if (!drag.started) {
      if (Math.hypot(dx, dy) < 5) return;
      drag.started = true;
      drag.ghost = document.createElement("div");
      drag.ghost.className = "fx-ghost";
      drag.ghost.textContent = drag.label;
      document.body.append(drag.ghost);
      drag.source.classList.add("dragging");
      drag.timer = setInterval(autoScroll, 30);
    }
    e.preventDefault();
    drag.cx = e.clientX; drag.cy = e.clientY;
    drag.ghost.style.transform = `translate(${e.clientX + 12}px, ${e.clientY - 14}px)`;
    clearMarks();
    const t = target(e.clientX, e.clientY);
    drag.drop = valid(t) ? t : null;
    if (drag.drop && drag.drop.el) {
      const cls = { before: "drop-before", after: "drop-after", into: "drop-into", "into-start": "drop-into" }[drag.drop.pos];
      drag.drop.el.classList.add(cls);
    }
  }

  function autoScroll() {
    if (!drag || !drag.started) return;
    const sc = scroller();
    const top = sc ? sc.getBoundingClientRect().top : 0;
    const bottom = sc ? sc.getBoundingClientRect().bottom : window.innerHeight;
    const step = drag.cy < top + 50 ? -12 : drag.cy > bottom - 50 ? 12 : 0;
    if (!step) return;
    if (sc) sc.scrollTop += step; else window.scrollBy(0, step);
  }

  function end(e) {
    if (!drag) return;
    const d = drag;
    drag = null;
    document.removeEventListener("pointermove", move);
    document.removeEventListener("pointerup", end);
    document.removeEventListener("pointercancel", end);
    clearInterval(d.timer);
    clearMarks();
    if (d.ghost) d.ghost.remove();
    d.source.classList.remove("dragging");
    if (!d.started) return;
    // Klick nach dem Ziehen nicht als Öffnen werten
    const swallow = (ev) => { ev.stopPropagation(); ev.preventDefault(); };
    container.addEventListener("click", swallow, { capture: true, once: true });
    setTimeout(() => container.removeEventListener("click", swallow, { capture: true }), 0);
    if (e.type === "pointerup" && d.drop) onDrop(moveNode(getTree(), d.key, d.drop));
  }

  container.addEventListener("pointerdown", (e) => {
    const grip = e.target.closest("[data-grip]");
    if (!grip || e.button > 0) return;
    const source = grip.closest("[data-key]");
    if (!source) return;
    e.preventDefault();
    drag = { key: source.dataset.key, source, label: source.dataset.label || "", x0: e.clientX, y0: e.clientY,
      cx: e.clientX, cy: e.clientY, started: false, drop: null };
    document.addEventListener("pointermove", move, { passive: false });
    document.addEventListener("pointerup", end);
    document.addEventListener("pointercancel", end);
  });
}

function $$q(root, sel) { return Array.from(root.querySelectorAll(sel)); }
