//! Werkzeuge zum Prüfen: Bilder für den Vergleich mit der Lichtsteuerung rechnen, Rechenzeit messen.

use crate::modulation::{Ctx, Trigger};
use crate::party::Party;
use crate::probe::Probe;
use crate::show::Show;
use serde::Deserialize;
use std::collections::HashMap;
use std::io::Write;
use std::time::Instant;

#[derive(Deserialize)]
struct Job {
    effect: String,
    preset: Option<String>,
    /// Geräte, leer = alle
    #[serde(default)]
    units: Vec<String>,
    #[serde(default = "full")]
    master: f64,
    /// Nur diese Bilder ausgeben
    keep: Vec<usize>,
    /// Welcher Ablauf aus music
    music: usize,
}

fn full() -> f64 {
    1.0
}

#[derive(Deserialize)]
struct Jobs {
    music: Vec<Vec<Frame>>,
    jobs: Vec<Job>,
}

#[derive(Deserialize)]
struct Frame {
    dt: f64,
    levels: HashMap<String, f64>,
    triggers: Vec<String>,
    buildup: f64,
    beat: f64,
    bpm: f64,
    faders: [f64; 4],
    section: String,
}

/// Rechnet jeden Auftrag und schreibt die gewünschten Bilder hintereinander: für jeden Auftrag, jedes Bild und
/// jedes WLED-Gerät die RGB-Bytes, so wie sie gesendet würden.
pub fn render(party: &Party, jobs: &[u8], out: &mut impl Write) -> Result<(), String> {
    let jobs: Jobs = serde_json::from_slice(jobs).map_err(|e| format!("Auftrag nicht lesbar: {e}"))?;
    let music: Vec<Vec<(f64, Ctx)>> = jobs.music.into_iter().map(|m| m.into_iter().map(context).collect()).collect();
    for job in jobs.jobs {
        let e = party.effects.iter().position(|e| e.id == job.effect).ok_or("Effekt fehlt")?;
        let v = party.effects[e].variants.iter().position(|v| v.preset == job.preset).ok_or("Preset fehlt")?;
        let wanted = |i: &usize| job.units.is_empty() || job.units.contains(&party.units[*i].id);
        let units: Vec<usize> = (0..party.units.len()).filter(wanted).collect();
        let mut show = Show::new(party);
        show.master = job.master;
        show.play(e, v, &units, 0.0)?;
        for (k, (dt, ctx)) in music.get(job.music).ok_or("Ablauf fehlt")?.iter().enumerate() {
            show.tick(*dt, ctx);
            if job.keep.contains(&k) {
                for image in &show.out {
                    out.write_all(image).map_err(|e| e.to_string())?;
                }
            }
        }
    }
    Ok(())
}

fn context(f: Frame) -> (f64, Ctx) {
    let triggers = f.triggers.iter().filter_map(|t| Trigger::named(t)).collect();
    let ctx = Ctx {
        levels: f.levels,
        triggers,
        buildup: f.buildup,
        beat: f.beat,
        bpm: f.bpm,
        faders: f.faders,
        section: f.section,
    };
    (f.dt, ctx)
}

/// Rechenzeit je Bild für jeden Effekt, langsamste zuerst.
pub fn measure(party: &Party) -> Result<(), String> {
    const FRAMES: usize = 1000;
    let units: Vec<usize> = (0..party.units.len()).collect();
    let mut times = Vec::new();
    for (i, e) in party.effects.iter().enumerate() {
        let (mut show, mut probe) = (Show::new(party), Probe::new(174.0));
        show.play(i, 0, &units, 0.0)?;
        let start = Instant::now();
        for _ in 0..FRAMES {
            show.tick(1.0 / party.fps, probe.step(1.0 / party.fps, &party.bands));
        }
        times.push((start.elapsed().as_secs_f64() * 1000.0 / FRAMES as f64, e.variants[0].name.as_str()));
    }
    times.sort_by(|a, b| b.0.total_cmp(&a.0));
    let pixels: usize = party.units.iter().map(|u| u.u.len()).sum();
    println!("Rechenzeit je Bild für {pixels} Pixel, {} Effekte:", times.len());
    println!("  Mitte {:.3} ms, höchstens {:.3} ms", times[times.len() / 2].0, times[0].0);
    println!("  Bei {} Bildern pro Sekunde sind {:.1} ms Zeit.", party.fps, 1000.0 / party.fps);
    println!("Die langsamsten:");
    for (ms, name) in times.iter().take(5) {
        println!("  {ms:.3} ms  {name}");
    }
    Ok(())
}
