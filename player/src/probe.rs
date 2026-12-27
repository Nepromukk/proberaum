//! Probe-Takt: tut so, als liefe Musik (Kick, Snare, Pegel, alle 16 Takte ein Drop), damit man die Effekte ohne
//! Musik ausprobieren kann. Die echte Musik kommt mit einem späteren Paket.

use crate::modulation::{Ctx, Trigger};

const KICKS: [f64; 2] = [0.0, 2.5];
const SNARES: [f64; 2] = [1.0, 3.0];

pub struct Probe {
    pub on: bool,
    ctx: Ctx,
    low: f64,
    mid: f64,
    high: f64,
}

impl Probe {
    pub fn new(bpm: f64) -> Probe {
        let ctx = Ctx { bpm, section: "drop".into(), ..Ctx::default() };
        Probe { on: true, ctx, low: 0.0, mid: 0.0, high: 0.0 }
    }

    pub fn step(&mut self, dt: f64, bands: &[String]) -> &Ctx {
        let c = &mut self.ctx;
        let from = c.beat;
        c.beat += dt * c.bpm / 60.0;
        // Liegt eine dieser Stellen im Takt zwischen dem vorigen Bild und diesem?
        let hit = |at: &[f64], every: f64| at.iter().any(|a| ((from - a) / every).ceil() < ((c.beat - a) / every).ceil());
        let (kick, snare) = (hit(&KICKS, 4.0), hit(&SNARES, 4.0));
        let events = [
            (hit(&[0.0], 1.0), Trigger::Beat),
            (hit(&[0.0], 4.0), Trigger::Bar),
            (hit(&[0.0], 64.0), Trigger::Drop),
            (kick, Trigger::KickHit),
            (snare, Trigger::SnareHit),
        ];
        let half = hit(&[0.0], 0.5);
        c.triggers.clear();
        c.levels.clear();
        if !self.on {
            c.section = "silence".into();
            return c;
        }
        c.section = "drop".into();
        c.triggers.extend(events.iter().filter(|e| e.0).map(|e| e.1));
        let fall = |v: f64, hit: bool, sec: f64| if hit { 1.0 } else { v * (-dt / sec).exp() };
        self.low = fall(self.low, kick, 0.15);
        self.mid = fall(self.mid, snare, 0.2);
        self.high = fall(self.high, half, 0.08);
        for b in bands {
            let v = match b.as_str() {
                b if b.contains("sub") || b.contains("bass") || b.contains("kick") => self.low,
                b if b.contains("high") || b.contains("hat") => self.high * 0.8,
                _ => self.mid * 0.8 + 0.2,
            };
            c.levels.insert(b.clone(), v);
        }
        for (name, v) in [("volume", 0.4 + 0.5 * self.low), ("synth", 0.5), ("vocal", 0.3), ("hihat", self.high)] {
            c.levels.insert(name.into(), v);
        }
        c
    }
}
