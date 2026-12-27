//! Die Party-Datei: was die Lichtsteuerung mit „Für Party packen“ schreibt (dort: party.py).
//! Hier wird nur gelesen. Fehlt etwas oder passt es nicht, gibt es beim Start eine klare Meldung statt später
//! eine Überraschung.

use serde::Deserialize;
use serde_json::{Map, Value};
use std::path::Path;

pub const FORMAT: u32 = 1;

#[derive(Deserialize)]
pub struct Party {
    pub program: String,
    pub created: String,
    pub fps: f64,
    pub gamma: f64,
    pub ma_per_channel: f64,
    pub idle_ma_per_led: f64,
    pub bands: Vec<String>,
    pub units: Vec<Unit>,
    pub controllers: Vec<Controller>,
    pub psus: Vec<Psu>,
    pub chain: Vec<ChainItem>,
    pub perimeter: f64,
    pub effects: Vec<Effect>,
}

/// Was gerechnet wird: ein Gerät oder ein Segment.
#[derive(Deserialize)]
pub struct Unit {
    pub id: String,
    pub name: String,
    pub enabled: bool,
    pub kind: String,
    pub seed: i64,
    /// Stelle jedes Pixels entlang des Geräts, 0..1
    pub u: Vec<f32>,
    pub length: f64,
    pub cap: f64,
    pub gain: [f64; 3],
    pub first: [f64; 3],
    pub last: [f64; 3],
    pub position: [f64; 3],
    /// An einer Wand: (Meter an den Wänden entlang im Uhrzeigersinn, Höhe mit Minus)
    pub wall: Option<[f64; 2]>,
    pub placed: bool,
}

/// Wohin gesendet wird: ein WLED-Gerät mit einem oder mehreren Teilen.
#[derive(Deserialize)]
pub struct Controller {
    pub name: String,
    pub host: String,
    pub port: u16,
    pub leds: usize,
    pub enabled: bool,
    pub limit_ma: f64,
    pub psu: Option<String>,
    pub parts: Vec<Part>,
}

#[derive(Deserialize)]
pub struct Part {
    pub unit: String,
    pub start: usize,
}

#[derive(Deserialize)]
pub struct Psu {
    pub id: String,
    pub budget_ma: f64,
}

#[derive(Deserialize)]
pub struct ChainItem {
    pub id: String,
    pub reverse: bool,
}

#[derive(Deserialize)]
pub struct Effect {
    pub id: String,
    pub folder: String,
    pub variants: Vec<Variant>,
}

/// Ein Effekt, wie er läuft (Preset schon angewendet).
#[derive(Deserialize)]
pub struct Variant {
    pub preset: Option<String>,
    pub name: String,
    pub brightness: f64,
    pub speed: f64,
    pub spread: Spread,
    pub offset: f64,
    pub mods: Vec<Mod>,
    pub layers: Vec<Layer>,
    pub lag: LagPlan,
}

#[derive(Deserialize, Clone, Copy, PartialEq, Debug)]
#[serde(rename_all = "lowercase")]
pub enum Spread {
    Normal,
    Same,
    Mirror,
    Offset,
    Long,
}

/// Wie lang ein Durchlauf ist: je Tempo in Phase, insgesamt in Beats und Sekunden.
#[derive(Deserialize, Clone)]
pub struct LagPlan {
    pub free: Vec<(f64, f64)>,
    pub beats: f64,
    pub sec: f64,
}

#[derive(Deserialize, Clone)]
pub struct Mod {
    pub param: String,
    pub source: String,
    pub amount: f64,
    pub invert: bool,
    pub attack: f64,
    pub attack_unit: String,
    pub release: f64,
    pub release_unit: String,
    pub rate: f64,
    pub sync: Option<f64>,
    pub shape: String,
    pub min: Option<f64>,
    pub max: Option<f64>,
    pub whole: bool,
}

#[derive(Deserialize)]
pub struct Layer {
    pub generator: String,
    pub enabled: bool,
    pub blend: String,
    pub direction: String,
    /// Länge eines Durchlaufs in Takten, leer = frei laufend
    pub sync: Option<f64>,
    pub mods: Vec<Mod>,
    pub cycles: bool,
    pub moving: bool,
    #[serde(default)]
    pub color: Option<String>,
    #[serde(default)]
    pub colors: Vec<String>,
    #[serde(default)]
    pub hue: Option<Code>,
    #[serde(default)]
    pub light: Option<Code>,
    #[serde(default)]
    pub flip_on: Option<String>,
    #[serde(default)]
    pub trigger: Option<String>,
    #[serde(default)]
    pub origin: Option<String>,
    /// Alle übrigen Werte der Ebene: Zahlen und Schalter
    #[serde(flatten)]
    pub rest: Map<String, Value>,
}

/// Übersetzte Formel, siehe formula.rs
#[derive(Deserialize)]
pub struct Code {
    pub steps: Vec<(String, bool, Vec<Ref>)>,
    pub out: Ref,
}

#[derive(Deserialize, Clone)]
#[serde(untagged)]
pub enum Ref {
    Const([f64; 1]),
    Step(usize),
    Var(String),
}

pub fn read(path: &Path) -> Result<Party, String> {
    let name = path.display();
    let text = std::fs::read(path).map_err(|e| format!("{name} lässt sich nicht lesen: {e}"))?;
    parse(&text).map_err(|e| format!("{name}: {e}"))
}

pub fn parse(text: &[u8]) -> Result<Party, String> {
    let raw: Value = serde_json::from_slice(text).map_err(|e| format!("Datei ist beschädigt ({e})"))?;
    match raw.get("format").and_then(Value::as_u64) {
        None => return Err("Das ist keine Party-Datei".into()),
        Some(f) if f != FORMAT as u64 => {
            return Err(format!(
                "Party-Datei hat Format {f}, dieser Player liest Format {FORMAT}. Player und Lichtsteuerung auf \
                 denselben Stand bringen und neu packen"
            ))
        }
        _ => {}
    }
    let p: Party = serde_json::from_value(raw).map_err(|e| format!("Party-Datei ist unvollständig ({e})"))?;
    check(&p)?;
    Ok(p)
}

fn check(p: &Party) -> Result<(), String> {
    if p.effects.is_empty() || p.effects.iter().any(|e| e.variants.is_empty()) {
        return Err("Party-Datei enthält keine Effekte".into());
    }
    let positive = p.fps.is_finite() && p.fps >= 1.0 && p.gamma.is_finite() && p.gamma > 0.0;
    if !positive {
        return Err("Bildrate oder Gamma in der Party-Datei ist ungültig".into());
    }
    if let Some(u) = p.units.iter().find(|u| u.u.is_empty()) {
        return Err(format!("Gerät „{}“ hat keine Pixel", u.name));
    }
    for c in &p.controllers {
        for part in &c.parts {
            let unit = p.units.iter().find(|u| u.id == part.unit);
            let unit = unit.ok_or_else(|| format!("Gerät „{}“: Teil „{}“ fehlt", c.name, part.unit))?;
            if part.start + unit.u.len() > c.leds {
                return Err(format!("Gerät „{}“: Teil „{}“ passt nicht auf die {} LEDs", c.name, part.unit, c.leds));
            }
        }
    }
    Ok(())
}
