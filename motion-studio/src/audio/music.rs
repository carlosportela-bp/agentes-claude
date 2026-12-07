//! Biblioteca de trilhas procedurais: livres de direitos por construção (tudo é síntese feita aqui, sem amostras).
//! Cada estilo tem BPM, progressão e instrumentos próprios; a batida 0 cai em t = 0, então os cortes do vídeo podem
//! cair em múltiplos de 60/BPM. Antes de cada momento-chave a bateria some meio tempo e um riser sobe até ele.
use super::dsp::*;

pub struct Style {
    pub id: &'static str,
    pub nome: &'static str,
    pub bpm: f64,
    pub emocao: &'static str,
    pub tags: &'static [&'static str],
    pub quando: &'static str,
    gen: fn(&mut Song),
}

#[derive(Clone, Copy, PartialEq)]
pub enum Bus {
    Drums,
    Music,
}

pub struct Song {
    pub n: usize,
    pub beat: f64,
    pub rng: Rng,
    pub seed: u64,
    drums: [Vec<f32>; 2],
    music: [Vec<f32>; 2],
    send: [Vec<f32>; 2],
    kicks: Vec<f64>,
    pub keys: Vec<f64>,
    pub pump: f32,
    pub room: f64,
    pub wet: f32,
    pub risers: bool,
    pub drops: bool,
    pub booms: bool,
}

impl Song {
    fn new(total: f64, bpm: f64, seed: u64, keys: &[f64]) -> Song {
        let n = ns(total);
        Song {
            n,
            beat: 60.0 / bpm,
            rng: Rng::new(seed),
            seed,
            drums: [vec![0.0; n], vec![0.0; n]],
            music: [vec![0.0; n], vec![0.0; n]],
            send: [vec![0.0; n], vec![0.0; n]],
            kicks: vec![],
            keys: keys.to_vec(),
            pump: 0.0,
            room: 0.6,
            wet: 0.25,
            risers: true,
            drops: true,
            booms: false,
        }
    }
    pub fn total(&self) -> f64 {
        self.n as f64 / SR
    }
    pub fn beats(&self) -> usize {
        (self.total() / self.beat).ceil() as usize + 1
    }
    pub fn bars(&self) -> usize {
        self.beats().div_ceil(4) + 1
    }
    /// bateria some meio tempo antes de cada momento-chave (o "drop")
    fn gated(&self, t: f64) -> bool {
        self.drops && self.keys.iter().any(|k| t >= k - self.beat * 0.5 && t < *k)
    }
    /// coloca um som em t (s), com ganho, pan (-1..1) e envio ao reverb
    pub fn put(&mut self, bus: Bus, t: f64, x: &[f32], g: f32, pan: f32, rev: f32) {
        if t < -1.0 || bus == Bus::Drums && self.gated(t) {
            return;
        }
        let i0 = (t * SR).round() as i64;
        let a = std::f32::consts::FRAC_PI_4 * (pan.clamp(-1.0, 1.0) + 1.0);
        let (gl, gr) = (g * a.cos() * std::f32::consts::SQRT_2, g * a.sin() * std::f32::consts::SQRT_2);
        let n = self.n as i64;
        let b = if bus == Bus::Drums { &mut self.drums } else { &mut self.music };
        for (j, v) in x.iter().enumerate() {
            let i = i0 + j as i64;
            if i < 0 {
                continue;
            }
            if i >= n {
                break;
            }
            let i = i as usize;
            b[0][i] += v * gl;
            b[1][i] += v * gr;
            if rev > 0.0 {
                self.send[0][i] += v * gl * rev;
                self.send[1][i] += v * gr * rev;
            }
        }
    }
    pub fn kick_at(&mut self, t: f64, x: &[f32], g: f32) {
        if !self.gated(t) {
            self.kicks.push(t);
        }
        self.put(Bus::Drums, t, x, g, 0.0, 0.0);
    }

    fn finish(mut self) -> (Vec<f32>, Vec<f32>) {
        // riser (ruído que abre) no segundo antes de cada momento-chave e um "boom" grave nele
        let keys = self.keys.clone();
        for kt in keys {
            if self.risers {
                let m = ns(1.0).min(ns(kt));
                if m > 10 {
                    let raw = self.rng.noise(m);
                    let mut x = hp(&raw, 1500.0);
                    for (i, v) in x.iter_mut().enumerate() {
                        *v *= (i as f32 / m as f32).powi(2) * 0.18;
                    }
                    let t0 = kt - m as f64 / SR;
                    self.put(Bus::Music, t0, &x, 1.0, 0.0, 0.4);
                }
            }
            if self.booms {
                let b = boom(&mut self.rng);
                self.put(Bus::Music, kt, &b, 0.8, 0.0, 0.5);
            }
        }
        // sidechain: a música abaixa a cada bumbo
        if self.pump > 0.0 && !self.kicks.is_empty() {
            let mut ks = self.kicks.clone();
            ks.sort_by(|a, b| a.partial_cmp(b).unwrap());
            let mut ki = 0usize;
            let tau = self.beat / 9.0;
            for i in 0..self.n {
                let t = i as f64 / SR;
                while ki + 1 < ks.len() && ks[ki + 1] <= t {
                    ki += 1;
                }
                if ks[ki] <= t {
                    let g = 1.0 - self.pump * (-(t - ks[ki]) / tau).exp() as f32;
                    self.music[0][i] *= g;
                    self.music[1][i] *= g;
                }
            }
        }
        let (rl, rr) = reverb(&self.send[0], &self.send[1], self.room, 0.4);
        let mut l = std::mem::take(&mut self.drums[0]);
        let mut r = std::mem::take(&mut self.drums[1]);
        mix_into(&mut l, &self.music[0], 1.0);
        mix_into(&mut r, &self.music[1], 1.0);
        mix_into(&mut l, &rl, self.wet);
        mix_into(&mut r, &rr, self.wet);
        let p = peak(&l).max(peak(&r)).max(1e-6);
        scale(&mut l, 0.8 / p);
        scale(&mut r, 0.8 / p);
        (l, r)
    }
}

