//! Geräte: Reihenfolge im Raum (geometry.room_chain), Plätze für einen Effekt (spread.Group), Strombegrenzung
//! (power.py) und das fertige Bild je WLED-Gerät.

use crate::math::Rgb;
use crate::party::{Party, Unit};
use std::ops::Range;

/// So viel näher muss ein Ende liegen, damit es als das nähere gilt (Meter)
const SAME_SPOT: f64 = 0.01;

// ---------- Reihenfolge im Raum ----------

fn distance(a: &[f64; 3], b: &[f64; 3]) -> f64 {
    a.iter().zip(b).map(|(a, b)| (a - b) * (a - b)).sum::<f64>().sqrt()
}

/// Erst die Wände im Uhrzeigersinn (Start hinter der größten Lücke), dann Decke, Boden und frei Hängendes entlang
/// der Richtung, in der es am weitesten auseinanderliegt, zuletzt Geräte ohne Platz im Raum.
fn room_order(party: &Party, units: Vec<usize>) -> Vec<usize> {
    let unit = |i: &usize| &party.units[*i];
    let mut walls: Vec<usize> = units.iter().copied().filter(|i| unit(i).wall.is_some()).collect();
    let mut free: Vec<usize> =
        units.iter().copied().filter(|i| unit(i).wall.is_none() && unit(i).placed).collect();
    let spot = |i: &usize| unit(i).wall.unwrap_or_default();
    walls.sort_by(|a, b| spot(a).partial_cmp(&spot(b)).unwrap_or(std::cmp::Ordering::Equal));
    if walls.len() > 1 {
        let gap = |i: usize| {
            let before = spot(&walls[(i + walls.len() - 1) % walls.len()])[0];
            (spot(&walls[i])[0] - before).rem_euclid(party.perimeter)
        };
        let mut first = 0;
        for i in 1..walls.len() {
            let key = |i: usize| (gap(i) > gap(0) + SAME_SPOT, gap(i));
            if key(i) > key(first) {
                first = i;
            }
        }
        walls.rotate_left(first);
    }
    if free.len() > 1 {
        let extent = |axis: usize| {
            let v = || free.iter().map(|i| unit(i).position[axis]);
            v().fold(f64::MIN, f64::max) - v().fold(f64::MAX, f64::min)
        };
        let mut axes = [0, 1, 2];
        axes.sort_by(|a, b| extent(*b).total_cmp(&extent(*a)));
        // In der Höhe von oben nach unten, sonst mit der Achse
        let key = |i: &usize| {
            axes.map(|a| (unit(i).position[a] * if a == 2 { -1000.0 } else { 1000.0 }).round_ties_even())
        };
        free.sort_by(|a, b| key(a).partial_cmp(&key(b)).unwrap_or(std::cmp::Ordering::Equal));
    }
    let rest = units.iter().copied().filter(|i| unit(i).wall.is_none() && !unit(i).placed);
    walls.into_iter().chain(free).chain(rest).collect()
}

/// Geräte in der Reihenfolge für Effekte über mehrere Geräte, je mit „letztes Pixel zuerst“. Was eingestellt ist,
/// gilt; der Rest kommt aus der Lage im Raum und läuft an dem Ende los, das näher am vorigen Gerät liegt.
pub fn room_chain(party: &Party, units: &[usize]) -> Vec<(usize, bool)> {
    let fixed: Vec<(usize, bool)> = party
        .chain
        .iter()
        .filter_map(|c| Some((units.iter().copied().find(|i| party.units[*i].id == c.id)?, c.reverse)))
        .collect();
    let others = units.iter().copied().filter(|i| !fixed.iter().any(|f| f.0 == *i)).collect();
    let mut order: Vec<usize> = fixed.iter().map(|f| f.0).collect();
    order.extend(room_order(party, others));
    let mut out: Vec<(usize, bool)> = Vec::with_capacity(order.len());
    let mut last: Option<[f64; 3]> = None;
    for (k, &i) in order.iter().enumerate() {
        let u = &party.units[i];
        let reverse = if k < fixed.len() {
            fixed[k].1
        } else if let Some(last) = &last {
            distance(&u.last, last) < distance(&u.first, last) - SAME_SPOT
        } else if let Some(next) = order.get(k + 1) {
            let next = &party.units[*next].position; // das erste läuft auf das zweite zu
            distance(&u.first, next) < distance(&u.last, next) - SAME_SPOT
        } else {
            false
        };
        out.push((i, reverse));
        last = Some(if reverse { u.first } else { u.last });
    }
    out
}

// ---------- Plätze für einen Effekt ----------

