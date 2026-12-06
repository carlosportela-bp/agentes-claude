//! Blocos de áudio: ruído determinístico, envelopes, filtros Butterworth no domínio da frequência (iguais aos do
//! motor Python), osciladores com polyBLEP, Karplus-Strong, FM e um reverb Freeverb simples.
use realfft::RealFftPlanner;
use std::cell::RefCell;
use std::f64::consts::PI;

pub const SR: f64 = 48000.0;

pub fn note(m: f64) -> f64 {
    440.0 * 2f64.powf((m - 69.0) / 12.0)
}

pub fn ns(sec: f64) -> usize {
    (sec * SR).max(0.0) as usize
}

/// Gerador determinístico (SplitMix64) com normal por Box-Muller.
#[derive(Clone)]
pub struct Rng(u64, Option<f64>);
impl Rng {
    pub fn new(seed: u64) -> Rng {
        Rng(seed ^ 0x9E37_79B9_7F4A_7C15, None)
    }
    pub fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }
    pub fn f(&mut self) -> f64 {
        (self.next_u64() >> 11) as f64 / (1u64 << 53) as f64
    }
    pub fn range(&mut self, a: f64, b: f64) -> f64 {
        a + (b - a) * self.f()
    }
    pub fn pick(&mut self, n: usize) -> usize {
        (self.f() * n as f64) as usize % n.max(1)
    }
    pub fn normal(&mut self) -> f64 {
        if let Some(v) = self.1.take() {
            return v;
        }
        let u1 = self.f().max(1e-12);
        let u2 = self.f();
        let r = (-2.0 * u1.ln()).sqrt();
        self.1 = Some(r * (2.0 * PI * u2).sin());
        r * (2.0 * PI * u2).cos()
    }
    pub fn noise(&mut self, n: usize) -> Vec<f32> {
        (0..n).map(|_| self.normal() as f32).collect()
    }
}

/// Ataque linear e queda exponencial (o _env do Python).
pub fn env(n: usize, a: f64, r: f64) -> Vec<f32> {
    (0..n)
        .map(|i| {
            let t = i as f64 / SR;
            ((t / a.max(1e-4)).min(1.0) * (-(t - a).max(0.0) / r).exp()) as f32
        })
        .collect()
}

/// ADSR simples em segundos (sustain até `len - r`).
pub fn adsr(n: usize, a: f64, d: f64, s: f64, r: f64) -> Vec<f32> {
    let len = n as f64 / SR;
    (0..n)
        .map(|i| {
            let t = i as f64 / SR;
            let v = if t < a { t / a.max(1e-4) } else if t < a + d { 1.0 - (1.0 - s) * (t - a) / d.max(1e-4) } else { s };
            let rel = ((len - t) / r.max(1e-4)).clamp(0.0, 1.0);
            (v * rel) as f32
        })
        .collect()
}

pub fn mul(a: &mut [f32], b: &[f32]) {
    for (x, y) in a.iter_mut().zip(b) {
        *x *= *y;
    }
}

pub fn scale(a: &mut [f32], g: f32) {
    for x in a.iter_mut() {
        *x *= g;
    }
}

pub fn mix_into(dst: &mut [f32], src: &[f32], g: f32) {
    for (x, y) in dst.iter_mut().zip(src) {
        *x += *y * g;
    }
}

thread_local! {
    static PLANNER: RefCell<RealFftPlanner<f64>> = RefCell::new(RealFftPlanner::new());
}

/// Filtro de fase zero no domínio da frequência (o _fft_filter do Python).
pub fn fft_filter(x: &[f32], gain: impl Fn(f64) -> f64) -> Vec<f32> {
    let n = x.len();
    if n == 0 {
        return vec![];
    }
    let nfft = n.next_power_of_two().max(2);
    PLANNER.with(|p| {
        let mut p = p.borrow_mut();
        let fwd = p.plan_fft_forward(nfft);
        let inv = p.plan_fft_inverse(nfft);
        let mut inp: Vec<f64> = x.iter().map(|v| *v as f64).collect();
        inp.resize(nfft, 0.0);
        let mut spec = fwd.make_output_vec();
        fwd.process(&mut inp, &mut spec).ok();
        for (i, c) in spec.iter_mut().enumerate() {
            let f = i as f64 * SR / nfft as f64;
            *c *= gain(f);
        }
        let mut out = vec![0.0; nfft];
        inv.process(&mut spec, &mut out).ok();
        out.truncate(n);
        out.into_iter().map(|v| (v / nfft as f64) as f32).collect()
    })
}

