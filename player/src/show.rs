//! Was gerade leuchtet: Effekt, Überblendung, Helligkeit, Blackout. Macht aus jedem Bild die Bytes je WLED-Gerät.
//! Entspricht dem Ablauf in engine.py (_tick und _finish).

use crate::effect::Effect;
use crate::math::Rgb;
use crate::modulation::Ctx;
use crate::party::{Party, Spread};
use crate::rig::{Group, PowerLimit};
use std::panic::{catch_unwind, AssertUnwindSafe};

/// Ein laufender Effekt mit seinen Geräten.
struct Running {
    effect: Effect,
    groups: Vec<Group>,
    broken: bool,
}

pub struct Show<'a> {
    party: &'a Party,
    power: PowerLimit,
    now: Option<Running>,
    before: Option<Running>, // wird gerade überblendet
    fade: f64,
    fade_len: f64,
    pub master: f64,
    pub blackout: bool,
    frames: Vec<Vec<Rgb>>,
    old: Vec<Vec<Rgb>>,
    salt: i64,
    /// Fertige Bytes je Controller, in der Reihenfolge der Party-Datei
    pub out: Vec<Vec<u8>>,
}

impl<'a> Show<'a> {
    pub fn new(party: &'a Party) -> Show<'a> {
        let blank = || party.units.iter().map(|u| vec![[0.0; 3]; u.u.len()]).collect::<Vec<_>>();
        Show {
            party,
            power: PowerLimit::new(party),
            now: None,
            before: None,
            fade: 0.0,
            fade_len: 0.0,
            master: 1.0,
            blackout: false,
            frames: blank(),
            old: blank(),
            salt: 0,
            out: party.controllers.iter().map(|c| vec![0; c.leds * 3]).collect(),
        }
    }

    /// Effekt starten (Nummern aus der Party-Datei). units: auf welchen Geräten, die übrigen bleiben dunkel.
    pub fn play(&mut self, effect: usize, variant: usize, units: &[usize], fade: f64) -> Result<(), String> {
        let v = &self.party.effects[effect].variants[variant];
        let new = Effect::new(v, self.salt)?;
        self.salt += 1000;
        // Ausgeschaltete Geräte zählen in der Reihenfolge nicht mit, werden aber weiter gerechnet (Strom, Vorschau)
        let (on, off): (Vec<usize>, Vec<usize>) = units.iter().partition(|i| self.party.units[**i].enabled);
        let groups = if v.spread == Spread::Normal {
            vec![Group::new(self.party, units, false)]
        } else {
            let mut g = vec![Group::new(self.party, &on, true)];
            g.extend(off.iter().map(|i| Group::new(self.party, &[*i], true)));
            g
        };
        self.before = self.now.replace(Running { effect: new, groups, broken: false }).filter(|_| fade > 0.0);
        (self.fade, self.fade_len) = (0.0, fade);
        Ok(())
    }

    /// Ein Bild rechnen. Danach stehen in out die Bytes für jedes WLED-Gerät.
    pub fn tick(&mut self, dt: f64, ctx: &Ctx) {
        draw(&mut self.now, dt, ctx, &mut self.frames);
        if self.before.is_some() {
            draw(&mut self.before, dt, ctx, &mut self.old);
            let k = (self.fade / self.fade_len).min(1.0) as f32;
            for (new, old) in self.frames.iter_mut().flatten().zip(self.old.iter().flatten()) {
                *new = [0, 1, 2].map(|c| old[c] * (1.0 - k) + new[c] * k);
            }
            self.fade += dt;
            if self.fade >= self.fade_len {
                self.before = None;
            }
        }
        self.finish();
    }

    /// Master, Grenzen, Gamma, Farbabgleich, Strom, 8 Bit
    fn finish(&mut self) {
        let gamma = self.party.gamma as f32;
        for (frame, unit) in self.frames.iter_mut().zip(&self.party.units) {
            let scale = if self.blackout { 0.0 } else { (self.master * unit.cap).min(1.0) as f32 };
            let gain = unit.gain.map(|g| g as f32);
            for px in frame.iter_mut() {
                *px = [0, 1, 2].map(|c| {
                    let v = px[c] * scale;
                    (if gamma == 1.0 || v == 0.0 { v } else { v.powf(gamma) }) * gain[c]
                });
            }
        }
        self.power.apply(&mut self.frames);
        for (c, out) in self.party.controllers.iter().zip(&mut self.out) {
            out.fill(0); // LEDs ohne Segment bleiben dunkel
            for part in &c.parts {
                let Some(i) = self.party.units.iter().position(|u| u.id == part.unit) else { continue };
                if !self.party.units[i].enabled {
                    continue;
                }
                let bytes = self.frames[i].iter().flatten();
                for (to, v) in out[part.start * 3..].iter_mut().zip(bytes) {
                    *to = (v * 255.0) as u8; // abrunden: der Strom liegt nie über der Schätzung
                }
            }
        }
    }
}

/// Bild eines Effekts auf allen Geräten. Geht dabei etwas schief, bleibt nur dieser Effekt dunkel.
fn draw(running: &mut Option<Running>, dt: f64, ctx: &Ctx, frames: &mut [Vec<Rgb>]) {
    frames.iter_mut().flatten().for_each(|px| *px = [0.0; 3]);
    let Some(run) = running.as_mut().filter(|r| !r.broken) else { return };
    let ok = catch_unwind(AssertUnwindSafe(|| {
        run.effect.advance(dt, ctx);
        for group in &run.groups {
            run.effect.render_on(group, |slot, image, turned| {
                let to = &mut frames[group.slots[slot].unit];
                to.copy_from_slice(image);
                if turned {
                    to.reverse();
                }
            });
        }
    }));
    if ok.is_err() {
        run.broken = true;
        frames.iter_mut().flatten().for_each(|px| *px = [0.0; 3]);
    }
}