pub struct Slot {
    pub unit: usize,
    pub u: Vec<f32>,
    pub seed: i64,
    /// das wievielte Gerät seines Typs
    pub rank: usize,
    /// erstes Gerät mit denselben Pixeln
    pub twin: usize,
    /// Pixel liegen gleichmäßig: umdrehen geht ohne neu zu rechnen
    pub even: bool,
    /// Stück im langen Gerät, und ob es dort mit dem letzten Pixel beginnt
    pub cut: Range<usize>,
    pub reverse: bool,
}

/// Geräte, auf denen derselbe Effekt läuft, in Raum-Reihenfolge.
pub struct Group {
    pub slots: Vec<Slot>,
    pub places: usize,
    /// Stelle jedes Pixels, wenn alle Geräte hintereinander ein langes wären
    pub long: Vec<f32>,
}

impl Group {
    pub fn new(party: &Party, units: &[usize], in_chain: bool) -> Group {
        let chain =
            if in_chain { room_chain(party, units) } else { units.iter().map(|i| (*i, false)).collect() };
        let mut slots: Vec<Slot> = Vec::with_capacity(chain.len());
        let mut line: Vec<f64> = Vec::new();
        let mut start = 0.0;
        for (i, reverse) in chain {
            let unit: &Unit = &party.units[i];
            let n = unit.u.len();
            let same_kind = |s: &&Slot| party.units[s.unit].kind == unit.kind;
            let at = line.len();
            for k in 0..n {
                let v = if reverse { 1.0 - unit.u[n - 1 - k] as f64 } else { unit.u[k] as f64 };
                line.push(start + unit.length * (v * (n - 1) as f64 + 0.5) / n as f64); // Mitte jedes Pixels
            }
            start += unit.length;
            slots.push(Slot {
                unit: i,
                seed: unit.seed,
                rank: slots.iter().filter(same_kind).count(),
                twin: slots.iter().position(|s| s.u == unit.u).unwrap_or(slots.len()),
                even: (0..n).all(|k| {
                    let want = 1.0 - unit.u[k];
                    (unit.u[n - 1 - k] - want).abs() <= 1e-4 + 1e-5 * want.abs()
                }),
                u: unit.u.clone(),
                cut: at..line.len(),
                reverse,
            });
        }
        let lo = line.iter().copied().fold(f64::MAX, f64::min);
        let hi = line.iter().copied().fold(f64::MIN, f64::max);
        Group {
            places: slots.iter().map(|s| s.rank).max().unwrap_or(0) + 1,
            long: line.iter().map(|v| ((v - lo) / (hi - lo).max(1e-9)) as f32).collect(),
            slots,
        }
    }
}

// ---------- Strom ----------

pub struct PowerLimit {
    /// je Controller: seine Teile, Grenze in mA, Netzteil
    controllers: Vec<(Vec<usize>, f64, Option<usize>)>,
    budgets: Vec<f64>,
    ma_per_channel: f64,
    idle_ma: f64,
}

impl PowerLimit {
    pub fn new(party: &Party) -> PowerLimit {
        let unit = |id: &str| party.units.iter().position(|u| u.id == id);
        PowerLimit {
            controllers: party
                .controllers
                .iter()
                .map(|c| {
                    let psu = c.psu.as_ref().and_then(|id| party.psus.iter().position(|p| p.id == *id));
                    (c.parts.iter().filter_map(|p| unit(&p.unit)).collect(), c.limit_ma, psu)
                })
                .collect(),
            budgets: party.psus.iter().map(|p| p.budget_ma).collect(),
            ma_per_channel: party.ma_per_channel,
            idle_ma: party.idle_ma_per_led,
        }
    }

    /// Bilder so weit dimmen, dass kein Gerät und kein Netzteil über seine Grenze kommt. Farben bleiben gleich.
    pub fn apply(&self, frames: &mut [Vec<Rgb>]) {
        let factor = |idle: f64, color: f64, limit: f64| {
            if idle + color > limit && color > 0.0 {
                ((limit - idle) / color).max(0.0)
            } else {
                1.0
            }
        };
        let mut load = vec![(0.0, 0.0); self.budgets.len()];
        let mut factors = Vec::with_capacity(self.controllers.len());
        for (units, limit, psu) in &self.controllers {
            let pixels = || units.iter().flat_map(|u| &frames[*u]);
            let idle = pixels().count() as f64 * self.idle_ma;
            let color = pixels().flatten().map(|v| *v as f64).sum::<f64>() * self.ma_per_channel;
            let f = factor(idle, color, *limit);
            factors.push(f);
            if let Some(p) = psu {
                load[*p].0 += idle;
                load[*p].1 += color * f;
            }
        }
        for ((units, _, psu), f) in self.controllers.iter().zip(factors) {
            let f = f * psu.map_or(1.0, |p| factor(load[p].0, load[p].1, self.budgets[p]));
            if f < 1.0 {
                for u in units {
                    frames[*u].iter_mut().flatten().for_each(|v| *v *= f as f32);
                }
            }
        }
    }
}