pub fn lp(x: &[f32], fc: f64) -> Vec<f32> {
    lpo(x, fc, 2)
}
pub fn lpo(x: &[f32], fc: f64, o: i32) -> Vec<f32> {
    fft_filter(x, |f| 1.0 / (1.0 + (f / fc).powi(2 * o)).sqrt())
}
pub fn hp(x: &[f32], fc: f64) -> Vec<f32> {
    fft_filter(x, |f| 1.0 / (1.0 + (fc / f.max(1e-3)).powi(4)).sqrt())
}
pub fn bp(x: &[f32], f1: f64, f2: f64) -> Vec<f32> {
    fft_filter(x, |f| 1.0 / (1.0 + (f / f2).powi(4)).sqrt() / (1.0 + (f1 / f.max(1e-3)).powi(4)).sqrt())
}

/// Passa-baixa ressonante (SVF) com corte variável por amostra: para "filter sweeps" de baixo e stabs.
pub fn svf_lp(x: &[f32], cutoff: impl Fn(usize) -> f64, q: f64) -> Vec<f32> {
    let (mut low, mut band) = (0.0f64, 0.0f64);
    let damp = 1.0 / q.max(0.5);
    x.iter()
        .enumerate()
        .map(|(i, v)| {
            let f = 2.0 * (PI * cutoff(i).clamp(20.0, 18000.0) / SR).sin();
            for _ in 0..2 {
                let high = *v as f64 - low - damp * band;
                band += f * high;
                low += f * band;
            }
            low as f32
        })
        .collect()
}

fn blep(t: f64, dt: f64) -> f64 {
    if t < dt {
        let t = t / dt;
        t + t - t * t - 1.0
    } else if t > 1.0 - dt {
        let t = (t - 1.0) / dt;
        t * t + t + t + 1.0
    } else {
        0.0
    }
}

/// Serra sem serrilhado (polyBLEP); `freq(i)` permite vibrato e glide.
pub fn saw(n: usize, freq: impl Fn(usize) -> f64, phase0: f64) -> Vec<f32> {
    let mut ph = phase0.fract();
    (0..n)
        .map(|i| {
            let dt = (freq(i) / SR).clamp(1e-6, 0.45);
            let v = 2.0 * ph - 1.0 - blep(ph, dt);
            ph += dt;
            if ph >= 1.0 {
                ph -= 1.0;
            }
            v as f32
        })
        .collect()
}

pub fn square(n: usize, freq: impl Fn(usize) -> f64, pw: f64) -> Vec<f32> {
    let mut ph = 0.0f64;
    (0..n)
        .map(|i| {
            let dt = (freq(i) / SR).clamp(1e-6, 0.45);
            let mut v = if ph < pw { 1.0 } else { -1.0 };
            v += blep(ph, dt);
            v -= blep((ph + 1.0 - pw) % 1.0, dt);
            ph += dt;
            if ph >= 1.0 {
                ph -= 1.0;
            }
            v as f32
        })
        .collect()
}

pub fn sine(n: usize, freq: impl Fn(usize) -> f64) -> Vec<f32> {
    let mut ph = 0.0f64;
    (0..n)
        .map(|i| {
            let v = (2.0 * PI * ph).sin();
            ph += freq(i) / SR;
            v as f32
        })
        .collect()
}

/// Corda dedilhada (Karplus-Strong): violão, pluck, harpa.
pub fn pluck(rng: &mut Rng, f: f64, n: usize, damp: f64, bright: f64) -> Vec<f32> {
    // atraso total do laço = p + fração (passa-tudo) + 0,5 (média de duas amostras)
    let d = (SR / f - 0.5).max(2.0);
    let p = d.floor() as usize;
    let frac = (d - p as f64).max(0.05);
    let c = (1.0 - frac) / (1.0 + frac);
    let mut buf: Vec<f64> = (0..p).map(|_| rng.range(-1.0, 1.0)).collect();
    let mut prev = 0.0;
    for v in buf.iter_mut() {
        // ataque mais escuro (bright baixo) ou mais brilhante
        *v = bright * *v + (1.0 - bright) * prev;
        prev = *v;
    }
    let (mut x1, mut y1) = (0.0f64, 0.0f64);
    let mut out = Vec::with_capacity(n);
    let mut idx = 0usize;
    for _ in 0..n {
        let a = buf[idx];
        out.push(a as f32);
        let avg = damp * 0.5 * (a + buf[(idx + 1) % p]);
        let y = c * avg + x1 - c * y1;
        x1 = avg;
        y1 = y;
        buf[idx] = y;
        idx = (idx + 1) % p;
    }
    out
}

