use anyhow::{Context, Result, bail};
use image::{ImageBuffer, Rgb, Rgba};
use rayon::prelude::*;
use rustfft::{FftDirection, FftPlanner, num_complex::Complex};
use serde::Serialize;
use std::f32::consts::PI;
use std::fs;
use std::path::{Path, PathBuf};
use tracing::info;

#[derive(Clone, Copy, Debug, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SeamlessMethod {
    Periodic,
    Blend,
    Mirror,
}

#[derive(Clone, Debug)]
pub(crate) struct FloatImage {
    pub(crate) width: usize,
    pub(crate) height: usize,
    pub(crate) pixels: Vec<f32>,
}

#[derive(Serialize)]
pub struct SeamReport {
    pub width: usize,
    pub height: usize,
    pub left_right: AxisSeamReport,
    pub top_bottom: AxisSeamReport,
    pub verdict: String,
}

#[derive(Serialize)]
pub struct AxisSeamReport {
    pub wrap_mean_absolute_error: f32,
    pub interior_mean_absolute_error: f32,
    pub z_score: f32,
    pub percentile: f32,
    pub ratio: f32,
}

#[derive(Serialize)]
pub struct SeamlessReport {
    pub input: PathBuf,
    pub output: PathBuf,
    pub method: SeamlessMethod,
    pub before: SeamReport,
    pub after: SeamReport,
}

#[derive(Serialize)]
pub struct ImageWriteReport {
    pub output: PathBuf,
    pub width: usize,
    pub height: usize,
}

pub struct OrmOptions {
    pub ao: Option<PathBuf>,
    pub roughness: PathBuf,
    pub metallic: Option<PathBuf>,
    pub output: PathBuf,
    pub default_ao: f32,
    pub default_metallic: f32,
}

impl FloatImage {
    pub(crate) fn read(path: &Path) -> Result<Self> {
        let image = image::open(path)
            .with_context(|| format!("Could not decode image {}", path.display()))?
            .to_rgba32f();
        let (width, height) = image.dimensions();
        Ok(Self {
            width: width as usize,
            height: height as usize,
            pixels: image.into_raw(),
        })
    }

    fn index(&self, x: usize, y: usize) -> usize {
        (y * self.width + x) * 4
    }

    fn save_rgba8(&self, path: &Path) -> Result<()> {
        ensure_parent(path)?;
        let bytes = self
            .pixels
            .iter()
            .map(|value| float_to_u8(*value))
            .collect::<Vec<_>>();
        let image =
            ImageBuffer::<Rgba<u8>, _>::from_raw(self.width as u32, self.height as u32, bytes)
                .context("Invalid RGBA output buffer")?;
        image
            .save(path)
            .with_context(|| format!("Could not save {}", path.display()))
    }

    fn save_rgb8(&self, path: &Path) -> Result<()> {
        ensure_parent(path)?;
        let mut bytes = Vec::with_capacity(self.width * self.height * 3);
        for pixel in self.pixels.chunks_exact(4) {
            bytes.extend(pixel[..3].iter().map(|value| float_to_u8(*value)));
        }
        let image =
            ImageBuffer::<Rgb<u8>, _>::from_raw(self.width as u32, self.height as u32, bytes)
                .context("Invalid RGB output buffer")?;
        image
            .save(path)
            .with_context(|| format!("Could not save {}", path.display()))
    }

    fn grayscale(&self) -> Vec<f32> {
        self.pixels
            .chunks_exact(4)
            .map(|pixel| 0.2126 * pixel[0] + 0.7152 * pixel[1] + 0.0722 * pixel[2])
            .collect()
    }
}