// ---------------- acordes ----------------
const MIN: &[i32] = &[0, 3, 7];
const MAJ: &[i32] = &[0, 4, 7];
const M7: &[i32] = &[0, 3, 7, 10];
const MAJ7: &[i32] = &[0, 4, 7, 11];
const DOM7: &[i32] = &[0, 4, 7, 10];
const SUS2: &[i32] = &[0, 2, 7];
const M9: &[i32] = &[0, 3, 7, 10, 14];

fn chord(root: i32, q: &[i32]) -> Vec<f64> {
    q.iter().map(|i| (root + i) as f64).collect()
}

// ---------------- bateria ----------------
pub fn kick(f_end: f64, punch: f64, decay: f64, len: f64) -> Vec<f32> {
    let n = ns(len);
    let mut ph = 0.0;
    let e = env(n, 0.001, decay);
    (0..n)
        .map(|i| {
            let t = i as f64 / SR;
            ph += (f_end + punch * (-t / 0.025).exp()) / SR;
            ((2.0 * std::f64::consts::PI * ph).sin() as f32) * e[i]
        })
        .collect()
}

fn snare(rng: &mut Rng, tone: f64, decay: f64) -> Vec<f32> {
    let n = ns(0.3);
    let mut x = bp(&rng.noise(n), 1200.0, 9000.0);
    mul(&mut x, &env(n, 0.001, decay));
    let mut t = sine(n, |i| tone * (1.0 + 0.5 * (-(i as f64) / SR / 0.01).exp()));
    mul(&mut t, &env(n, 0.001, 0.06));
    mix_into(&mut x, &t, 0.9);
    x
}

fn clap(rng: &mut Rng) -> Vec<f32> {
    let n = ns(0.25);
    let raw = rng.noise(n);
    let mut x = bp(&raw, 900.0, 4000.0);
    let e: Vec<f32> = (0..n)
        .map(|i| {
            let t = i as f64 / SR;
            let burst = [0.0, 0.011, 0.022].iter().map(|o| if t >= *o { (-(t - o) / 0.006).exp() } else { 0.0 }).sum::<f64>();
            let tail = if t >= 0.022 { 0.6 * (-(t - 0.022) / 0.07).exp() } else { 0.0 };
            (burst * 0.7 + tail) as f32
        })
        .collect();
    mul(&mut x, &e);
    x
}

fn hat(rng: &mut Rng, decay: f64, cut: f64) -> Vec<f32> {
    let n = ns((decay * 6.0).max(0.04));
    let mut x = hp(&rng.noise(n), cut);
    mul(&mut x, &env(n, 0.0005, decay));
    x
}

fn shaker(rng: &mut Rng) -> Vec<f32> {
    let n = ns(0.09);
    let mut x = bp(&rng.noise(n), 5000.0, 11000.0);
    mul(&mut x, &env(n, 0.012, 0.03));
    x
}

fn rim(rng: &mut Rng) -> Vec<f32> {
    let n = ns(0.06);
    let mut x = bp(&rng.noise(n), 1500.0, 5000.0);
    mul(&mut x, &env(n, 0.0005, 0.008));
    let mut s = sine(n, |_| 1750.0);
    mul(&mut s, &env(n, 0.0005, 0.012));
    mix_into(&mut x, &s, 0.6);
    x
}

fn tom(rng: &mut Rng, f: f64, decay: f64) -> Vec<f32> {
    let n = ns(decay * 4.0);
    let mut x = sine(n, |i| f * (1.0 + 0.6 * (-(i as f64) / SR / 0.04).exp()));
    mul(&mut x, &env(n, 0.001, decay));
    let mut nz = lp(&rng.noise(n), 1200.0);
    mul(&mut nz, &env(n, 0.001, 0.03));
    mix_into(&mut x, &nz, 0.4);
    x
}

fn boom(rng: &mut Rng) -> Vec<f32> {
    let n = ns(2.2);
    let mut x = sine(n, |i| 38.0 + 70.0 * (-(i as f64) / SR / 0.08).exp());
    mul(&mut x, &env(n, 0.002, 0.7));
    let mut nz = lp(&rng.noise(n), 900.0);
    mul(&mut nz, &env(n, 0.001, 0.25));
    mix_into(&mut x, &nz, 0.5);
    drive(&mut x, 1.6);
    x
}

fn crackle(rng: &mut Rng, n: usize) -> Vec<f32> {
    let mut x = vec![0f32; n];
    let hiss = lp(&rng.noise(n), 5000.0);
    for i in 0..n {
        x[i] = hiss[i] * 0.02;
        if rng.f() < 0.0004 {
            x[i] += rng.range(-1.0, 1.0) as f32 * 0.7;
        }
    }
    hp(&x, 700.0)
}

// ---------------- instrumentos ----------------
fn sub808(f: f64, len: f64, glide_from: Option<f64>) -> Vec<f32> {
    let n = ns(len);
    let gt = 0.06;
    let mut x = sine(n, |i| match glide_from {
        Some(g) => {
            let t = i as f64 / SR;
            if t < gt { g + (f - g) * (t / gt) } else { f }
        }
        None => f,
    });
    mul(&mut x, &adsr(n, 0.003, 0.25, 0.65, 0.08));
    drive(&mut x, 1.8);
    x
}

fn saw_bass(f: f64, len: f64, cut0: f64, cut1: f64, q: f64) -> Vec<f32> {
    let n = ns(len);
    let s = saw(n, |_| f, 0.0);
    let mut sub = sine(n, |_| f);
    let mut x = svf_lp(&s, |i| cut1 + (cut0 - cut1) * (-(i as f64) / SR / 0.06).exp(), q);
    mix_into(&mut x, &sub, 0.6);
    sub.clear();
    mul(&mut x, &adsr(n, 0.004, 0.1, 0.7, 0.03));
    x
}

