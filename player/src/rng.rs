//! Derselbe Zufall wie in der Lichtsteuerung: numpys `default_rng(seed)` (PCG64, Startwert per SeedSequence).
//! Feuer, Meteor und Gewitter sehen dadurch im Player exakt gleich aus und lassen sich vergleichen.

use std::sync::OnceLock;

const MULT: u128 = 0x2360_ED05_1FC6_5DA4_4385_DF64_9FCC_F645;

pub struct Rng {
    state: u128,
    inc: u128,
    half: Option<u32>, // zweite Hälfte der letzten 64 Bit für 32-Bit-Werte
}

/// Aus dem Startwert vier 64-Bit-Zahlen mischen (numpy.random.SeedSequence).
fn seed_words(seed: u32) -> [u64; 4] {
    let mut c: u32 = 0x43b0_d7e5;
    let mut hashmix = |mut v: u32| {
        v ^= c;
        c = c.wrapping_mul(0x931e_8875);
        v = v.wrapping_mul(c);
        v ^ (v >> 16)
    };
    let mix = |x: u32, y: u32| {
        let r = x.wrapping_mul(0xca01_f9dd).wrapping_sub(y.wrapping_mul(0x4973_f715));
        r ^ (r >> 16)
    };
    let mut pool = [seed, 0, 0, 0].map(&mut hashmix);
    for src in 0..4 {
        for dst in 0..4 {
            if src != dst {
                pool[dst] = mix(pool[dst], hashmix(pool[src]));
            }
        }
    }
    let mut c: u32 = 0x8b51_f9dd;
    let mut out = [0u64; 4];
    for i in 0..8 {
        let mut v = pool[i % 4] ^ c;
        c = c.wrapping_mul(0x58f3_8ded);
        v = v.wrapping_mul(c);
        v ^= v >> 16;
        out[i / 2] |= (v as u64) << (32 * (i % 2));
    }
    out
}

impl Rng {
    pub fn new(seed: u32) -> Self {
        let w = seed_words(seed);
        let (start, seq) = ((w[0] as u128) << 64 | w[1] as u128, (w[2] as u128) << 64 | w[3] as u128);
        let mut r = Rng { state: 0, inc: seq << 1 | 1, half: None };
        r.step();
        r.state = r.state.wrapping_add(start);
        r.step();
        r
    }

    fn step(&mut self) {
        self.state = self.state.wrapping_mul(MULT).wrapping_add(self.inc);
    }

    fn next64(&mut self) -> u64 {
        self.step();
        ((self.state >> 64) as u64 ^ self.state as u64).rotate_right((self.state >> 122) as u32)
    }

    fn next32(&mut self) -> u32 {
        if let Some(h) = self.half.take() {
            return h;
        }
        let v = self.next64();
        self.half = Some((v >> 32) as u32);
        v as u32
    }

    /// 0 ≤ x < 1
    pub fn random(&mut self) -> f64 {
        (self.next64() >> 11) as f64 * (1.0 / 9007199254740992.0)
    }

    pub fn uniform(&mut self, lo: f64, hi: f64) -> f64 {
        lo + (hi - lo) * self.random()
    }

    /// lo ≤ x < hi
    pub fn integers(&mut self, lo: i64, hi: i64) -> i64 {
        let span = (hi - lo) as u32;
        if span <= 1 {
            return lo;
        }
        let mut m = self.next32() as u64 * span as u64;
        if (m as u32) < span {
            let threshold = span.wrapping_neg() % span;
            while (m as u32) < threshold {
                m = self.next32() as u64 * span as u64;
            }
        }
        lo + (m >> 32) as i64
    }

    /// Exponentialverteilt mit Mittelwert 1 (Ziggurat-Verfahren wie in numpy).
    pub fn exponential(&mut self) -> f64 {
        const R: f64 = 7.697_117_470_131_05;
        let t = tables();
        loop {
            let v = self.next64() >> 3;
            let i = (v & 0xff) as usize;
            let v = v >> 8;
            let x = v as f64 * t.w[i];
            if v < t.k[i] {
                return x;
            }
            if i == 0 {
                return R - (-self.random()).ln_1p();
            }
            if (t.f[i - 1] - t.f[i]) * self.random() + t.f[i] < (-x).exp() {
                return x;
            }
        }
    }
}

struct Tables {
    k: [u64; 256],
    w: [f64; 256],
    f: [f64; 256],
}

fn tables() -> &'static Tables {
    static T: OnceLock<Tables> = OnceLock::new();
    T.get_or_init(|| {
        const M: f64 = 9007199254740992.0; // 2^53
        const V: f64 = 0.003_949_659_822_581_557;
        let mut t = Tables { k: [0; 256], w: [0.0; 256], f: [0.0; 256] };
        let mut de: f64 = 7.697_117_470_131_05;
        let mut te = de;
        let q = V / (-de).exp();
        t.k[0] = (de / q * M) as u64;
        t.w[0] = q / M;
        t.w[255] = de / M;
        t.f[0] = 1.0;
        t.f[255] = (-de).exp();
        for i in (1..255).rev() {
            de = -(V / de + (-de).exp()).ln();
            t.k[i + 1] = (de / te * M) as u64;
            te = de;
            t.f[i] = (-de).exp();
            t.w[i] = de / M;
        }
        t
    })
}

#[cfg(test)]
mod tests {
    use super::Rng;

    // Werte aus numpy 2: np.random.default_rng(4711)
    const RANDOM: [f64; 4] = [0.21028203806552237, 0.19035669209741035, 0.18380803569848625, 0.6426731650737041];
    const INTEGERS: [i64; 7] = [5, 4, 6, 5, 0, 4, 6];
    const UNIFORM: [f64; 3] = [0.022029284263788786, 0.07642550325620154, 0.06904168148830687];
    const EXPONENTIAL_SUM: f64 = 100118.85609500231;

    #[test]
    fn same_numbers_as_numpy() {
        let mut r = Rng::new(4711);
        for want in RANDOM {
            assert_eq!(r.random(), want);
        }
        for want in INTEGERS {
            assert_eq!(r.integers(0, 7), want);
        }
        for want in UNIFORM {
            assert_eq!(r.uniform(0.02, 0.08), want);
        }
        let sum: f64 = (0..100_000).map(|_| r.exponential()).sum();
        assert!((sum - EXPONENTIAL_SUM).abs() < 1e-6, "{sum}");
    }
}