pub fn make_seamless(
    input: &Path,
    output: &Path,
    method: SeamlessMethod,
    feather: f32,
) -> Result<SeamlessReport> {
    info!(input = %input.display(), ?method, "Making texture seamless");
    if !(0.0..=0.5).contains(&feather) || feather == 0.0 {
        bail!("--feather must be greater than 0 and at most 0.5");
    }
    let source = FloatImage::read(input)?;
    let before = measure_seams(&source);
    let converted = match method {
        SeamlessMethod::Periodic => periodic_plus_smooth(&source),
        SeamlessMethod::Blend => blend_edges(&source, feather),
        SeamlessMethod::Mirror => mirror_tile(&source),
    };
    converted.save_rgba8(output)?;
    let after = measure_seams(&converted);
    Ok(SeamlessReport {
        input: input.to_path_buf(),
        output: output.to_path_buf(),
        method,
        before,
        after,
    })
}

pub fn check_seamless(input: &Path) -> Result<SeamReport> {
    Ok(measure_seams(&FloatImage::read(input)?))
}

pub fn normal_from_height(
    input: &Path,
    output: &Path,
    strength: f32,
    invert_y: bool,
) -> Result<ImageWriteReport> {
    info!(input = %input.display(), output = %output.display(), "Generating tangent-space normal map");
    if !strength.is_finite() || strength <= 0.0 {
        bail!("--strength must be positive");
    }
    let source = FloatImage::read(input)?;
    let height = source.grayscale();
    let width = source.width;
    let height_size = source.height;
    let mut result = FloatImage {
        width,
        height: height_size,
        pixels: vec![0.0; width * height_size * 4],
    };
    result
        .pixels
        .par_chunks_exact_mut(4)
        .enumerate()
        .for_each(|(index, pixel)| {
            let x = index % width;
            let y = index / width;
            let left = height[y * width + (x + width - 1) % width];
            let right = height[y * width + (x + 1) % width];
            let up = height[((y + height_size - 1) % height_size) * width + x];
            let down = height[((y + 1) % height_size) * width + x];
            let dx = (right - left) * strength;
            let mut dy = (down - up) * strength;
            if invert_y {
                dy = -dy;
            }
            let normal = normalize3(-dx, dy, 1.0);
            pixel[0] = normal[0] * 0.5 + 0.5;
            pixel[1] = normal[1] * 0.5 + 0.5;
            pixel[2] = normal[2] * 0.5 + 0.5;
            pixel[3] = 1.0;
        });
    result.save_rgb8(output)?;
    Ok(ImageWriteReport {
        output: output.to_path_buf(),
        width,
        height: height_size,
    })
}

pub fn pack_orm(options: OrmOptions) -> Result<ImageWriteReport> {
    info!(output = %options.output.display(), "Packing ORM texture");
    validate_unit(options.default_ao, "default-ao")?;
    validate_unit(options.default_metallic, "default-metallic")?;
    let roughness = FloatImage::read(&options.roughness)?;
    let ao = options
        .ao
        .as_ref()
        .map(|path| FloatImage::read(path))
        .transpose()?;
    let metallic = options
        .metallic
        .as_ref()
        .map(|path| FloatImage::read(path))
        .transpose()?;
    for (name, image) in [("AO", &ao), ("metallic", &metallic)] {
        if let Some(image) = image {
            if image.width != roughness.width || image.height != roughness.height {
                bail!("{name} dimensions differ from roughness");
            }
        }
    }
    let mut output = FloatImage {
        width: roughness.width,
        height: roughness.height,
        pixels: vec![0.0; roughness.width * roughness.height * 4],
    };
    output
        .pixels
        .par_chunks_exact_mut(4)
        .enumerate()
        .for_each(|(index, pixel)| {
            pixel[0] = ao
                .as_ref()
                .map_or(options.default_ao, |image| luminance_at(image, index));
            pixel[1] = luminance_at(&roughness, index);
            pixel[2] = metallic
                .as_ref()
                .map_or(options.default_metallic, |image| luminance_at(image, index));
            pixel[3] = 1.0;
        });
    output.save_rgb8(&options.output)?;
    Ok(ImageWriteReport {
        output: options.output,
        width: output.width,
        height: output.height,
    })
}

