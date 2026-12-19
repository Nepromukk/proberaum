// Mehrfach-Import: mehrere Dateien (JSON, Text mit JSON, ZIP) auswählen oder ins Fenster ziehen.
// Der Server erkennt die Art (Effekt, Playlist, Szene, Band-Profil). Erst prüfen, bei gleichem Namen
// fragen (Kopie mit Nummer, ersetzen, überspringen), dann speichern und eine Übersicht zeigen.
import { $, $$, emit, openForm, toast } from "./core.js";

const OK = /\.(json|zip|txt|md)$/i;
const STATUS = { new: "neu", replaced: "ersetzt", skipped: "übersprungen", failed: "nicht übernommen" };

async function send(url, files, choices) {
  const fd = new FormData();
  for (const f of files) fd.append("files", f, f.name);
  if (choices) fd.append("choices", JSON.stringify(choices));
  const r = await fetch(url, { method: "POST", body: fd });
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && data.pin) emit("pin-required");
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}

const label = (it) => it.kind ? `${it.kind_label} „${it.name}“${it.presets ? ` mit ${plural(it.presets, "Preset", "Presets")}` : ""}` : it.file;
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

export async function importFiles(list) {
  const files = [...list].filter((f) => OK.test(f.name));
  if (!files.length) return toast("Keine passenden Dateien: .json, .zip oder .txt", true);
  let items;
  try { items = (await send("/api/import/check", files)).items; } catch (e) { return toast(e.message, true); }
  const good = items.filter((it) => !it.error);
  const fields = [{ type: "info", value: `${plural(files.length, "Datei", "Dateien")} gelesen, `
    + `${plural(good.length, "Eintrag", "Einträge")} gefunden${items.length > good.length ? `, ${items.length - good.length} mit Fehler` : ""}.` }];
  for (const it of items) {
    if (it.error) {
      fields.push({ type: "info", tone: "bad", value: `${label(it)}: ${it.error}` });
    } else if (it.conflict) {
      fields.push({ type: "select", name: `c${it.n}`, value: "copy",
        label: `${label(it)} gibt es schon`,
        options: [["copy", "Als Kopie (Name mit Nummer)"], ["replace", "Vorhandenen ersetzen"], ["skip", "Überspringen"]] });
    } else {
      fields.push({ type: "info", tone: it.warnings.length ? "warn" : "ok",
        value: label(it) + (it.warnings.length ? ` (${plural(it.warnings.length, "Hinweis", "Hinweise")}: ${it.warnings.join("; ")})` : "") });
    }
  }
  openForm("Importieren", fields, async (values) => {
    if (!good.length) return;
    const choices = {};
    for (const [k, v] of Object.entries(values)) if (k.startsWith("c")) choices[k.slice(1)] = v;
    const res = await send("/api/import", files, choices);
    emit("import-done", res);
    setTimeout(() => summary(res), 0);   // erst nach dem Schließen dieses Fensters öffnen
  }, { okLabel: good.length ? `${plural(good.length, "Eintrag", "Einträge")} importieren` : "Schließen" });
}

function summary(res) {
  const count = {};
  for (const r of res.results) count[r.status] = (count[r.status] || 0) + 1;
  const head = Object.entries(STATUS).filter(([k]) => count[k]).map(([k, v]) => `${count[k]} ${v}`).join(", ");
  const fields = [{ type: "info", value: head + (res.folder ? `. Neue Effekte liegen im Ordner „${res.folder}“.` : ".") }];
  for (const r of res.results) {
    const renamed = r.status === "new" && r.saved_name && r.saved_name !== r.name ? ` als „${r.saved_name}“` : "";
    const tone = { new: "ok", replaced: "ok", skipped: "", failed: "bad" }[r.status];
    fields.push({ type: "info", tone, value: `${label(r)}: ${STATUS[r.status]}${renamed}${r.error ? ` (${r.error})` : ""}` });
  }
  openForm("Import fertig", fields, () => {}, { okLabel: "OK" });
}

export function initImport() {
  const input = $("#importFiles");
  $$("[data-import]").forEach((b) => b.addEventListener("click", () => input.click()));
  input.addEventListener("change", () => { if (input.files.length) importFiles(input.files); input.value = ""; });
  // Dateien irgendwo ins Fenster ziehen
  const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
  let depth = 0;
  document.addEventListener("dragenter", (e) => { if (hasFiles(e)) { depth++; document.body.classList.add("drop-import"); } });
  document.addEventListener("dragleave", (e) => {
    if (hasFiles(e) && --depth <= 0) { depth = 0; document.body.classList.remove("drop-import"); }
  });
  document.addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
  document.addEventListener("drop", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    depth = 0;
    document.body.classList.remove("drop-import");
    importFiles(e.dataTransfer.files);
  });
}
