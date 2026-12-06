//! Folhas de contato: stills em linhas (8 por linha em pé, 4 deitado) e tiras de transição (uma linha por corte).
use crate::util::{data_dir, e, R};
use ab_glyph::{Font, FontVec, PxScale, ScaleFont};
use image::{imageops::FilterType, Rgb, RgbImage};
use std::path::Path;
use std::sync::OnceLock;

fn font() -> Option<&'static FontVec> {
    static F: OnceLock<Option<FontVec>> = OnceLock::new();
    F.get_or_init(|| {
        for f in ["SpaceGrotesk-VF.ttf", "Inter-VF.ttf", "Montserrat-ExtraBold.ttf"] {
            if let Ok(b) = std::fs::read(data_dir().join("fonts").join(f)) {
                if let Ok(fv) = FontVec::try_from_vec(b) {
                    return Some(fv);
                }
            }
        }
        None
    })
    .as_ref()
}

pub fn text(img: &mut RgbImage, x: i32, y: i32, size: f32, color: [u8; 3], txt: &str) {
    let Some(f) = font() else { return };
    let sf = f.as_scaled(PxScale::from(size));
    let mut pen = x as f32;
    let base = y as f32 + sf.ascent();
    for ch in txt.chars() {
        let g = sf.scaled_glyph(ch);
        let adv = sf.h_advance(g.id);
        let g = ab_glyph::Glyph { position: ab_glyph::point(pen, base), ..g };
        if let Some(og) = f.outline_glyph(g) {
            let bb = og.px_bounds();
            og.draw(|gx, gy, cov| {
                let px = bb.min.x as i32 + gx as i32;
                let py = bb.min.y as i32 + gy as i32;
                if px >= 0 && py >= 0 && (px as u32) < img.width() && (py as u32) < img.height() {
                    let p = img.get_pixel_mut(px as u32, py as u32);
                    for c in 0..3 {
                        p.0[c] = (p.0[c] as f32 * (1.0 - cov) + color[c] as f32 * cov) as u8;
                    }
                }
            });
        }
        pen += adv;
    }
}

fn save(img: &RgbImage, out: &Path) -> R<()> {
    if let Some(d) = out.parent() {
        std::fs::create_dir_all(d).ok();
    }
    img.save(out).map_err(e(&format!("salvar {}", out.display())))
}

pub fn contact_sheet(frames: &[RgbImage], labels: &[String], out: &Path) -> R<()> {
    let (fw, fh) = frames.first().map(|f| (f.width(), f.height())).unwrap_or((1080, 1920));
    let vertical = fh >= fw;
    let (tw, th) = if vertical { (360, (360.0 * fh as f64 / fw as f64).round() as u32) } else { (640, (640.0 * fh as f64 / fw as f64).round() as u32) };
    let per_row = if vertical { 8 } else { 4 };
    let rows = frames.len().div_ceil(per_row) as u32;
    let cols = per_row.min(frames.len().max(1)) as u32;
    let mut sheet = RgbImage::from_pixel(cols * (tw + 16) + 16, rows * (th + 60) + 4, Rgb([24, 24, 28]));
    for (i, (f, lab)) in frames.iter().zip(labels).enumerate() {
        let x = 16 + (i % per_row) as u32 * (tw + 16);
        let y = (i / per_row) as u32 * (th + 60);
        let t = image::imageops::resize(f, tw, th, FilterType::Triangle);
        image::imageops::replace(&mut sheet, &t, x as i64, (y + 44) as i64);
        text(&mut sheet, x as i32, y as i32 + 12, 24.0, [230, 230, 230], lab);
    }
    save(&sheet, out)
}

pub fn strips_sheet(rows: &[(f64, Vec<RgbImage>)], k: usize, tw: u32, th: u32, out: &Path) -> R<()> {
    let n = 2 * k + 1;
    let mut sheet = RgbImage::from_pixel(n as u32 * (tw + 4) + 70, rows.len() as u32 * (th + 8) + 8, Rgb([24, 24, 28]));
    for (r, (c, fr)) in rows.iter().enumerate() {
        let y = 8 + r as u32 * (th + 8);
        text(&mut sheet, 6, (y + th / 2) as i32 - 10, 18.0, [255, 220, 90], &format!("{c:.2}s"));
        for (j, f) in fr.iter().enumerate() {
            let x = 70 + j as u32 * (tw + 4);
            image::imageops::replace(&mut sheet, f, x as i64, y as i64);
            if j == k {
                for d in 1..=2u32 {
                    let (x0, y0, x1, y1) = (x.saturating_sub(d), y.saturating_sub(d), (x + tw - 1 + d).min(sheet.width() - 1), (y + th - 1 + d).min(sheet.height() - 1));
                    for xx in x0..=x1 {
                        sheet.put_pixel(xx, y0, Rgb([255, 220, 90]));
                        sheet.put_pixel(xx, y1, Rgb([255, 220, 90]));
                    }
                    for yy in y0..=y1 {
                        sheet.put_pixel(x0, yy, Rgb([255, 220, 90]));
                        sheet.put_pixel(x1, yy, Rgb([255, 220, 90]));
                    }
                }
            }
        }
    }
    save(&sheet, out)
}