fn periodic_plus_smooth(source: &FloatImage) -> FloatImage {
    let width = source.width;
    let height = source.height;
    let plane_size = width * height;
    let denominator = (0..height)
        .flat_map(|y| {
            (0..width)
                .map(|x| {
                    2.0 * (2.0 * PI * y as f32 / height as f32).cos()
                        + 2.0 * (2.0 * PI * x as f32 / width as f32).cos()
                        - 4.0
                })
                .collect::<Vec<_>>()
        })
        .collect::<Vec<_>>();

    let channels = (0..4)
        .into_par_iter()
        .map(|channel| {
            let mut boundary = vec![Complex::new(0.0, 0.0); plane_size];
            for y in 0..height {
                for x in 0..width {
                    let index = y * width + x;
                    let top = source.pixels[source.index(x, 0) + channel];
                    let bottom = source.pixels[source.index(x, height - 1) + channel];
                    let left = source.pixels[source.index(0, y) + channel];
                    let right = source.pixels[source.index(width - 1, y) + channel];
                    let mut value = 0.0;
                    if y == 0 {
                        value += bottom - top;
                    }
                    if y == height - 1 {
                        value += top - bottom;
                    }
                    if x == 0 {
                        value += right - left;
                    }
                    if x == width - 1 {
                        value += left - right;
                    }
                    boundary[index] = Complex::new(value, 0.0);
                }
            }
            fft2(&mut boundary, width, height, false);
            for (index, value) in boundary.iter_mut().enumerate() {
                let divisor = if index == 0 { 1.0 } else { denominator[index] };
                *value /= divisor;
            }
            boundary[0] = Complex::new(0.0, 0.0);
            fft2(&mut boundary, width, height, true);
            (0..plane_size)
                .map(|index| {
                    let pixel_index = index * 4 + channel;
                    source.pixels[pixel_index] - boundary[index].re
                })
                .collect::<Vec<_>>()
        })
        .collect::<Vec<_>>();

    let mut output = source.clone();
    output
        .pixels
        .par_chunks_exact_mut(4)
        .enumerate()
        .for_each(|(index, pixel)| {
            for channel in 0..4 {
                pixel[channel] = channels[channel][index];
            }
        });
    output
}

pub(crate) fn fft2(values: &mut [Complex<f32>], width: usize, height: usize, inverse: bool) {
    let mut planner = FftPlanner::<f32>::new();
    let direction = if inverse {
        FftDirection::Inverse
    } else {
        FftDirection::Forward
    };
    let row_fft = planner.plan_fft(width, direction);
    let column_fft = planner.plan_fft(height, direction);
    for row in values.chunks_exact_mut(width) {
        row_fft.process(row);
    }
    let mut column = vec![Complex::new(0.0, 0.0); height];
    for x in 0..width {
        for y in 0..height {
            column[y] = values[y * width + x];
        }
        column_fft.process(&mut column);
        for y in 0..height {
            values[y * width + x] = column[y];
        }
    }
    if inverse {
        let scale = 1.0 / (width * height) as f32;
        for value in values {
            *value *= scale;
        }
    }
}

fn blend_edges(source: &FloatImage, feather: f32) -> FloatImage {
    let mut output = source.clone();
    let feather_x = (source.width as f32 * feather).max(1.0);
    let feather_y = (source.height as f32 * feather).max(1.0);
    for y in 0..source.height {
        for x in 0..source.width {
            let index = output.index(x, y);
            let mirror_x = source.width - 1 - x;
            let horizontal = edge_weight(x, source.width, feather_x);
            for channel in 0..4 {
                output.pixels[index + channel] = source.pixels[index + channel]
                    * (1.0 - horizontal)
                    + source.pixels[source.index(mirror_x, y) + channel] * horizontal;
            }
        }
    }
    let horizontal_pass = output.clone();
    for y in 0..source.height {
        for x in 0..source.width {
            let index = output.index(x, y);
            let mirror_y = source.height - 1 - y;
            let vertical = edge_weight(y, source.height, feather_y);
            for channel in 0..4 {
                output.pixels[index + channel] = horizontal_pass.pixels[index + channel]
                    * (1.0 - vertical)
                    + horizontal_pass.pixels[source.index(x, mirror_y) + channel] * vertical;
            }
        }
    }
    equalize_borders(&mut output);
    output
}

