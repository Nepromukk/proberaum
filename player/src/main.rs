//! Party-Player: spielt eine gepackte Party-Datei der Lichtsteuerung auf die Lampen. Siehe README.md.

mod check;
mod effect;
mod formula;
mod layer;
mod math;
mod modulation;
mod party;
mod probe;
mod rig;
mod rng;
mod send;
mod show;

use party::Party;
use probe::Probe;
use show::Show;
use std::io::{BufRead, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::mpsc::{channel, Receiver, TryRecvError};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

/// WLED nimmt Bilder frühestens alle 15 ms an
const MIN_GAP: f64 = 0.016;
const FADE: f64 = 0.5;

const HELP: &str = "Nummer + Enter = Effekt    Enter = nächster    + / - = heller / dunkler    b = Blackout
t = Probe-Takt an/aus       l = Liste           s = Stand                  q = Ende";

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    let done = match args.as_slice() {
        ["rendern", file] => render(Path::new(file)),
        ["messen", file] => party::read(Path::new(file)).and_then(|p| check::measure(&p)),
        ["pruefen", file] => party::read(Path::new(file)).and_then(|p| test(&p)),
        [] => find().and_then(|f| run(&f)),
        [file] if !file.starts_with('-') => run(Path::new(file)),
        _ => Err("Aufruf: licht-player [party-datei.json]\n        licht-player pruefen|messen party-datei.json".into()),
    };
    if let Err(e) = done {
        eprintln!("\n{e}");
        if args.len() < 2 {
            // Per Doppelklick gestartet: Fenster offen lassen, damit man die Meldung lesen kann
            eprintln!("\nEnter schließt das Fenster.");
            let _ = std::io::stdin().read_line(&mut String::new());
        }
        std::process::exit(1);
    }
}

/// Neueste Party-Datei neben dem Programm oder im aktuellen Ordner.
fn find() -> Result<PathBuf, String> {
    let beside = std::env::current_exe().ok().and_then(|p| p.parent().map(Path::to_path_buf));
    let mut files: Vec<_> = [beside, std::env::current_dir().ok()]
        .into_iter()
        .flatten()
        .filter_map(|dir| std::fs::read_dir(dir).ok())
        .flatten()
        .flatten()
        .filter(|f| {
            let name = f.file_name().to_string_lossy().to_lowercase();
            name.starts_with("party") && name.ends_with(".json")
        })
        .filter_map(|f| Some((f.metadata().ok()?.modified().ok()?, f.path())))
        .collect();
    files.sort();
    files.pop().map(|f| f.1).ok_or_else(|| {
        "Keine Party-Datei gefunden. In der Lichtsteuerung unter System › Party-Player auf „Für Party packen“ \
         drücken und die Datei neben dieses Programm legen."
            .into()
    })
}

/// Jeden Effekt mit allen Presets einmal kurz laufen lassen.
fn test(party: &Party) -> Result<(), String> {
    let units: Vec<usize> = (0..party.units.len()).collect();
    let (mut show, mut probe) = (Show::new(party), Probe::new(174.0));
    let mut count = 0;
    for (i, e) in party.effects.iter().enumerate() {
        for v in 0..e.variants.len() {
            show.play(i, v, &units, 0.0)?;
            for _ in 0..30 {
                show.tick(1.0 / party.fps, probe.step(1.0 / party.fps, &party.bands));
            }
            count += 1;
        }
    }
    let lamps = party.controllers.iter().filter(|c| c.enabled).count();
    println!("In Ordnung: {count} Effekte und Presets, {lamps} Geräte, gepackt am {}.", party.created);
    Ok(())
}

fn render(file: &Path) -> Result<(), String> {
    let party = party::read(file)?;
    let mut jobs = Vec::new();
    std::io::stdin().read_to_end(&mut jobs).map_err(|e| e.to_string())?;
    let mut out = std::io::BufWriter::new(std::io::stdout().lock());
    check::render(&party, &jobs, &mut out)?;
    out.flush().map_err(|e| e.to_string())
}

// ---------- Abspielen ----------

enum Command {
    Play(usize),
    Master(f64),
    Blackout,
    Probe,
}

/// Was die Ausgabe gerade schafft, für die Anzeige
#[derive(Default, Clone)]
struct Status {
    fps: f64,
    ms: f64,
    errors: u64,
    text: String,
}