/// supersaw: 3 serras desafinadas por nota, estéreo, filtro passa-baixa
fn pad(rng: &mut Rng, notes: &[f64], len: f64, cut: f64, att: f64, rel: f64) -> (Vec<f32>, Vec<f32>) {
    let n = ns(len);
    let (mut l, mut r) = (vec![0f32; n], vec![0f32; n]);
    for m in notes {
        let f = note(*m);
        for (k, det) in [0.996, 1.0, 1.004].iter().enumerate() {
            let s = saw(n, |_| f * det, rng.f());
            let g = if k == 1 { 0.5 } else { 0.35 };
            let pan = [0.25f32, 0.5, 0.75][k];
            for i in 0..n {
                l[i] += s[i] * g * (1.0 - pan);
                r[i] += s[i] * g * pan;
            }
        }
    }
    let e = adsr(n, att, 0.2, 0.85, rel);
    let mut l = lp(&l, cut);
    let mut r = lp(&r, cut);
    mul(&mut l, &e);
    mul(&mut r, &e);
    (l, r)
}

fn strings(notes: &[f64], len: f64, cut: f64, att: f64) -> Vec<f32> {
    let n = ns(len);
    let mut x = vec![0f32; n];
    for (k, m) in notes.iter().enumerate() {
        let f = note(*m);
        let vib = 5.2 + k as f64 * 0.3;
        let s = saw(n, |i| f * (1.0 + 0.004 * (2.0 * std::f64::consts::PI * vib * i as f64 / SR).sin()), k as f64 * 0.31);
        mix_into(&mut x, &s, 0.3);
    }
    let mut x = lpo(&x, cut, 3);
    mul(&mut x, &adsr(n, att, 0.3, 0.9, 0.35));
    x
}

fn brass(f: f64, len: f64) -> Vec<f32> {
    let n = ns(len);
    let mut s = saw(n, |_| f, 0.0);
    mix_into(&mut s, &saw(n, |_| f * 1.006, 0.4), 0.8);
    mix_into(&mut s, &saw(n, |_| f * 0.5, 0.2), 0.5);
    let mut x = svf_lp(&s, |i| { let t = i as f64 / SR; 500.0 + 2800.0 * (t / 0.05).min(1.0) * (-(t - 0.05).max(0.0) / 0.25).exp() + 700.0 }, 1.0);
    mul(&mut x, &adsr(n, 0.025, 0.2, 0.7, 0.12));
    x
}

fn synth_pluck(f: f64, len: f64, bright: f64) -> Vec<f32> {
    let n = ns(len);
    let mut s = saw(n, |_| f, 0.0);
    mix_into(&mut s, &square(n, |_| f * 1.003, 0.5), 0.5);
    let mut x = svf_lp(&s, |i| 300.0 + bright * (-(i as f64) / SR / 0.07).exp(), 1.6);
    mul(&mut x, &env(n, 0.002, 0.18));
    x
}

fn organ(f: f64, len: f64) -> Vec<f32> {
    let n = ns(len);
    let mut x = vec![0f32; n];
    for (h, a) in [(1.0, 1.0), (2.0, 0.6), (3.0, 0.35), (4.0, 0.25), (6.0, 0.12), (8.0, 0.08)] {
        mix_into(&mut x, &sine(n, |_| f * h), a);
    }
    mul(&mut x, &adsr(n, 0.004, 0.12, 0.45, 0.06));
    x
}

fn epiano(f: f64, len: f64) -> Vec<f32> {
    let n = ns(len);
    let mut x = fm(n, f, 1.0, 1.4, 0.35, 1.6);
    let t = fm(n, f * 2.0, 7.0, 0.3, 0.05, 0.4);
    mix_into(&mut x, &t, 0.15);
    let e = adsr(n, 0.002, 0.1, 1.0, 0.15);
    mul(&mut x, &e);
    x
}

fn bell(f: f64, len: f64) -> Vec<f32> {
    let n = ns(len);
    fm(n, f, 3.5, 2.2, 0.4, 0.9)
}

fn arp_sq(f: f64, len: f64) -> Vec<f32> {
    let n = ns(len);
    let mut x = square(n, |_| f, 0.5);
    let s2: Vec<f32> = sine(n, |_| f * 2.0);
    for i in 0..n {
        x[i] = x[i] * 0.5 + s2[i] * 0.2;
    }
    let mut x = lp(&x, 3500.0);
    mul(&mut x, &env(n, 0.002, 0.07));
    x
}

/// violão: Karplus-Strong com corpo (leve passa-banda) e palheta
fn guitar(rng: &mut Rng, f: f64, len: f64, bright: f64) -> Vec<f32> {
    let n = ns(len);
    let mut x = pluck(rng, f, n, 0.996, bright);
    let body = bp(&x, 90.0, 5000.0);
    x = body;
    mul(&mut x, &adsr(n, 0.001, 0.0, 1.0, 0.05));
    x
}

// ---------------- os estilos ----------------
fn gen_energia(s: &mut Song) {
    // o tech energético do motor Python (antigo "nerd"): bumbo reto, pad com sidechain, arpejo em semicolcheias
    s.pump = 0.65;
    s.wet = 0.12;
    let prog = [chord(57, MIN), chord(53, MAJ), chord(48, MAJ), chord(55, MAJ)];
    let (beat, bar) = (s.beat, s.beat * 4.0);
    for b in 0..s.bars() {
        let ac = &prog[b % 4];
        let t0 = b as f64 * bar;
        let (l, r) = pad(&mut s.rng, ac, bar + 0.2, 1800.0, 0.05, 0.2);
        s.put(Bus::Music, t0, &l, 0.32, -0.6, 0.2);
        s.put(Bus::Music, t0, &r, 0.32, 0.6, 0.2);
        let notes = [ac[0] + 12.0, ac[1] + 12.0, ac[2] + 12.0, ac[1] + 24.0];
        for k in 0..16 {
            let a = arp_sq(note(notes[k % 4]), beat / 4.0 * 0.9);
            s.put(Bus::Music, t0 + k as f64 * beat / 4.0, &a, 0.22, if k % 2 == 0 { -0.2 } else { 0.2 }, 0.15);
        }
    }
    let kk = kick(48.0, 110.0, 0.11, 0.3);
    for k in 0..s.beats() {
        let t = k as f64 * beat;
        s.kick_at(t, &kk, 0.75);
        let root = prog[(k / 4) % 4][0] - 24.0;
        for half in 0..2 {
            let bs = saw_bass(note(root), beat / 2.0 * 0.9, 900.0, 400.0, 0.9);
            s.put(Bus::Drums, t + (half as f64 + 0.5) * beat / 2.0, &bs, 0.32, 0.0, 0.0);
        }
        if k % 2 == 1 {
            let c = clap(&mut s.rng);
            s.put(Bus::Drums, t, &c, 0.30, 0.05, 0.2);
        }
        for q in 0..4 {
            let h = hat(&mut s.rng, 0.012, 8000.0);
            s.put(Bus::Drums, t + q as f64 * beat / 4.0, &h, if q % 2 == 1 { 0.10 } else { 0.05 }, 0.15, 0.0);
        }
    }
}