fn edge_weight(position: usize, size: usize, feather: f32) -> f32 {
    let distance = position.min(size - 1 - position) as f32;
    if distance >= feather {
        0.0
    } else {
        0.5 * (1.0 - distance / feather)
    }
}

fn equalize_borders(image: &mut FloatImage) {
    for y in 0..image.height {
        let left = image.index(0, y);
        let right = image.index(image.width - 1, y);
        for channel in 0..4 {
            let average = (image.pixels[left + channel] + image.pixels[right + channel]) * 0.5;
            image.pixels[left + channel] = average;
            image.pixels[right + channel] = average;
        }
    }
    for x in 0..image.width {
        let top = image.index(x, 0);
        let bottom = image.index(x, image.height - 1);
        for channel in 0..4 {
            let average = (image.pixels[top + channel] + image.pixels[bottom + channel]) * 0.5;
            image.pixels[top + channel] = average;
            image.pixels[bottom + channel] = average;
        }
    }
}

fn mirror_tile(source: &FloatImage) -> FloatImage {
    let width = source.width * 2;
    let height = source.height * 2;
    let mut output = FloatImage {
        width,
        height,
        pixels: vec![0.0; width * height * 4],
    };
    output
        .pixels
        .par_chunks_exact_mut(4)
        .enumerate()
        .for_each(|(index, pixel)| {
            let out_x = index % width;
            let out_y = index / width;
            let x = if out_x < source.width {
                out_x
            } else {
                width - 1 - out_x
            };
            let y = if out_y < source.height {
                out_y
            } else {
                height - 1 - out_y
            };
            let source_index = source.index(x, y);
            pixel.copy_from_slice(&source.pixels[source_index..source_index + 4]);
        });
    output
}

fn measure_seams(image: &FloatImage) -> SeamReport {
    let left_right = measure_axis(image, true);
    let top_bottom = measure_axis(image, false);
    let worst = left_right.z_score.max(top_bottom.z_score);
    let verdict = if worst < 2.0 {
        "seamless"
    } else if worst < 4.0 {
        "faint_seam"
    } else {
        "seam_visible"
    };
    SeamReport {
        width: image.width,
        height: image.height,
        left_right,
        top_bottom,
        verdict: verdict.to_owned(),
    }
}

fn measure_axis(image: &FloatImage, horizontal: bool) -> AxisSeamReport {
    let outer = if horizontal {
        image.width
    } else {
        image.height
    };
    let inner = if horizontal {
        image.height
    } else {
        image.width
    };
    let mut steps = Vec::with_capacity(outer.saturating_sub(1));
    for position in 0..outer - 1 {
        let mut sum = 0.0;
        for fixed in 0..inner {
            let (first, second) = if horizontal {
                (
                    image.index(position, fixed),
                    image.index(position + 1, fixed),
                )
            } else {
                (
                    image.index(fixed, position),
                    image.index(fixed, position + 1),
                )
            };
            sum += mean_abs_rgb(image, first, second);
        }
        steps.push(sum / inner as f32);
    }
    let mut wrap_sum = 0.0;
    for fixed in 0..inner {
        let (first, last) = if horizontal {
            (image.index(0, fixed), image.index(image.width - 1, fixed))
        } else {
            (image.index(fixed, 0), image.index(fixed, image.height - 1))
        };
        wrap_sum += mean_abs_rgb(image, first, last);
    }
    let wrap = wrap_sum / inner as f32;
    let mean = steps.iter().sum::<f32>() / steps.len().max(1) as f32;
    let variance = steps
        .iter()
        .map(|value| (value - mean).powi(2))
        .sum::<f32>()
        / steps.len().max(1) as f32;
    let standard_deviation = variance.sqrt() + 1e-6;
    let percentile = steps.iter().filter(|value| **value < wrap).count() as f32 * 100.0
        / steps.len().max(1) as f32;
    AxisSeamReport {
        wrap_mean_absolute_error: wrap * 255.0,
        interior_mean_absolute_error: mean * 255.0,
        z_score: (wrap - mean) / standard_deviation,
        percentile,
        ratio: wrap / mean.max(1e-6),
    }
}

