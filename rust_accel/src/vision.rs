use numpy::{IntoPyArray, PyArray1, PyReadonlyArray2, PyReadonlyArray3, PyUntypedArrayMethods};
use pyo3::{exceptions::PyValueError, prelude::*};
use std::collections::HashSet;

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(dim_ocr, m)?)?;
    m.add_function(wrap_pyfunction!(blank_ocr, m)?)?;
    m.add_function(wrap_pyfunction!(subtitle_bands, m)?)?;
    Ok(())
}

// Keep OpenCV's HSV conversion, including its integer rounding at hue edges.
#[pyfunction]
fn dim_ocr<'py>(
    py: Python<'py>,
    bgr: PyReadonlyArray3<'py, u8>,
    hsv: PyReadonlyArray3<'py, u8>,
    factor: f64,
) -> PyResult<Option<Bound<'py, PyArray1<u8>>>> {
    if bgr.shape() != hsv.shape()
        || bgr.shape()[2] != 3
        || !bgr.is_c_contiguous()
        || !hsv.is_c_contiguous()
        || !(0.05..=0.9).contains(&factor)
    {
        return Err(PyValueError::new_err("invalid OCR image or factor"));
    }
    let colors = hsv.as_slice()?;
    let src = bgr.as_slice()?;
    let mut lut = [0u8; 256];
    for (i, v) in lut.iter_mut().enumerate() {
        *v = (i as f64 * factor) as u8
    }
    let mut active = 0usize;
    let mut dst = Vec::with_capacity(src.len());
    for (p, c) in src.chunks_exact(3).zip(colors.chunks_exact(3)) {
        if (c[2] > 160 && c[1] < 60) || ((15..=40).contains(&c[0]) && c[1] > 40 && c[2] > 130) {
            active += 1;
            dst.extend_from_slice(p);
        } else {
            dst.extend_from_slice(&[lut[p[0] as usize], lut[p[1] as usize], lut[p[2] as usize]]);
        }
    }
    let ratio = active as f64 / (src.len() / 3) as f64;
    if (active < 20 && ratio < 0.00005) || ratio > 0.50 {
        return Ok(None);
    }
    Ok(Some(dst.into_pyarray_bound(py)))
}

// Four-neighbor Laplacian with OpenCV BORDER_REFLECT_101. Accumulate integer
// moments without allocating a full float64 image. Near thresholds delegate
// rounding-sensitive decisions to the original OpenCV/NumPy implementation.
#[pyfunction]
fn blank_ocr(gray: PyReadonlyArray2<'_, u8>, has_strokes: bool) -> PyResult<Option<bool>> {
    let (h, w) = (gray.shape()[0], gray.shape()[1]);
    if w == 0 || h == 0 || !gray.is_c_contiguous() {
        return Ok(None);
    }
    let src = gray.as_slice()?;
    let (mut sum, mut sq) = (0i64, 0i64);
    for y in 0..h {
        let prev = if y == 0 { 1.min(h - 1) } else { y - 1 };
        let next = if y + 1 == h {
            h.saturating_sub(2)
        } else {
            y + 1
        };
        let row = &src[y * w..][..w];
        let up = &src[prev * w..][..w];
        let down = &src[next * w..][..w];
        for x in 0..w {
            let l = if x == 0 { 1.min(w - 1) } else { x - 1 };
            let r = if x + 1 == w {
                w.saturating_sub(2)
            } else {
                x + 1
            };
            let v =
                row[l] as i32 + row[r] as i32 + up[x] as i32 + down[x] as i32 - 4 * row[x] as i32;
            sum += v as i64;
            sq += (v * v) as i64;
        }
    }
    let n = src.len() as f64;
    let var = sq as f64 / n - (sum as f64 / n).powi(2);
    let limit = if has_strokes { 10. } else { 25. };
    if (var - limit).abs() < 1e-8 {
        return Ok(None);
    }
    Ok(Some(var < limit))
}

type Line = (i64, f64, f64, f64, f64);
type Band = (f64, Vec<usize>, f64, f64, f64, f64);
fn median(v: &mut [f64]) -> f64 {
    v.sort_unstable_by(f64::total_cmp);
    let i = v.len() / 2;
    if v.len() % 2 == 1 {
        v[i]
    } else {
        (v[i - 1] + v[i]) / 2.
    }
}

#[pyfunction]
fn subtitle_bands(
    py: Python<'_>,
    lines: Vec<Line>,
    samples: usize,
    multiple: bool,
) -> PyResult<Vec<Band>> {
    if lines
        .iter()
        .any(|&(_, l, c, r, h)| ![l, c, r, h].iter().all(|v| v.is_finite()) || h <= 0.)
    {
        return Err(PyValueError::new_err("invalid subtitle geometry"));
    }
    Ok(py.allow_threads(move || {
        let mut out = Vec::new();
        let mut seen = HashSet::new();
        let mut frames = HashSet::new();
        let required = if multiple {
            2.max(samples / 5)
        } else {
            3.max(samples / 4)
        };
        for &(_, _, y, _, h) in &lines {
            let mut band = Vec::new();
            frames.clear();
            for (i, &(frame, _, center, _, height)) in lines.iter().enumerate() {
                if (center - y).abs() <= 0.009f64.max(h * 0.55)
                    && (0.55..=1.8).contains(&(height / h))
                {
                    band.push(i);
                    frames.insert(frame);
                }
            }
            // Identical anchor bands give the same score within each vertical half.
            if frames.len() < required || !seen.insert((y >= 0.55, band.clone())) {
                continue;
            }
            let mut values: Vec<_> = band.iter().map(|&i| lines[i].3 - lines[i].1).collect();
            let width = median(&mut values);
            if values[values.len() - 1] - values[0] < 0.034f64.max(width * 0.12) {
                continue;
            }
            let mut measure = |f: fn(Line) -> f64| {
                values.clear();
                values.extend(band.iter().map(|&i| f(lines[i])));
                median(&mut values)
            };
            let offset = measure(|(_, l, _, r, _)| ((l + r) / 2. - 0.5).abs());
            if offset > if multiple { 0.45 } else { 0.24 } {
                continue;
            }
            let center = measure(|v| v.2);
            let height = measure(|v| v.4);
            let cx = measure(|v| (v.1 + v.3) / 2.);
            let score = frames.len() as f64
                * (1. - offset * if multiple { 0.8 } else { 1. })
                * if y >= 0.55 { 1.25 } else { 1. };
            out.push((score, band, center, height, offset, cx));
        }
        out.sort_by(|a, b| b.0.total_cmp(&a.0));
        out
    }))
}
