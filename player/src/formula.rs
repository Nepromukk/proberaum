//! Formel-Ebenen. Die Lichtsteuerung hat die Formel schon in einzelne Rechenschritte zerlegt (party_formula.py),
//! hier werden sie nur noch der Reihe nach für alle Pixel ausgeführt.
//!
//! Gerechnet wird mit 64 Bit. Schritte, die im Original mit 32 Bit laufen, werden danach gerundet: Für + − × ÷ und
//! Wurzel ist das dasselbe Ergebnis wie direkt mit 32 Bit.

use crate::math::{formula_hash, pymod};
use crate::party::{Code, Ref};

/// Werte, die für das ganze Bild gelten.
#[derive(Clone, Copy, Default, Debug)]
pub struct Vars {
    pub t: f64,
    pub sec: f64,
    pub beat: f64,
    pub bar: f64,
    pub kick: f64,
    pub drop: f64,
    pub buildup: f64,
    pub bpm: f64,
    pub a: f64,
    pub b: f64,
    pub f: [f64; 4],
}

#[derive(Clone, Copy, PartialEq)]
enum Var {
    X,
    I,
    Rnd,
    N,
    Dev,
    T,
    Sec,
    Beat,
    Bar,
    Kick,
    Drop,
    Buildup,
    Bpm,
    A,
    B,
    F(usize),
    Level(usize),
}

#[derive(Clone, Copy)]
enum Arg {
    Const(f64),
    Var(Var),
    Step(usize),
}

#[derive(Clone, Copy, PartialEq, Debug)]
enum Op {
    Add, Sub, Mul, Div, Mod, Pow, Or, And, Lt, Le, Gt, Ge, Eq, Ne, Min, Max, Noise, Where,
    Neg, Abs, Sin, Cos, Tan, Exp, Log, Sqrt, Floor, Ceil, Round, Single,
}

const OPS: [(&str, Op, usize); 30] = [
    ("add", Op::Add, 2), ("sub", Op::Sub, 2), ("mul", Op::Mul, 2), ("div", Op::Div, 2), ("mod", Op::Mod, 2),
    ("pow", Op::Pow, 2), ("or", Op::Or, 2), ("and", Op::And, 2), ("lt", Op::Lt, 2), ("le", Op::Le, 2),
    ("gt", Op::Gt, 2), ("ge", Op::Ge, 2), ("eq", Op::Eq, 2), ("ne", Op::Ne, 2), ("min", Op::Min, 2),
    ("max", Op::Max, 2), ("noise", Op::Noise, 2), ("where", Op::Where, 3), ("neg", Op::Neg, 1), ("abs", Op::Abs, 1),
    ("sin", Op::Sin, 1), ("cos", Op::Cos, 1), ("tan", Op::Tan, 1), ("exp", Op::Exp, 1), ("log", Op::Log, 1),
    ("sqrt", Op::Sqrt, 1), ("floor", Op::Floor, 1), ("ceil", Op::Ceil, 1), ("round", Op::Round, 1),
    ("f32", Op::Single, 1),
];

struct Step {
    op: Op,
    single: bool,
    args: [Arg; 3],
    /// true: für jedes Pixel ein eigener Wert, sonst einer für alle
    wide: bool,
}

pub struct Formula {
    steps: Vec<Step>,
    out: Arg,
    /// Ergebnis je Schritt: ein Wert oder einer pro Pixel
    regs: Vec<Vec<f64>>,
}

/// Eingang eines Schritts beim Rechnen.
#[derive(Clone, Copy)]
enum In<'a> {
    One(f64),
    Each(&'a [f64]),
}

impl In<'_> {
    #[inline(always)]
    fn at(&self, i: usize) -> f64 {
        match self {
            In::One(v) => *v,
            In::Each(v) => v[i],
        }
    }
}

/// Was für jedes Pixel anders ist, gemeinsam für beide Formeln einer Ebene.
#[derive(Default)]
pub struct Pixels {
    x: Vec<f64>,
    i: Vec<f64>,
    rnd: Vec<f64>,
    dev: f64,
}

impl Pixels {
    pub fn set(&mut self, u: &[f32], seed: i64) {
        self.x.clear();
        self.x.extend(u.iter().map(|v| *v as f64));
        self.i.clear();
        self.i.extend((0..u.len()).map(|i| i as f64));
        self.rnd.clear();
        self.rnd.extend((0..u.len()).map(|i| formula_hash(i as i64, seed + 1) as f64));
        self.dev = formula_hash(0, seed + 7) as f64;
    }
}

