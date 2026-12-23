//! Detects visible repetition (tiling) in a texture map.
//!
//! The map is reduced to at most `ANALYSIS_SIZE` pixels, high-passed so only detail counts,
//! and its normalized autocorrelation is computed with FFTs over the valid area (alpha > 0,
//! so empty space in a UV atlas is ignored). A repeated texture shows an isolated 2D peak
//! away from the origin; directional structure such as wood grain gives a ridge instead,
//! which the prominence test (peak minus the highest value on a ring around it) rejects.

use crate::image_ops::{FloatImage, fft2};
use anyhow::{Result, bail};
use rustfft::num_complex::Complex;
use serde::Serialize;
use std::path::Path;

const ANALYSIS_SIZE: usize = 1024;

#[derive(Debug, Serialize)]
pub struct TilingReport {
    pub width: usize,
    pub height: usize,
    pub analyzed_size: [usize; 2],
    /// Prominence of the strongest repetition peak, 0 (none) .. 1 (exact copy).
    pub score: f32,
    pub peak_correlation: f32,
    /// Offset of the strongest repeat in source pixels, [dx, dy].
    pub period_px: [i64; 2],
    pub verdict: String,
}

pub fn check_tiling(input: &Path) -> Result<TilingReport> {
    let image = FloatImage::read(input)?;
    let factor = image.width.max(image.height).div_ceil(ANALYSIS_SIZE).max(1);
    let (w, h) = (image.width / factor, image.height / factor);
    if w < 32 || h < 32 {
        bail!("{} is too small to check for tiling", input.display());
    }
    let (luma, mask) = downsample(&image, factor, w, h);
    let detail = high_pass(&luma, &mask, w, h, (w.min(h) / 32).max(2));
    let (corr, overlap) = autocorrelation(&detail, &mask, w, h);
    let (score, peak, offset) = strongest_peak(&corr, &overlap, w, h);
    let verdict = if score < 0.12 {
        "no_repetition"
    } else if score < 0.25 {
        "faint_repetition"
    } else {
        "repetition_visible"
    };
    Ok(TilingReport {
        width: image.width,
        height: image.height,
        analyzed_size: [w, h],
        score,
        peak_correlation: peak,
        period_px: [offset.0 * factor as i64, offset.1 * factor as i64],
        verdict: verdict.to_owned(),
    })
}

fn downsample(image: &FloatImage, factor: usize, w: usize, h: usize) -> (Vec<f32>, Vec<f32>) {
    let mut luma = vec![0.0; w * h];
    let mut mask = vec![0.0; w * h];
    let area = (factor * factor) as f32;
    for y in 0..h {
        for x in 0..w {
            let (mut sum, mut alpha) = (0.0, 0.0);
            for sy in 0..factor {
                for sx in 0..factor {
                    let i = ((y * factor + sy) * image.width + x * factor + sx) * 4;
                    let p = &image.pixels[i..i + 4];
                    sum += 0.2126 * p[0] + 0.7152 * p[1] + 0.0722 * p[2];
                    alpha += p[3];
                }
            }
            luma[y * w + x] = sum / area;
            mask[y * w + x] = if alpha / area > 0.5 { 1.0 } else { 0.0 };
        }
    }
    (luma, mask)
}

/// Detail = value minus its masked box-blurred neighbourhood, zero outside the mask.
fn high_pass(luma: &[f32], mask: &[f32], w: usize, h: usize, radius: usize) -> Vec<f32> {
    let weighted: Vec<f32> = luma.iter().zip(mask).map(|(v, m)| v * m).collect();
    let blur_value = box_blur(&weighted, w, h, radius);
    let blur_mask = box_blur(mask, w, h, radius);
    (0..w * h)
        .map(|i| {
            if mask[i] > 0.0 && blur_mask[i] > 1e-4 {
                luma[i] - blur_value[i] / blur_mask[i]
            } else {
                0.0
            }
        })
        .collect()
}

fn box_blur(values: &[f32], w: usize, h: usize, radius: usize) -> Vec<f32> {
    let pass = |src: &[f32], horizontal: bool| -> Vec<f32> {
        let (outer, inner) = if horizontal { (h, w) } else { (w, h) };
        let mut out = vec![0.0; w * h];
        for o in 0..outer {
            let at = |i: usize| if horizontal { o * w + i } else { i * w + o };
            let mut sum = 0.0;
            for i in 0..inner.min(radius + 1) {
                sum += src[at(i)];
            }
            for i in 0..inner {
                out[at(i)] = sum;
                if i + radius + 1 < inner {
                    sum += src[at(i + radius + 1)];
                }
                if i >= radius {
                    sum -= src[at(i - radius)];
                }
            }
        }
        out
    };
    pass(&pass(values, true), false)
}

