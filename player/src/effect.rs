//! Ein Effekt zum Abspielen: Ebenen übereinanderlegen und auf mehrere Geräte verteilen.
//! Nachbau von CompiledEffect (effects/render.py) und spread.py.

use crate::layer::{Blend, Layer};
use crate::math::Rgb;
use crate::modulation::{Ctx, Lag, Modulator, Params, K};
use crate::party::{LagPlan, Spread, Variant};
use crate::rig::Group;

/// Gemeinsamer Zufall für „Gleich“, „Gespiegelt“ und „Ein langes“
const SHARED_SEED: i64 = 1_000_003;
/// Feinstes Raster für den Versatz im Takt, in Beats
const MIN_GRID: f64 = 0.25;

pub struct Effect {
    layers: Vec<Layer>,
    mods: Modulator,
    values: Params, // Helligkeit und Tempo des ganzen Effekts
    spread: Spread,
    offset: f64,
    plan: LagPlan,
    /// Nur bei „Versetzt“ mit LFO oder Zufall: eigene Modulationen je Gerät ab dem zweiten
    places: Vec<Place>,
    want_places: usize,
    rgb: Vec<Rgb>,
    cover: Vec<f32>,
    whole: Vec<Rgb>,
}

struct Place {
    layers: Vec<Option<(Modulator, Params)>>,
    effect: Option<(Modulator, Params)>,
}

impl Effect {
    /// salt: Start für den Zufall der Modulationen (jede bekommt die nächste Nummer)
    pub fn new(v: &Variant, mut salt: i64) -> Result<Effect, String> {
        let mut layers = Vec::with_capacity(v.layers.len());
        for (i, l) in v.layers.iter().enumerate() {
            let layer = Layer::new(l, &mut salt).map_err(|e| format!("„{}“, Ebene {}: {e}", v.name, i + 1))?;
            layers.push(layer);
        }
        let mut values = Params::new();
        (values[K::Brightness], values[K::Speed]) = (v.brightness, v.speed);
        Ok(Effect {
            layers,
            mods: Modulator::new(values, &v.mods, &mut salt).map_err(|e| format!("„{}“: {e}", v.name))?,
            values,
            spread: v.spread,
            offset: v.offset,
            plan: v.lag.clone(),
            places: Vec::new(),
            want_places: 1,
            rgb: Vec::new(),
            cover: Vec::new(),
            whole: Vec::new(),
        })
    }

    fn lag(&self, place: usize) -> Option<Lag> {
        if place == 0 || self.spread != Spread::Offset {
            return None;
        }
        let (turns, beats) = (place as f64 * self.offset, self.plan.beats);
        let mut lag = Lag { turns, sec: turns * self.plan.sec, beats: 0.0 };
        if beats > 0.0 {
            // Raster: ein Viertel des längsten Durchlaufs, als Zweierpotenz (1 Takt → 1 Beat)
            let grid = 2f64.powf(((beats / 4.0).log2() + 1e-9).floor()).max(MIN_GRID);
            lag.beats = (turns * beats / grid + 0.5).floor() * grid;
        }
        Some(lag)
    }

    /// Ein Bild weiter, einmal pro Bild für alle Geräte.
    pub fn advance(&mut self, dt: f64, ctx: &Ctx) {
        self.mods.run(dt, ctx, None, &mut self.values);
        let tempo = self.values[K::Speed];
        for l in &mut self.layers {
            l.update(dt, ctx, tempo);
        }
        self.advance_places(dt, ctx);
    }

    /// LFO und Zufall laufen auf versetzten Geräten ebenfalls versetzt, alles andere nicht.
    fn advance_places(&mut self, dt: f64, ctx: &Ctx) {
        let periodic = self.mods.periodic() || self.layers.iter().any(|l| l.mods.periodic());
        if self.spread != Spread::Offset || !periodic {
            return;
        }
        for k in 1..self.want_places {
            if self.places.len() < k {
                let own = |m: &Modulator, p: &Params| m.periodic().then(|| (m.twin(k), *p));
                self.places.push(Place {
                    layers: self.layers.iter().map(|l| own(&l.mods, &l.p)).collect(),
                    effect: own(&self.mods, &self.values),
                });
            }
            let lag = self.lag(k);
            let place = &mut self.places[k - 1];
            for (own, layer) in place.layers.iter_mut().zip(&self.layers) {
                if let Some((m, p)) = own {
                    *p = layer.p;
                    m.run(dt, ctx, lag.as_ref(), p);
                }
            }
            if let Some((m, p)) = &mut place.effect {
                m.run(dt, ctx, lag.as_ref(), p);
            }
        }
    }