impl Formula {
    /// levels: Namen der Bänder und Pegel, die diese Ebene nutzt; neue kommen dazu.
    pub fn new(code: &Code, levels: &mut Vec<String>) -> Result<Self, String> {
        let mut steps: Vec<Step> = Vec::with_capacity(code.steps.len());
        let mut arg = |r: &Ref, at: usize| -> Result<Arg, String> {
            Ok(match r {
                Ref::Const([v]) => Arg::Const(*v),
                Ref::Step(k) if *k < at => Arg::Step(*k),
                Ref::Step(_) => return Err("Formel ist beschädigt".into()),
                Ref::Var(name) => Arg::Var(var(name, levels)),
            })
        };
        for (at, (name, single, refs)) in code.steps.iter().enumerate() {
            let (_, op, count) =
                OPS.iter().find(|o| o.0 == name).ok_or_else(|| format!("Formel: unbekannter Schritt „{name}“"))?;
            if refs.len() != *count {
                return Err("Formel ist beschädigt".into());
            }
            let mut args = [Arg::Const(0.0); 3];
            for (a, r) in args.iter_mut().zip(refs) {
                *a = arg(r, at)?;
            }
            let wide = args.iter().any(|a| match a {
                Arg::Const(_) => false,
                Arg::Var(v) => matches!(v, Var::X | Var::I | Var::Rnd),
                Arg::Step(k) => steps[*k].wide,
            });
            steps.push(Step { op: *op, single: *single, args, wide });
        }
        let out = arg(&code.out, steps.len())?;
        let regs = steps.iter().map(|_| Vec::new()).collect();
        Ok(Formula { steps, out, regs })
    }

    pub fn eval(&mut self, px: &Pixels, vars: &Vars, levels: &[f64], out: &mut [f32]) {
        let n = out.len();
        for k in 0..self.steps.len() {
            let (done, rest) = self.regs.split_at_mut(k);
            let s = &self.steps[k];
            let get = |a: Arg| input(a, px, vars, levels, done, n);
            let to = &mut rest[0];
            to.resize(if s.wide { n } else { 1 }, 0.0);
            apply(s.op, s.single, get(s.args[0]), get(s.args[1]), get(s.args[2]), to);
        }
        let v = input(self.out, px, vars, levels, &self.regs, n);
        for (i, o) in out.iter_mut().enumerate() {
            let r = v.at(i) as f32;
            *o = if r.is_nan() || r == f32::NEG_INFINITY {
                0.0
            } else if r == f32::INFINITY {
                1.0
            } else {
                r
            };
        }
    }
}

fn var(name: &str, levels: &mut Vec<String>) -> Var {
    match name {
        "x" => Var::X,
        "i" => Var::I,
        "rnd" => Var::Rnd,
        "n" => Var::N,
        "dev" => Var::Dev,
        "t" => Var::T,
        "sec" => Var::Sec,
        "beat" => Var::Beat,
        "bar" => Var::Bar,
        "kick" => Var::Kick,
        "drop" => Var::Drop,
        "buildup" => Var::Buildup,
        "bpm" => Var::Bpm,
        "a" => Var::A,
        "b" => Var::B,
        "f1" => Var::F(0),
        "f2" => Var::F(1),
        "f3" => Var::F(2),
        "f4" => Var::F(3),
        _ => Var::Level(levels.iter().position(|l| l == name).unwrap_or_else(|| {
            levels.push(name.into());
            levels.len() - 1
        })),
    }
}

fn input<'a>(a: Arg, px: &'a Pixels, v: &Vars, levels: &[f64], regs: &'a [Vec<f64>], n: usize) -> In<'a> {
    let one = |x: f64| In::One(x as f32 as f64); // im Original liegen alle Variablen mit 32 Bit vor
    match a {
        Arg::Const(c) => In::One(c),
        Arg::Step(k) if regs[k].len() == 1 => In::One(regs[k][0]),
        Arg::Step(k) => In::Each(&regs[k]),
        Arg::Var(x) => match x {
            Var::X => In::Each(&px.x),
            Var::I => In::Each(&px.i),
            Var::Rnd => In::Each(&px.rnd),
            Var::N => one(n as f64),
            Var::Dev => one(px.dev),
            Var::T => one(v.t),
            Var::Sec => one(v.sec),
            Var::Beat => one(v.beat),
            Var::Bar => one(v.bar),
            Var::Kick => one(v.kick),
            Var::Drop => one(v.drop),
            Var::Buildup => one(v.buildup),
            Var::Bpm => one(v.bpm),
            Var::A => one(v.a),
            Var::B => one(v.b),
            Var::F(k) => one(v.f[k]),
            Var::Level(k) => one(levels[k]),
        },
    }
}