/// Returns (normalized correlation, overlap fraction), both on a (2w x 2h) zero-padded grid.
fn autocorrelation(detail: &[f32], mask: &[f32], w: usize, h: usize) -> (Vec<f32>, Vec<f32>) {
    let (pw, ph) = (2 * w, 2 * h);
    let auto = |data: &[f32]| -> Vec<f32> {
        let mut grid = vec![Complex::new(0.0f32, 0.0); pw * ph];
        for y in 0..h {
            for x in 0..w {
                grid[y * pw + x] = Complex::new(data[y * w + x], 0.0);
            }
        }
        fft2(&mut grid, pw, ph, false);
        for value in grid.iter_mut() {
            *value = Complex::new(value.norm_sqr(), 0.0);
        }
        fft2(&mut grid, pw, ph, true);
        grid.iter().map(|c| c.re).collect()
    };
    let energy = auto(detail);
    let overlap = auto(mask);
    let (e0, o0) = (energy[0].max(1e-12), overlap[0].max(1.0));
    let corr = energy
        .iter()
        .zip(&overlap)
        .map(|(e, o)| if *o > 1.0 { (e / o) / (e0 / o0) } else { 0.0 })
        .collect();
    (corr, overlap.iter().map(|o| o / o0).collect())
}

/// Strongest isolated peak outside the origin: (prominence, correlation, (dx, dy)).
fn strongest_peak(corr: &[f32], overlap: &[f32], w: usize, h: usize) -> (f32, f32, (i64, i64)) {
    let (pw, ph) = (2 * w, 2 * h);
    let exclude = (w.min(h) / 32).max(4) as i64;
    let (ring_in, ring_out) = (exclude / 2 + 2, exclude + 4);
    let at = |dx: i64, dy: i64| -> usize {
        (dy.rem_euclid(ph as i64) as usize) * pw + dx.rem_euclid(pw as i64) as usize
    };
    let mut best = (0.0f32, 0.0f32, (0i64, 0i64));
    // Half plane is enough: the autocorrelation is symmetric.
    for dy in 0..(h as i64 * 3 / 4) {
        for dx in -(w as i64 * 3 / 4)..(w as i64 * 3 / 4) {
            if (dy == 0 && dx < 0) || dx * dx + dy * dy < exclude * exclude {
                continue;
            }
            let i = at(dx, dy);
            if overlap[i] < 0.25 || corr[i] <= best.1.max(0.1) * 0.5 {
                continue;
            }
            let value = corr[i];
            let mut ring_max = f32::MIN;
            let mut is_max = true;
            for oy in -ring_out..=ring_out {
                for ox in -ring_out..=ring_out {
                    let d2 = ox * ox + oy * oy;
                    if d2 == 0 || d2 > ring_out * ring_out {
                        continue;
                    }
                    let v = corr[at(dx + ox, dy + oy)];
                    if d2 <= 2 && v > value {
                        is_max = false;
                    }
                    if d2 >= ring_in * ring_in {
                        ring_max = ring_max.max(v);
                    }
                }
            }
            let prominence = value - ring_max;
            if is_max && prominence > best.0 {
                best = (prominence, value, (dx, dy));
            }
        }
    }
    best
}

#[cfg(test)]
mod tests {
    use super::*;

    fn noise(n: usize, period: Option<usize>) -> Vec<f32> {
        let mut state = 12345u32;
        let mut base = vec![0.0f32; n * n];
        for value in base.iter_mut() {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            *value = (state >> 8) as f32 / (1u32 << 24) as f32;
        }
        match period {
            Some(p) => (0..n * n)
                .map(|i| base[(i / n % p) * n + i % n % p])
                .collect(),
            None => base,
        }
    }

    fn score(data: &[f32], n: usize) -> (f32, (i64, i64)) {
        let mask = vec![1.0; n * n];
        let detail = high_pass(data, &mask, n, n, 4);
        let (corr, overlap) = autocorrelation(&detail, &mask, n, n);
        let (s, _, o) = strongest_peak(&corr, &overlap, n, n);
        (s, o)
    }

    #[test]
    fn tiled_noise_is_detected() {
        let (s, offset) = score(&noise(256, Some(64)), 256);
        assert!(s > 0.25, "score {s}");
        assert_eq!((offset.0.abs() % 64, offset.1.abs() % 64), (0, 0));
    }

    #[test]
    fn random_noise_is_clean() {
        let (s, _) = score(&noise(256, None), 256);
        assert!(s < 0.12, "score {s}");
    }
}