fn run(file: &Path) -> Result<(), String> {
    let party = Arc::new(party::read(file)?);
    test(&party)?;
    println!("{}, Lichtsteuerung v{}", file.display(), party.program);
    list(&party);
    println!("\n{HELP}");
    let sender = send::Sender::new(&party)?;
    let status = Arc::new(Mutex::new(Status::default()));
    let (tell, commands) = channel();
    let light = {
        let (party, status) = (party.clone(), status.clone());
        std::thread::Builder::new()
            .name("licht".into())
            .spawn(move || light(&party, sender, commands, &status))
            .map_err(|e| e.to_string())?
    };
    let mut at = 0;
    let _ = tell.send(Command::Play(at));
    announce(&party, at);
    for line in std::io::stdin().lock().lines() {
        let Ok(line) = line else { break };
        let order = match line.trim() {
            "q" => return Ok(()),
            "l" => {
                list(&party);
                continue;
            }
            "s" => {
                let s = status.lock().map(|s| s.clone()).unwrap_or_default();
                println!("{}\n{:.0} Bilder/s, {:.2} ms Rechenzeit je Bild, {} Sendefehler", s.text, s.fps, s.ms, s.errors);
                continue;
            }
            "b" => Command::Blackout,
            "t" => Command::Probe,
            "+" => Command::Master(0.1),
            "-" => Command::Master(-0.1),
            text => {
                let wanted = if text.is_empty() { Some(at + 2) } else { text.parse::<usize>().ok() };
                match wanted {
                    Some(n) if text.is_empty() || (1..=party.effects.len()).contains(&n) => {
                        at = (n - 1) % party.effects.len();
                        announce(&party, at);
                        Command::Play(at)
                    }
                    _ => {
                        println!("{HELP}");
                        continue;
                    }
                }
            }
        };
        if tell.send(order).is_err() {
            break;
        }
    }
    // Eingabe zu (kein Fenster): das Licht läuft trotzdem weiter
    light.join().map_err(|_| "Die Ausgabe ist abgestürzt".to_string())
}

fn announce(party: &Party, i: usize) {
    println!("▶ {} {}", i + 1, party.effects[i].variants[0].name);
}

fn list(party: &Party) {
    let mut folder = None;
    for (i, e) in party.effects.iter().enumerate() {
        if folder != Some(&e.folder) {
            folder = Some(&e.folder);
            println!("\n{}", if e.folder.is_empty() { "Ohne Ordner" } else { &e.folder });
        }
        println!("  {:>3}  {}", i + 1, e.variants[0].name);
    }
}

/// Die Ausgabe: feste Bildrate, Befehle zwischen zwei Bildern.
fn light(party: &Party, mut sender: send::Sender, commands: Receiver<Command>, status: &Mutex<Status>) {
    let units: Vec<usize> = (0..party.units.len()).collect();
    let (mut show, mut probe) = (Show::new(party), Probe::new(174.0));
    let period = Duration::from_secs_f64((1.0 / party.fps).max(MIN_GAP));
    let (mut next, mut last, mut open) = (Instant::now(), Instant::now(), true);
    let (mut window, mut frames, mut busy) = (Instant::now(), 0u32, Duration::ZERO);
    loop {
        while open {
            match commands.try_recv() {
                Ok(Command::Play(i)) => {
                    if let Err(e) = show.play(i, 0, &units, FADE) {
                        eprintln!("{e}");
                    }
                }
                Ok(Command::Master(d)) => show.master = (show.master + d).clamp(0.0, 1.0),
                Ok(Command::Blackout) => show.blackout = !show.blackout,
                Ok(Command::Probe) => probe.on = !probe.on,
                Err(TryRecvError::Empty) => break,
                Err(TryRecvError::Disconnected) => open = false,
            }
        }
        let start = Instant::now();
        let dt = (start - last).as_secs_f64().min(0.25); // nach Hängern keine Riesensprünge
        last = start;
        show.tick(dt, probe.step(dt, &party.bands));
        sender.send(&show.out);
        busy += start.elapsed();
        frames += 1;
        if window.elapsed() >= Duration::from_secs(1) {
            if let Ok(mut s) = status.lock() {
                let sec = window.elapsed().as_secs_f64();
                *s = Status {
                    fps: frames as f64 / sec,
                    ms: busy.as_secs_f64() * 1000.0 / frames as f64,
                    errors: sender.errors,
                    text: format!(
                        "Helligkeit {:.0} %{}, Probe-Takt {}",
                        show.master * 100.0,
                        if show.blackout { ", Blackout" } else { "" },
                        if probe.on { "an" } else { "aus" }
                    ),
                };
            }
            (window, frames, busy) = (Instant::now(), 0, Duration::ZERO);
        }
        next += period;
        let now = Instant::now();
        if next <= now {
            next = now; // hinterher: nicht nachholen, ab jetzt neu takten
        } else {
            std::thread::sleep(next - now);
        }
    }
}