fn apply(op: Op, single: bool, a: In, b: In, c: In, out: &mut [f64]) {
    let yes = |v: bool| v as u8 as f64;
    // Jeder Aufruf wird für sich übersetzt, damit die Schleifen ohne Abfrage pro Pixel laufen
    macro_rules! run {
        ($f:expr) => {{
            let f = $f;
            if single {
                fill(out, a, b, |x, y| f(x, y) as f32 as f64)
            } else {
                fill(out, a, b, f)
            }
        }};
    }
    // Winkelfunktionen und Potenzen sind mit 32 Bit deutlich schneller
    macro_rules! curve {
        ($small:expr, $big:expr) => {
            if single {
                fill(out, a, b, |x, _| $small(x as f32) as f64)
            } else {
                fill(out, a, b, |x, _| $big(x))
            }
        };
    }
    match op {
        Op::Add => run!(|x, y| x + y),
        Op::Sub => run!(|x, y| x - y),
        Op::Mul => run!(|x, y| x * y),
        Op::Div => run!(|x, y| x / y),
        Op::Mod => run!(pymod),
        Op::Pow if single => fill(out, a, b, |x, y| (x as f32).powf(y as f32) as f64),
        Op::Pow => fill(out, a, b, f64::powf),
        Op::Or => fill(out, a, b, |x, y| yes(x != 0.0 || y != 0.0)),
        Op::And => fill(out, a, b, |x, y| yes(x != 0.0 && y != 0.0)),
        Op::Lt => fill(out, a, b, |x, y| yes(x < y)),
        Op::Le => fill(out, a, b, |x, y| yes(x <= y)),
        Op::Gt => fill(out, a, b, |x, y| yes(x > y)),
        Op::Ge => fill(out, a, b, |x, y| yes(x >= y)),
        Op::Eq => fill(out, a, b, |x, y| yes(x == y)),
        Op::Ne => fill(out, a, b, |x, y| yes(x != y)),
        // Wie numpy: „keine Zahl“ bleibt „keine Zahl“
        Op::Min => run!(|x: f64, y: f64| if x.is_nan() || x < y { x } else { y }),
        Op::Max => run!(|x: f64, y: f64| if x.is_nan() || x > y { x } else { y }),
        Op::Noise => fill(out, a, b, |x, y| noise(x as f32, y as f32) as f64),
        Op::Where => {
            for (i, o) in out.iter_mut().enumerate() {
                let v = if a.at(i) != 0.0 { b.at(i) } else { c.at(i) };
                *o = if single { v as f32 as f64 } else { v };
            }
        }
        Op::Neg => run!(|x: f64, _| -x),
        Op::Abs => run!(|x: f64, _| x.abs()),
        Op::Sin => curve!(f32::sin, f64::sin),
        Op::Cos => curve!(f32::cos, f64::cos),
        Op::Tan => curve!(f32::tan, f64::tan),
        Op::Exp => curve!(f32::exp, f64::exp),
        Op::Log => curve!(f32::ln, f64::ln),
        Op::Sqrt => run!(|x: f64, _| x.sqrt()),
        Op::Floor => run!(|x: f64, _| x.floor()),
        Op::Ceil => run!(|x: f64, _| x.ceil()),
        Op::Round => run!(|x: f64, _| x.round_ties_even()),
        Op::Single => fill(out, a, b, |x, _| x as f32 as f64),
    }
}

#[inline(always)]
fn fill(out: &mut [f64], a: In, b: In, f: impl Fn(f64, f64) -> f64) {
    match (a, b) {
        (In::Each(a), In::Each(b)) => out.iter_mut().zip(a.iter().zip(b)).for_each(|(o, (x, y))| *o = f(*x, *y)),
        (In::Each(a), In::One(y)) => out.iter_mut().zip(a).for_each(|(o, x)| *o = f(*x, y)),
        (In::One(x), In::Each(b)) => out.iter_mut().zip(b).for_each(|(o, y)| *o = f(x, *y)),
        (In::One(x), In::One(y)) => out.fill(f(x, y)),
    }
}

/// Funktion noise(x, y) der Formeln: weiches Rauschen 0..1
fn noise(x: f32, y: f32) -> f32 {
    let (x0, y0) = (x.floor(), y.floor());
    let (fx, fy) = (x - x0, y - y0);
    let (sx, sy) = (fx * fx * (3.0 - 2.0 * fx), fy * fy * (3.0 - 2.0 * fy));
    let (ix, iy) = (x0 as i64, y0 as i64);
    let h = |a: i64, b: i64| formula_hash(a.wrapping_mul(7919).wrapping_add(b.wrapping_mul(104729)), 17);
    let (a, b, c, d) = (h(ix, iy), h(ix + 1, iy), h(ix, iy + 1), h(ix + 1, iy + 1));
    let top = a + (b - a) * sx;
    top + (c + (d - c) * sx - top) * sy
}