fn gen_chill(s: &mut Song) {
    // o pad suave do motor Python (antigo "bed"), com piano elétrico por cima
    s.drops = false;
    s.risers = false;
    s.wet = 0.3;
    let prog = [chord(57, M7), chord(53, MAJ7), chord(48, MAJ7), chord(55, SUS2)];
    let (beat, bar) = (s.beat, s.beat * 4.0);
    for b in 0..s.bars() {
        let ac = &prog[b % 4];
        let t0 = b as f64 * bar;
        let (l, r) = pad(&mut s.rng, ac, bar + 0.3, 900.0, 0.25, 0.3);
        s.put(Bus::Music, t0, &l, 0.3, -0.5, 0.4);
        s.put(Bus::Music, t0, &r, 0.3, 0.5, 0.4);
        for (k, off) in [0.0, 1.5, 2.5].iter().enumerate() {
            let m = ac[(k + b) % ac.len()] + 12.0;
            let ep = epiano(note(m), beat * 1.2);
            s.put(Bus::Music, t0 + off * beat, &ep, 0.16, if k % 2 == 0 { -0.3 } else { 0.3 }, 0.5);
        }
    }
    let kk = kick(45.0, 80.0, 0.12, 0.35);
    for k in 0..s.beats() {
        let t = k as f64 * beat;
        let bt = k % 4;
        let root = prog[(k / 4) % 4][0] - 24.0;
        if bt == 0 || bt == 2 {
            s.kick_at(t, &kk, 0.55);
        }
        if bt != 1 {
            let mut b = sine(ns(0.5), |_| note(root));
            mul(&mut b, &env(ns(0.5), 0.01, 0.25));
            s.put(Bus::Music, t, &b, 0.3, 0.0, 0.0);
        }
        if bt == 1 || bt == 3 {
            let c = rim(&mut s.rng);
            s.put(Bus::Drums, t, &c, 0.16, 0.1, 0.3);
        }
        let h = hat(&mut s.rng, 0.015, 7000.0);
        s.put(Bus::Drums, t + beat / 2.0, &h, 0.08, 0.2, 0.0);
    }
}

fn gen_tech(s: &mut Song) {
    // tech house 128: baixo rolando no contratempo, sino FM em arpejo, palma e chimbal aberto
    s.pump = 0.5;
    s.wet = 0.2;
    let progs = [
        [chord(53, MIN), chord(49, MAJ), chord(56, MAJ), chord(51, MAJ)],
        [chord(53, M7), chord(53, M7), chord(49, MAJ7), chord(51, SUS2)],
    ];
    let prog = progs[(s.seed % 2) as usize].clone();
    let (beat, bar) = (s.beat, s.beat * 4.0);
    let kk = kick(50.0, 130.0, 0.1, 0.28);
    for b in 0..s.bars() {
        let ac = &prog[b % 4];
        let t0 = b as f64 * bar;
        let (l, r) = pad(&mut s.rng, &ac.iter().map(|m| m + 12.0).collect::<Vec<_>>(), bar, 2400.0, 0.4, 0.3);
        s.put(Bus::Music, t0, &l, 0.14, -0.7, 0.4);
        s.put(Bus::Music, t0, &r, 0.14, 0.7, 0.4);
        let pat = [0usize, 2, 1, 2, 0, 3, 1, 2];
        for k in 0..8 {
            if (k + b) % 3 == 2 {
                continue;
            }
            let m = ac[pat[k] % ac.len()] + 24.0;
            let x = bell(note(m), beat * 0.9);
            s.put(Bus::Music, t0 + k as f64 * beat / 2.0 + beat / 4.0, &x, 0.13, if k % 2 == 0 { -0.4 } else { 0.4 }, 0.6);
        }
    }
    for k in 0..s.beats() {
        let t = k as f64 * beat;
        s.kick_at(t, &kk, 0.8);
        let root = prog[(k / 4) % 4][0] - 24.0;
        for q in [1usize, 2, 3] {
            let bs = saw_bass(note(root + if q == 2 { 12.0 } else { 0.0 }), beat / 4.0 * 0.85, 1400.0, 300.0, 2.0);
            s.put(Bus::Drums, t + q as f64 * beat / 4.0, &bs, 0.26, 0.0, 0.0);
        }
        if k % 2 == 1 {
            let c = clap(&mut s.rng);
            s.put(Bus::Drums, t, &c, 0.32, 0.0, 0.35);
        }
        let oh = hat(&mut s.rng, 0.09, 7000.0);
        s.put(Bus::Drums, t + beat / 2.0, &oh, 0.12, -0.2, 0.1);
        for q in [0usize, 1, 3] {
            let h = shaker(&mut s.rng);
            s.put(Bus::Drums, t + q as f64 * beat / 4.0, &h, 0.08, 0.3, 0.0);
        }
    }
}