/// FM de dois operadores: piano elétrico (ratio 1), sino (ratio 3.5), marimba (ratio 4).
pub fn fm(n: usize, f: f64, ratio: f64, index: f64, idx_decay: f64, amp_decay: f64) -> Vec<f32> {
    (0..n)
        .map(|i| {
            let t = i as f64 / SR;
            let im = index * (-t / idx_decay).exp();
            let m = (2.0 * PI * f * ratio * t).sin();
            ((2.0 * PI * f * t + im * m).sin() * (-t / amp_decay).exp() * (t / 0.002).min(1.0)) as f32
        })
        .collect()
}

/// Piano simples: harmônicos com queda própria, leve inharmonicidade e martelo.
pub fn piano(rng: &mut Rng, f: f64, n: usize, vel: f64) -> Vec<f32> {
    let mut y = vec![0f32; n];
    let b = 0.0004;
    for h in 1..=10 {
        let hf = f * h as f64 * (1.0 + b * (h * h) as f64).sqrt();
        if hf > 16000.0 {
            break;
        }
        let a = vel / (h as f64).powf(1.1 + 0.3 * (1.0 - vel));
        let dec = (2.2 / (1.0 + 0.45 * h as f64)) * (220.0 / f).powf(0.35);
        let ph = rng.f() * 2.0 * PI;
        for (i, v) in y.iter_mut().enumerate() {
            let t = i as f64 / SR;
            *v += (a * (2.0 * PI * hf * t + ph).sin() * (-t / dec).exp()) as f32;
        }
    }
    let hn = ns(0.012).min(n);
    let ham = hp(&rng.noise(hn), 1500.0);
    for i in 0..hn {
        y[i] += ham[i] * 0.08 * vel as f32 * (1.0 - i as f32 / hn as f32);
    }
    let att = ns(0.003);
    for i in 0..att.min(n) {
        y[i] *= i as f32 / att as f32;
    }
    y
}

/// Reverb estéreo (Freeverb: 8 pentes + 4 passa-tudo por canal).
pub fn reverb(l: &[f32], r: &[f32], room: f64, damp: f64) -> (Vec<f32>, Vec<f32>) {
    const COMBS: [usize; 8] = [1116, 1188, 1277, 1356, 1422, 1491, 1557, 1617];
    const APS: [usize; 4] = [556, 441, 341, 225];
    let k = SR / 44100.0;
    let run = |x: &[f32], spread: usize| -> Vec<f32> {
        let mut combs: Vec<(Vec<f64>, usize, f64)> = COMBS.iter().map(|c| (vec![0.0; ((*c + spread) as f64 * k) as usize], 0, 0.0)).collect();
        let mut aps: Vec<(Vec<f64>, usize)> = APS.iter().map(|a| (vec![0.0; ((*a + spread) as f64 * k) as usize], 0)).collect();
        let fb = 0.7 + 0.28 * room;
        x.iter()
            .map(|v| {
                let inp = *v as f64 * 0.015;
                let mut o = 0.0;
                for (buf, idx, store) in combs.iter_mut() {
                    let y = buf[*idx];
                    *store = y * (1.0 - damp) + *store * damp;
                    buf[*idx] = inp + *store * fb;
                    *idx = (*idx + 1) % buf.len();
                    o += y;
                }
                for (buf, idx) in aps.iter_mut() {
                    let b = buf[*idx];
                    buf[*idx] = o + b * 0.5;
                    o = b - o;
                    *idx = (*idx + 1) % buf.len();
                }
                o as f32
            })
            .collect()
    };
    (run(l, 0), run(r, 23))
}

pub fn peak(x: &[f32]) -> f32 {
    x.iter().fold(0.0f32, |m, v| m.max(v.abs()))
}

/// Saturação suave (tanh) com ganho de entrada.
pub fn drive(x: &mut [f32], g: f32) {
    for v in x.iter_mut() {
        *v = (*v * g).tanh();
    }
}