    /// Bilder für alle Geräte der Gruppe. put bekommt (Platz in der Gruppe, Bild, andersherum?).
    pub fn render_on(&mut self, group: &Group, mut put: impl FnMut(usize, &[Rgb], bool)) {
        self.want_places = self.want_places.max(group.places);
        let mut out = std::mem::take(&mut self.whole);
        match self.spread {
            Spread::Long => {
                self.render(&group.long, SHARED_SEED, 0, &mut out);
                for (i, s) in group.slots.iter().enumerate() {
                    put(i, &out[s.cut.clone()], s.reverse);
                }
            }
            Spread::Normal | Spread::Offset => {
                for (i, s) in group.slots.iter().enumerate() {
                    self.render(&s.u, s.seed, s.rank, &mut out);
                    put(i, &out, false);
                }
            }
            Spread::Same | Spread::Mirror => {
                // Baugleiche Geräte zeigen dasselbe Bild: nur einmal rechnen
                for (i, s) in group.slots.iter().enumerate() {
                    if s.twin == i {
                        self.render(&s.u, SHARED_SEED, 0, &mut out);
                        for (j, t) in group.slots.iter().enumerate().skip(i) {
                            let flip = self.spread == Spread::Mirror && t.rank % 2 == 1;
                            if t.twin == i && (!flip || t.even) {
                                put(j, &out, flip);
                            }
                        }
                    }
                    if self.spread == Spread::Mirror && s.rank % 2 == 1 && !s.even {
                        let turned: Vec<f32> = s.u.iter().map(|u| 1.0 - u).collect();
                        self.render(&turned, SHARED_SEED, 0, &mut out);
                        put(i, &out, false);
                    }
                }
            }
        }
        self.whole = out;
    }

    /// Ein Bild mit Werten 0..1. place: das wievielte Gerät (nur für „Versetzt“)
    pub fn render(&mut self, u: &[f32], seed: i64, place: usize, out: &mut Vec<Rgb>) {
        let n = u.len();
        out.clear();
        out.resize(n, [0.0; 3]);
        self.rgb.resize(n, [0.0; 3]);
        self.cover.resize(n, 0.0);
        let lag = self.lag(place);
        let own = if lag.is_some() { self.places.get(place.wrapping_sub(1)) } else { None };
        for (i, layer) in self.layers.iter_mut().enumerate() {
            let p = own.and_then(|o| o.layers[i].as_ref()).map_or(layer.p, |o| o.1);
            let opacity = p[K::Opacity] as f32;
            if !layer.enabled || p[K::Opacity] <= 0.0 {
                continue;
            }
            let shift = lag.as_ref().map(|l| (l, self.plan.free.as_slice()));
            layer.render(u, seed, &p, shift, &mut self.rgb, &mut self.cover);
            let pixels = out.iter_mut().zip(self.rgb.iter().zip(&self.cover));
            match layer.blend {
                Blend::Normal => pixels.for_each(|(o, (c, a))| {
                    let a = a * opacity;
                    *o = [0, 1, 2].map(|k| o[k] * (1.0 - a) + c[k] * a);
                }),
                Blend::Add => pixels.for_each(|(o, (c, a))| {
                    let a = a * opacity;
                    *o = [0, 1, 2].map(|k| o[k] + c[k] * a);
                }),
                Blend::Multiply => pixels.for_each(|(o, (c, a))| {
                    let a = a * opacity;
                    *o = [0, 1, 2].map(|k| o[k] * (1.0 - a * (1.0 - c[k])));
                }),
                Blend::Mask => pixels.for_each(|(o, (c, a))| {
                    let m = c[0].max(c[1]).max(c[2]) * a;
                    let keep = 1.0 - opacity * (1.0 - m);
                    *o = o.map(|v| v * keep);
                }),
            }
        }
        let values = own.and_then(|o| o.effect.as_ref()).map_or(&self.values, |o| &o.1);
        let brightness = values[K::Brightness] as f32;
        for o in out.iter_mut() {
            *o = o.map(|v| (v * brightness).clamp(0.0, 1.0));
        }
    }
}