fn gen_tensao(s: &mut Song) {
    // suspense 90: drone grave, bumbo de coração, tique-taque, cordas em ostinato e um cluster dissonante
    s.wet = 0.35;
    s.room = 0.85;
    s.booms = true;
    let (beat, bar) = (s.beat, s.beat * 4.0);
    let roots = [50.0, 50.0, 46.0, 45.0]; // Ré menor, Sib, Lá
    let total = s.total();
    // drone contínuo
    let n = s.n;
    let mut drone = saw(n, |i| note(38.0) * (1.0 + 0.002 * (i as f64 / SR * 0.3).sin()), 0.0);
    mix_into(&mut drone, &saw(n, |_| note(38.0) * 1.005, 0.5), 0.7);
    mix_into(&mut drone, &sine(n, |_| note(26.0)), 1.2);
    let mut drone = lp(&drone, 320.0);
    for (i, v) in drone.iter_mut().enumerate() {
        *v *= (i as f32 / ns(2.0) as f32).min(1.0);
    }
    s.put(Bus::Music, 0.0, &drone, 0.35, 0.0, 0.3);
    for b in 0..s.bars() {
        let t0 = b as f64 * bar;
        let r = roots[b % 4];
        // ostinato de cordas graves em colcheias
        for k in 0..8 {
            let m = if k % 4 == 3 { r + 1.0 } else { r } - 12.0;
            let x = strings(&[m, m + 12.0], beat / 2.0 * 0.8, 1800.0, 0.01);
            s.put(Bus::Music, t0 + k as f64 * beat / 2.0, &x, 0.2, -0.3, 0.2);
        }
        // cluster agudo dissonante a cada 2 compassos
        if b % 2 == 1 {
            let x = strings(&[r + 24.0, r + 25.0, r + 31.0], bar * 2.0, 3000.0, 1.2);
            s.put(Bus::Music, t0, &x, 0.08, 0.5, 0.7);
        }
    }
    let hb = kick(42.0, 60.0, 0.16, 0.4);
    for k in 0..s.beats() {
        let t = k as f64 * beat;
        if k % 2 == 0 {
            s.kick_at(t, &hb, 0.7);
            s.kick_at(t + 0.18, &hb, 0.45);
        }
        let tk = rim(&mut s.rng);
        s.put(Bus::Drums, t, &tk, 0.1, if k % 2 == 0 { -0.6 } else { 0.6 }, 0.2);
        if t > total * 0.4 {
            let h = hat(&mut s.rng, 0.01, 9000.0);
            s.put(Bus::Drums, t + beat / 2.0, &h, 0.05, 0.3, 0.0);
        }
    }
}

fn gen_hype(s: &mut Song) {
    // trap 140 (meio tempo): 808 com glide, caixa no 3, chimbal com rolos, melodia de sino escura
    s.wet = 0.18;
    let prog = [chord(48, MIN), chord(44, MAJ), chord(41, MIN), chord(43, MAJ)];
    let (beat, bar) = (s.beat, s.beat * 4.0);
    let kk = kick(46.0, 140.0, 0.09, 0.25);
    let mel = [0usize, 2, 1, 2, 0, 1, 2, 1];
    for b in 0..s.bars() {
        let ac = &prog[b % 4];
        let t0 = b as f64 * bar;
        // 808 nos tempos do bumbo
        for (k, (pos, len)) in [(0.0, 1.4), (1.5, 0.45), (2.5, 1.4)].iter().enumerate() {
            let f = note(ac[0] - 12.0);
            let g = if k == 1 { Some(f * 1.5) } else { None };
            let x = sub808(f, len * beat, g);
            s.put(Bus::Drums, t0 + pos * beat, &x, 0.45, 0.0, 0.0);
            s.kick_at(t0 + pos * beat, &kk, 0.55);
        }
        let sn = snare(&mut s.rng, 190.0, 0.12);
        s.put(Bus::Drums, t0 + 2.0 * beat, &sn, 0.4, 0.0, 0.25);
        let cl = clap(&mut s.rng);
        s.put(Bus::Drums, t0 + 2.0 * beat, &cl, 0.25, 0.0, 0.3);
        // chimbal em colcheias com rolos em tercinas no fim do compasso
        for q in 0..8 {
            let h = hat(&mut s.rng, 0.01, 8500.0);
            s.put(Bus::Drums, t0 + q as f64 * beat / 2.0, &h, 0.12, 0.2, 0.0);
        }
        if b % 2 == 1 {
            for q in 0..6 {
                let h = hat(&mut s.rng, 0.006, 9000.0);
                s.put(Bus::Drums, t0 + 3.0 * beat + q as f64 * beat / 6.0, &h, 0.09, -0.2, 0.0);
            }
        }
        for k in 0..8 {
            if k % 3 == 2 {
                continue;
            }
            let m = ac[mel[k] % ac.len()] + 24.0;
            let x = bell(note(m), beat * 0.8);
            s.put(Bus::Music, t0 + k as f64 * beat / 2.0, &x, 0.12, 0.25, 0.5);
        }
        let (l, r) = pad(&mut s.rng, &ac.iter().map(|m| m + 12.0).collect::<Vec<_>>(), bar, 1200.0, 0.3, 0.3);
        s.put(Bus::Music, t0, &l, 0.12, -0.7, 0.4);
        s.put(Bus::Music, t0, &r, 0.12, 0.7, 0.4);
    }
}

fn gen_epica(s: &mut Song) {
    // trailer 100: tambores graves em ostinato, cordas em colcheias, metais em cada troca de acorde, impacto nos momentos-chave
    s.wet = 0.35;
    s.room = 0.9;
    s.booms = true;
    let prog = [chord(50, MIN), chord(46, MAJ), chord(53, MAJ), chord(48, MAJ)];
    let (beat, bar) = (s.beat, s.beat * 4.0);
    for b in 0..s.bars() {
        let ac = &prog[b % 4];
        let t0 = b as f64 * bar;
        for k in 0..8 {
            let m = ac[[0usize, 0, 1, 0, 2, 0, 1, 0][k] % ac.len()] - 12.0;
            let x = strings(&[m, m + 12.0], beat / 2.0 * 0.85, 2600.0, 0.008);
            s.put(Bus::Music, t0 + k as f64 * beat / 2.0, &x, 0.22, -0.3, 0.3);
        }
        let x = strings(&ac.iter().map(|m| m + 12.0).collect::<Vec<_>>(), bar, 3200.0, 0.4);
        s.put(Bus::Music, t0, &x, 0.13, 0.4, 0.6);
        for (i, m) in ac.iter().enumerate() {
            let x = brass(note(m - 12.0 + if i == 0 { 0.0 } else { 12.0 }), beat * 1.5);
            s.put(Bus::Music, t0, &x, 0.13, (i as f32 - 1.0) * 0.3, 0.5);
        }
        // taiko: 1, 2e, 3, 4 e 4e
        for (pos, f, g) in [(0.0, 55.0, 0.8), (1.5, 70.0, 0.5), (2.0, 55.0, 0.7), (3.0, 85.0, 0.5), (3.5, 70.0, 0.55)] {
            let x = tom(&mut s.rng, f, 0.35);
            s.kick_at(t0 + pos * beat, &x, g);
        }
        if b % 2 == 1 {
            let sn = snare(&mut s.rng, 160.0, 0.2);
            s.put(Bus::Drums, t0 + 3.0 * beat, &sn, 0.3, 0.0, 0.6);
        }
    }
}

