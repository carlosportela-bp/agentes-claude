//! Testes que não precisam de navegador nem de ffmpeg (cargo test).
use crate::audio::{dsp, music};
use crate::render::pops;
use image::GrayImage;

fn flat(v: u8) -> GrayImage {
    GrayImage::from_pixel(68, 120, image::Luma([v]))
}

#[test]
fn pulo_de_um_quadro_e_detectado() {
    let f = vec![flat(10), flat(10), flat(200), flat(10), flat(10)];
    assert_eq!(pops(&f, 30), vec![0.07]);
}

#[test]
fn corte_normal_nao_e_pulo() {
    let f = vec![flat(10), flat(10), flat(200), flat(200), flat(200)];
    assert!(pops(&f, 30).is_empty());
}

#[test]
fn ha_pelo_menos_8_trilhas_com_bpm_distintos() {
    assert!(music::STYLES.len() >= 8);
    let mut bpms: Vec<i64> = music::STYLES.iter().map(|s| s.bpm as i64).collect();
    bpms.sort();
    bpms.dedup();
    assert!(bpms.len() >= 8, "BPMs: {bpms:?}");
    for want in [90, 100, 120, 128, 140] {
        assert!(bpms.contains(&want), "falta {want} BPM");
    }
}

#[test]
fn apelidos_antigos_continuam_valendo() {
    assert_eq!(music::find("auto").unwrap().id, "energia");
    assert_eq!(music::find("nerd").unwrap().id, "energia");
    assert_eq!(music::find("tensão").unwrap().id, "tensao");
    assert_eq!(music::by_bpm(127.0).id, "tech");
}

#[test]
fn emocao_escolhe_a_trilha() {
    assert_eq!(music::rank("vídeo de suspense sobre o erro que todo mundo comete")[0].0.id, "tensao");
    assert_eq!(music::rank("marca premium de beleza, sofisticado")[0].0.id, "house");
    assert_eq!(music::rank("lançamento épico, grande virada")[0].0.id, "epica");
}

#[test]
fn toda_trilha_gera_som_na_duracao_certa() {
    for s in music::STYLES {
        let (l, r) = music::generate(s, 6.0, 7, &[3.0]);
        assert_eq!(l.len(), dsp::ns(6.0), "{}", s.id);
        assert_eq!(r.len(), l.len());
        let p = dsp::peak(&l).max(dsp::peak(&r));
        assert!(p > 0.5 && p <= 0.81, "{} pico {p}", s.id);
        assert!(l.iter().all(|v| v.is_finite()), "{} tem NaN", s.id);
        // som espalhado pelo tempo todo (não só no começo)
        let n = l.len();
        let rms = |a: usize, b: usize| (l[a..b].iter().map(|v| v * v).sum::<f32>() / (b - a) as f32).sqrt();
        assert!(rms(n / 2, n) > 0.01, "{} quieta na segunda metade", s.id);
    }
}

#[test]
fn trilhas_sao_deterministicas() {
    let s = music::find("tech").unwrap();
    let (a, _) = music::generate(s, 3.0, 11, &[]);
    let (b, _) = music::generate(s, 3.0, 11, &[]);
    assert_eq!(a, b);
}

#[test]
fn tamanho_da_pagina() {
    let d = std::env::temp_dir().join("ms-teste-tamanho.html");
    std::fs::write(&d, "<script>window.WIDTH = 1921; window.HEIGHT=1080;</script>").unwrap();
    assert_eq!(crate::page::page_size(&d), (1920, 1080));
    std::fs::write(&d, "<p>sem tamanho</p>").unwrap();
    assert_eq!(crate::page::page_size(&d), (1080, 1920));
    let _ = std::fs::remove_file(&d);
}

#[test]
fn grade_de_batidas() {
    let v = crate::off_beat(&[0.5, 1.0, 1.26, 2.4], 0.5, 0.0, 30.0);
    let fora: Vec<f64> = v.iter().map(|x| x["corte"].as_f64().unwrap()).collect();
    assert_eq!(fora, vec![2.4]);
}

#[test]
fn emocao_usa_palavra_inteira() {
    // "ia" (tech) não pode pontuar por causa de "família" ou "história"
    let r = music::rank("história de família");
    let tech = r.iter().find(|(s, _)| s.id == "tech").unwrap().1;
    assert_eq!(tech, 0);
    assert_eq!(music::rank("vídeo sobre ia no trabalho")[0].0.id, "tech");
}

#[test]
fn musica_de_terceiro_so_com_registro() {
    let d = std::env::temp_dir().join("ms-teste-licenca");
    std::fs::create_dir_all(&d).unwrap();
    std::fs::write(d.join("LICENCAS.md"), "| arquivo | autor |\n|---|---|\n| livre.mp3 | Fulano | CC0 |\n").unwrap();
    assert!(crate::audio::mix::licensed(&d.join("livre.mp3")));
    assert!(!crate::audio::mix::licensed(&d.join("pirata.mp3")));
    let _ = std::fs::remove_dir_all(&d);
}

#[test]
fn refaz_fatia_quando_navegador_cai_ou_trava() {
    use crate::render::browser_lost;
    assert!(browser_lost("navegador caiu: IO error"));
    assert!(browser_lost("o navegador não respondeu a Page.captureScreenshot em 120 s"));
    assert!(browser_lost("enviar ao navegador: broken pipe"));
    assert!(browser_lost("o navegador C:/x/chrome.exe não respondeu em 30 s"));
    assert!(browser_lost("conexão com o navegador: recusada"));
    assert!(browser_lost("Page.captureScreenshot: Target closed"));
    assert!(!browser_lost("ffmpeg (fatia 3) falhou: sem espaço"));
    assert!(!browser_lost("o ffmpeg fechou a entrada"));
    assert!(!browser_lost("JS: seu navegador não suporta isso"));
    assert!(browser_lost("o navegador C:/ffmpeg/chrome.exe não respondeu em 30 s"));
    assert!(!browser_lost("ffmpeg (fatia 2) falhou: C:/navegador/saida.mp4: sem espaço"));
    assert!(!browser_lost("não abri o navegador C:/x/chrome.exe: arquivo não encontrado"));
}