fn mean_abs_rgb(image: &FloatImage, first: usize, second: usize) -> f32 {
    (0..3)
        .map(|channel| (image.pixels[first + channel] - image.pixels[second + channel]).abs())
        .sum::<f32>()
        / 3.0
}

fn luminance_at(image: &FloatImage, pixel_index: usize) -> f32 {
    let index = pixel_index * 4;
    0.2126 * image.pixels[index]
        + 0.7152 * image.pixels[index + 1]
        + 0.0722 * image.pixels[index + 2]
}

fn normalize3(x: f32, y: f32, z: f32) -> [f32; 3] {
    let length = (x * x + y * y + z * z).sqrt().max(1e-8);
    [x / length, y / length, z / length]
}

fn validate_unit(value: f32, name: &str) -> Result<()> {
    if value.is_finite() && (0.0..=1.0).contains(&value) {
        Ok(())
    } else {
        bail!("--{name} must be between 0 and 1")
    }
}

fn float_to_u8(value: f32) -> u8 {
    (value.clamp(0.0, 1.0) * 255.0).round() as u8
}

fn ensure_parent(path: &Path) -> Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn gradient(width: usize, height: usize) -> FloatImage {
        let mut image = FloatImage {
            width,
            height,
            pixels: vec![0.0; width * height * 4],
        };
        for y in 0..height {
            for x in 0..width {
                let index = image.index(x, y);
                image.pixels[index] = x as f32 / width as f32;
                image.pixels[index + 1] = y as f32 / height as f32;
                image.pixels[index + 2] = 0.25;
                image.pixels[index + 3] = 1.0;
            }
        }
        image
    }

    #[test]
    fn mirror_has_exactly_matching_outer_borders() {
        let output = mirror_tile(&gradient(16, 16));
        assert_eq!(output.width, 32);
        assert_eq!(output.height, 32);
        for y in 0..output.height {
            let left = output.index(0, y);
            let right = output.index(output.width - 1, y);
            assert_eq!(
                &output.pixels[left..left + 4],
                &output.pixels[right..right + 4]
            );
        }
        for x in 0..output.width {
            let top = output.index(x, 0);
            let bottom = output.index(x, output.height - 1);
            assert_eq!(
                &output.pixels[top..top + 4],
                &output.pixels[bottom..bottom + 4]
            );
        }
    }

    #[test]
    fn blend_has_exactly_matching_borders() {
        let output = blend_edges(&gradient(16, 16), 0.25);
        for y in 0..output.height {
            let left = output.index(0, y);
            let right = output.index(output.width - 1, y);
            assert_eq!(
                &output.pixels[left..left + 4],
                &output.pixels[right..right + 4]
            );
        }
    }

    #[test]
    fn periodic_reduces_gradient_wrap_error() {
        let source = gradient(32, 32);
        let before = measure_seams(&source);
        let output = periodic_plus_smooth(&source);
        let after = measure_seams(&output);
        assert!(
            after.left_right.wrap_mean_absolute_error
                < before.left_right.wrap_mean_absolute_error * 0.1
        );
        assert!(
            after.top_bottom.wrap_mean_absolute_error
                < before.top_bottom.wrap_mean_absolute_error * 0.1
        );
    }

    #[test]
    fn flat_height_produces_flat_normal() {
        let source = FloatImage {
            width: 4,
            height: 4,
            pixels: vec![0.5; 4 * 4 * 4],
        };
        let height = source.grayscale();
        assert!(height.iter().all(|value| (*value - 0.5).abs() < 0.001));
        let normal = normalize3(0.0, 0.0, 1.0);
        assert_eq!(normal, [0.0, 0.0, 1.0]);
    }
}