fn gen_lofi(s: &mut Song) {
    // lo-fi 85: bateria com swing, piano elétrico em acordes de sétima, chiado de vinil
    s.drops = false;
    s.risers = false;
    s.wet = 0.25;
    let prog = [chord(53, MAJ7), chord(52, M7), chord(50, M7), chord(48, MAJ7)];
    let (beat, bar) = (s.beat, s.beat * 4.0);
    let swing = beat * 0.08;
    let kk = kick(50.0, 70.0, 0.12, 0.3);
    for b in 0..s.bars() {
        let ac = &prog[b % 4];
        let t0 = b as f64 * bar;
        for (k, off) in [0.0, 1.75, 2.5].iter().enumerate() {
            for (i, m) in ac.iter().enumerate() {
                let ep = epiano(note(m + if k == 2 { 12.0 } else { 0.0 }), beat * if k == 0 { 1.7 } else { 0.7 });
                s.put(Bus::Music, t0 + off * beat + i as f64 * 0.012, &ep, 0.09, (i as f32 - 1.5) * 0.2, 0.4);
            }
        }
        let bass = sine(ns(beat * 1.8), |_| note(ac[0] - 24.0));
        let mut bass = bass;
        let e = adsr(bass.len(), 0.01, 0.2, 0.7, 0.1);
        mul(&mut bass, &e);
        s.put(Bus::Music, t0, &bass, 0.4, 0.0, 0.0);
        s.put(Bus::Music, t0 + 2.5 * beat, &bass[..bass.len() / 2], 0.3, 0.0, 0.0);
        for (pos, kind) in [(0.0, 0), (1.0, 1), (1.75, 0), (2.25, 0), (3.0, 1)] {
            let t = t0 + pos * beat + if (pos * 2.0) % 2.0 != 0.0 { swing } else { 0.0 };
            if kind == 0 {
                s.kick_at(t, &kk, 0.6);
            } else {
                let sn = snare(&mut s.rng, 200.0, 0.08);
                s.put(Bus::Drums, t, &sn, 0.25, 0.0, 0.3);
            }
        }
        for q in 0..8 {
            let t = t0 + q as f64 * beat / 2.0 + if q % 2 == 1 { swing } else { 0.0 };
            let h = hat(&mut s.rng, 0.02, 6000.0);
            s.put(Bus::Drums, t, &h, if q % 2 == 1 { 0.06 } else { 0.09 }, 0.25, 0.0);
        }
    }
    let n = s.n;
    let c = crackle(&mut s.rng, n);
    s.put(Bus::Music, 0.0, &c, 0.5, 0.0, 0.0);
}

fn gen_house(s: &mut Song) {
    // deep house 124 "luxo": bumbo macio, shaker, acordes de órgão no contratempo, sub e pad aéreo
    s.pump = 0.4;
    s.wet = 0.28;
    let prog = [chord(57, M9), chord(50, M9), chord(55, DOM7), chord(48, MAJ7)];
    let (beat, bar) = (s.beat, s.beat * 4.0);
    let kk = kick(47.0, 90.0, 0.13, 0.35);
    for b in 0..s.bars() {
        let ac = &prog[b % 4];
        let t0 = b as f64 * bar;
        let (l, r) = pad(&mut s.rng, &ac.iter().map(|m| m + 12.0).collect::<Vec<_>>(), bar, 1600.0, 0.6, 0.5);
        s.put(Bus::Music, t0, &l, 0.1, -0.8, 0.6);
        s.put(Bus::Music, t0, &r, 0.1, 0.8, 0.6);
        for pos in [0.5, 1.5, 2.75, 3.5] {
            for (i, m) in ac.iter().enumerate().skip(1) {
                let o = organ(note(*m), beat * 0.4);
                s.put(Bus::Music, t0 + pos * beat, &o, 0.07, (i as f32 - 2.0) * 0.25, 0.5);
            }
        }
        for (pos, len) in [(0.0, 0.7), (0.75, 0.2), (1.5, 0.5), (2.5, 0.7), (3.25, 0.4)] {
            let x = sub808(note(ac[0] - 24.0), len * beat, None);
            s.put(Bus::Music, t0 + pos * beat, &x, 0.35, 0.0, 0.0);
        }
    }
    for k in 0..s.beats() {
        let t = k as f64 * beat;
        s.kick_at(t, &kk, 0.65);
        for q in 0..4 {
            let sh = shaker(&mut s.rng);
            s.put(Bus::Drums, t + q as f64 * beat / 4.0, &sh, if q == 2 { 0.12 } else { 0.06 }, 0.35, 0.0);
        }
        if k % 2 == 1 {
            let c = clap(&mut s.rng);
            s.put(Bus::Drums, t, &c, 0.2, -0.05, 0.5);
        }
        let oh = hat(&mut s.rng, 0.07, 8000.0);
        s.put(Bus::Drums, t + beat / 2.0, &oh, 0.07, -0.3, 0.1);
    }
}

fn gen_pop(s: &mut Song) {
    // pop acústico 110 otimista: violão dedilhado, palmas no 2 e 4, baixo, sino no alto
    s.wet = 0.2;
    s.drops = true;
    let prog = [chord(48, MAJ), chord(43, MAJ), chord(45, MIN), chord(41, MAJ)];
    let (beat, bar) = (s.beat, s.beat * 4.0);
    let kk = kick(52.0, 90.0, 0.1, 0.3);
    // batida: B . B C . C B C (B = baixo pra cima, C = cima pra baixo) em colcheias
    let strum = [(0.0, 1.0, true), (1.0, 0.6, true), (1.5, 0.5, false), (2.5, 0.6, false), (3.0, 0.8, true), (3.5, 0.5, false)];
    for b in 0..s.bars() {
        let ac = &prog[b % 4];
        let t0 = b as f64 * bar;
        let voicing: Vec<f64> = vec![ac[0], ac[1], ac[2], ac[0] + 12.0, ac[1] + 12.0, ac[2] + 12.0];
        for (pos, vel, down) in strum {
            let order: Vec<usize> = if down { (0..6).collect() } else { (0..6).rev().collect() };
            for (k, i) in order.iter().enumerate() {
                let g = guitar(&mut s.rng, note(voicing[*i]), beat * 1.6, 0.6);
                s.put(Bus::Music, t0 + pos * beat + k as f64 * 0.009, &g, 0.13 * vel as f32, (*i as f32 - 2.5) * 0.15, 0.3);
            }
        }
        for (pos, m) in [(0.0, ac[0]), (1.5, ac[0]), (2.0, ac[2] - 12.0), (3.0, ac[0])] {
            let x = saw_bass(note(m - 12.0), beat * 0.9, 700.0, 350.0, 0.8);
            s.put(Bus::Music, t0 + pos * beat, &x, 0.28, 0.0, 0.0);
        }
        if b % 2 == 0 {
            for (k, m) in [ac[2] + 24.0, ac[1] + 24.0].iter().enumerate() {
                let x = bell(note(*m), beat * 1.5);
                s.put(Bus::Music, t0 + (k as f64 * 2.0 + 0.5) * beat, &x, 0.06, 0.4, 0.6);
            }
        }
    }
    for k in 0..s.beats() {
        let t = k as f64 * beat;
        if k % 4 == 0 || k % 4 == 2 {
            s.kick_at(t, &kk, 0.6);
        }
        if k % 2 == 1 {
            let c = clap(&mut s.rng);
            s.put(Bus::Drums, t, &c, 0.28, 0.0, 0.3);
        }
        let sh = shaker(&mut s.rng);
        s.put(Bus::Drums, t + beat / 2.0, &sh, 0.08, 0.3, 0.0);
    }
}

fn gen_funk(s: &mut Song) {
    // funk BR 130: padrão "tamborzão" (bumbo e tambores sincopados), 808, estalo e um stab de sintetizador
    s.wet = 0.12;
    s.pump = 0.3;
    let prog = [chord(52, MIN), chord(52, MIN), chord(48, MAJ), chord(50, MAJ)];
    let (beat, bar) = (s.beat, s.beat * 4.0);
    let kk = kick(50.0, 150.0, 0.09, 0.25);
    let k16 = beat / 4.0;
    for b in 0..s.bars() {
        let ac = &prog[b % 4];
        let t0 = b as f64 * bar;
        // bumbo: x..x..x...x..x.. (semicolcheias)
        for step in [0usize, 3, 6, 10, 13] {
            s.kick_at(t0 + step as f64 * k16, &kk, 0.75);
            let x = sub808(note(ac[0] - 24.0), k16 * 2.6, None);
            s.put(Bus::Drums, t0 + step as f64 * k16, &x, 0.3, 0.0, 0.0);
        }
        for step in [2usize, 5, 8, 11, 14] {
            let f = if step % 2 == 0 { 180.0 } else { 140.0 };
            let x = tom(&mut s.rng, f, 0.08);
            s.put(Bus::Drums, t0 + step as f64 * k16, &x, 0.35, if step % 2 == 0 { -0.3 } else { 0.3 }, 0.1);
        }
        for step in [4usize, 12] {
            let sn = snare(&mut s.rng, 230.0, 0.07);
            s.put(Bus::Drums, t0 + step as f64 * k16, &sn, 0.35, 0.0, 0.2);
        }
        for q in 0..16 {
            if q % 2 == 1 {
                let h = hat(&mut s.rng, 0.008, 9000.0);
                s.put(Bus::Drums, t0 + q as f64 * k16, &h, 0.07, 0.3, 0.0);
            }
        }
        for step in [0usize, 7, 10] {
            for m in ac {
                let x = synth_pluck(note(m + 12.0), k16 * 1.6, 3500.0);
                s.put(Bus::Music, t0 + step as f64 * k16, &x, 0.08, 0.0, 0.3);
            }
        }
    }
}

fn gen_inspira(s: &mut Song) {
    // inspirador 80: piano em arpejo, cordas que crescem e um bumbo leve que entra depois do começo
    s.wet = 0.4;
    s.room = 0.8;
    s.drops = false;
    let prog = [chord(48, MAJ), chord(45, MIN), chord(41, MAJ), chord(43, MAJ)];
    let (beat, bar) = (s.beat, s.beat * 4.0);
    let total = s.total();
    let kk = kick(48.0, 60.0, 0.14, 0.35);
    for b in 0..s.bars() {
        let ac = &prog[b % 4];
        let t0 = b as f64 * bar;
        let grow = (t0 / total.max(1.0)).min(1.0) as f32;
        let arp = [ac[0], ac[1] + 12.0, ac[2] + 12.0, ac[0] + 24.0, ac[2] + 12.0, ac[1] + 12.0, ac[0] + 12.0, ac[2]];
        for (k, m) in arp.iter().enumerate() {
            let x = piano(&mut s.rng, note(*m), ns(beat * 2.5), 0.55 + 0.1 * (k == 0) as i32 as f64);
            s.put(Bus::Music, t0 + k as f64 * beat / 2.0, &x, 0.16, (k as f32 / 7.0 - 0.5) * 0.6, 0.5);
        }
        let lo = piano(&mut s.rng, note(ac[0] - 12.0), ns(bar), 0.6);
        s.put(Bus::Music, t0, &lo, 0.2, -0.2, 0.4);
        let st = strings(&ac.iter().map(|m| m + 12.0).collect::<Vec<_>>(), bar + 0.2, 2200.0, 0.6);
        s.put(Bus::Music, t0, &st, 0.05 + 0.12 * grow, 0.3, 0.6);
        if t0 >= bar * 2.0 {
            for pos in [0.0, 2.0] {
                s.kick_at(t0 + pos * beat, &kk, 0.35 + 0.25 * grow);
            }
            let sh = shaker(&mut s.rng);
            for q in 0..4 {
                s.put(Bus::Drums, t0 + (q as f64 + 0.5) * beat, &sh, 0.05 * grow, 0.3, 0.1);
            }
        }
    }
}

pub const STYLES: &[Style] = &[
    Style { id: "energia", nome: "Tech energético", bpm: 120.0, emocao: "energia, empolgação, novidade",
        tags: &["energia", "energético", "empolgação", "tecnologia", "tech", "tutorial", "produto", "app", "padrão", "rápido"],
        quando: "Padrão da casa. Tutorial, produto digital, app, explicação com ritmo.", gen: gen_energia },
    Style { id: "chill", nome: "Chill suave", bpm: 96.0, emocao: "calma, leveza, confiança",
        tags: &["calma", "calmo", "leve", "chill", "suave", "relaxado", "bem-estar", "editorial", "elegante"],
        quando: "Fala mais longa, depoimento, assunto delicado, estilo editorial.", gen: gen_chill },
    Style { id: "tech", nome: "Tech house", bpm: 128.0, emocao: "modernidade, foco, velocidade",
        tags: &["moderno", "tech", "startup", "ia", "inteligência artificial", "futuro", "velocidade", "foco", "dados"],
        quando: "IA, SaaS, automação, números subindo, demo de produto.", gen: gen_tech },
    Style { id: "tensao", nome: "Tensão", bpm: 90.0, emocao: "suspense, problema, urgência, medo de perder",
        tags: &["tensão", "suspense", "problema", "dor", "erro", "urgência", "medo", "alerta", "segredo", "mistério"],
        quando: "Gancho de problema/dor, 'o erro que todo mundo comete', antes da virada.", gen: gen_tensao },
    Style { id: "hype", nome: "Trap hype", bpm: 140.0, emocao: "ousadia, atitude, resultado",
        tags: &["hype", "atitude", "ousado", "trap", "resultado", "dinheiro", "conquista", "jovem", "street"],
        quando: "Resultado forte, antes/depois, público jovem, prova de ganho.", gen: gen_hype },
    Style { id: "epica", nome: "Épica", bpm: 100.0, emocao: "grandeza, superação, transformação",
        tags: &["épico", "épica", "grandeza", "superação", "transformação", "lançamento", "trailer", "virada", "poder"],
        quando: "Lançamento, virada de chave, grande revelação, trailer.", gen: gen_epica },
    Style { id: "lofi", nome: "Lo-fi", bpm: 85.0, emocao: "aconchego, estudo, rotina",
        tags: &["lofi", "lo-fi", "estudo", "rotina", "aconchego", "nostalgia", "café", "bastidores", "dia a dia"],
        quando: "Estudo, rotina, bastidores, conteúdo de educação tranquilo.", gen: gen_lofi },
    Style { id: "house", nome: "Deep house luxo", bpm: 124.0, emocao: "sofisticação, premium, desejo",
        tags: &["luxo", "premium", "sofisticado", "elegante", "moda", "beleza", "imóvel", "desejo", "estilo"],
        quando: "Marca premium, moda, beleza, imóveis, produto de desejo.", gen: gen_house },
    Style { id: "pop", nome: "Pop acústico", bpm: 110.0, emocao: "alegria, otimismo, proximidade",
        tags: &["alegria", "alegre", "otimismo", "feliz", "família", "pessoal", "acústico", "comunidade", "gratidão"],
        quando: "História pessoal, comunidade, família, comida, algo que dá alegria.", gen: gen_pop },
    Style { id: "funk", nome: "Funk BR", bpm: 130.0, emocao: "irreverência, humor, Brasil",
        tags: &["funk", "brasil", "humor", "irreverente", "engraçado", "meme", "festa", "dança", "viral"],
        quando: "Humor, meme, público brasileiro jovem, trend.", gen: gen_funk },
    Style { id: "inspira", nome: "Inspirador", bpm: 80.0, emocao: "emoção, propósito, esperança",
        tags: &["inspirador", "emoção", "emocionante", "propósito", "esperança", "sonho", "história", "depoimento", "missão"],
        quando: "Depoimento emocionante, propósito da marca, história de superação.", gen: gen_inspira },
];

pub fn find(id: &str) -> Option<&'static Style> {
    let id = id.trim().to_lowercase();
    let alias = match id.as_str() {
        "nerd" | "auto" | "" => "energia",
        "bed" | "calmo" => "chill",
        "tensão" => "tensao",
        "épica" | "epico" | "épico" => "epica",
        "lo-fi" => "lofi",
        "luxo" | "luxury" => "house",
        "warm" | "acustico" | "acústico" => "pop",
        "inspirador" => "inspira",
        x => x,
    };
    STYLES.iter().find(|s| s.id == alias)
}

/// Estilo mais perto de um BPM (para MUSIC = "auto" com MV.bpm diferente de 120).
pub fn by_bpm(bpm: f64) -> &'static Style {
    STYLES.iter().min_by(|a, b| (a.bpm - bpm).abs().partial_cmp(&(b.bpm - bpm).abs()).unwrap()).unwrap()
}

/// Ordena os estilos pela emoção pedida (palavras do roteiro ou do briefing).
pub fn rank(query: &str) -> Vec<(&'static Style, usize)> {
    // palavra inteira: "ia" não casa com "família"; tags de duas palavras casam como expressão
    let norm: String = query.to_lowercase().chars().map(|c| if c.is_alphanumeric() || c == '-' { c } else { ' ' }).collect();
    let q = format!(" {} ", norm.split_whitespace().collect::<Vec<_>>().join(" "));
    let has = |t: &str| q.contains(&format!(" {t} "));
    let mut v: Vec<(&Style, usize)> = STYLES
        .iter()
        .map(|s| {
            let score = s.tags.iter().filter(|t| has(t)).count() * 3 + s.emocao.split(", ").filter(|t| has(t)).count() * 2 + usize::from(has(s.id));
            (s, score)
        })
        .collect();
    v.sort_by(|a, b| b.1.cmp(&a.1));
    v
}

/// Gera a trilha: (esquerdo, direito) com pico 0,8.
pub fn generate(style: &Style, total: f64, seed: u64, keys: &[f64]) -> (Vec<f32>, Vec<f32>) {
    let mut s = Song::new(total, style.bpm, seed, keys);
    (style.gen)(&mut s);
    s.finish()
}
