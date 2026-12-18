use numpy::ndarray::Array2;
use numpy::{
    IntoPyArray, PyArray2, PyReadonlyArray1, PyReadonlyArray2, PyReadonlyArray3, PyReadwriteArray1,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};
use realfft::RealFftPlanner;
mod audio;
mod media;
mod ocr;
mod storage;
mod subtitles;
mod timeline;
mod vision;

// UVR-MDX stereo input: each channel has real and imaginary planes.
// The model drops the Nyquist bin. Restore it as zero during synthesis.
const N: usize = 6144;
const F: usize = N / 2;
const H: usize = 1024;
const T: usize = 256;
const L: usize = H * (T - 1);

#[pyfunction]
fn mdx_transform<'py>(
    py: Python<'py>,
    data: PyReadonlyArray2<'py, f32>,
    window: PyReadonlyArray1<'py, f32>,
    inverse: bool,
) -> PyResult<Bound<'py, PyArray2<f32>>> {
    let input = data.as_array();
    let win = window.as_slice()?;
    let (width, out_width) = if inverse {
        (2 * F * T, L)
    } else {
        (L, 2 * F * T)
    };
    if input.ncols() != width || win.len() != N {
        return Err(PyValueError::new_err("Invalid MDX shape"));
    }
    let mut out = Array2::<f32>::zeros((input.nrows(), out_width));
    let mut planner = RealFftPlanner::<f32>::new();
    let forward = planner.plan_fft_forward(N);
    let backward = planner.plan_fft_inverse(N);
    let mut time = forward.make_input_vec();
    let mut bins = forward.make_output_vec();
    let mut scratch =
        vec![Default::default(); forward.get_scratch_len().max(backward.get_scratch_len())];
    let mut norm = vec![0f32; L];
    for (c, channel) in input.outer_iter().enumerate() {
        let src = channel
            .as_slice()
            .ok_or_else(|| PyValueError::new_err("Expected contiguous channel"))?;
        let dst = &mut out.as_slice_mut().unwrap()[c * out_width..(c + 1) * out_width];
        for t in 0..T {
            let start = (t * H).saturating_sub(F);
            let end = (t * H + F).min(L);
            let offset = F.saturating_sub(t * H);
            if inverse {
                for f in 0..F {
                    bins[f].re = src[f * T + t];
                    bins[f].im = if f == 0 { 0.0 } else { src[(F + f) * T + t] };
                }
                bins[F] = Default::default();
                backward
                    .process_with_scratch(&mut bins, &mut time, &mut scratch)
                    .map_err(|e| PyValueError::new_err(e.to_string()))?;
                for j in start..end {
                    let k = offset + j - start;
                    dst[j] += time[k] * win[k];
                    if c == 0 {
                        norm[j] += win[k] * win[k];
                    }
                }
            } else {
                time.fill(0.0);
                for j in start..end {
                    let k = offset + j - start;
                    time[k] = src[j] * win[k];
                }
                forward
                    .process_with_scratch(&mut time, &mut bins, &mut scratch)
                    .map_err(|e| PyValueError::new_err(e.to_string()))?;
                for f in 0..F {
                    dst[f * T + t] = bins[f].re;
                    dst[(F + f) * T + t] = bins[f].im;
                }
            }
        }
        if inverse {
            for (y, d) in dst.iter_mut().zip(&norm) {
                *y /= *d * N as f32;
            }
        }
    }
    Ok(out.into_pyarray(py))
}

#[pyfunction]
fn stroke_mask<'py>(
    py: Python<'py>,
    hsv: PyReadonlyArray3<'py, u8>,
    top: PyReadonlyArray2<'py, u8>,
) -> PyResult<Bound<'py, PyArray2<bool>>> {
    let a = hsv.as_array();
    let b = top.as_array();
    let (h, w) = b.dim();
    if a.dim() != (h, w, 3) {
        return Err(PyValueError::new_err("Invalid HSV shape"));
    }
    let mut mask = Array2::<bool>::default((h, w));
    // Linear access lets LLVM vectorize the common OpenCV contiguous layout.
    let stroke = |hue: u8, sat: u8, v: u8, d: u8| {
        ((v >= 165) & (sat <= 65) & (d >= 48))
            | ((15..=42).contains(&hue) & (sat >= 40) & (v >= 135) & (d >= 36))
    };
    if let (Some(pixels), Some(top), Some(out)) = (a.as_slice(), b.as_slice(), mask.as_slice_mut()) {
        for ((pixel, &d), dest) in pixels.chunks_exact(3).zip(top).zip(out) {
            *dest = stroke(pixel[0], pixel[1], pixel[2], d);
        }
    } else {
        for ((i, j), p) in mask.indexed_iter_mut() {
            *p = stroke(a[[i, j, 0]], a[[i, j, 1]], a[[i, j, 2]], b[[i, j]]);
        }
    }
    Ok(mask.into_pyarray(py))
}

#[pyfunction]
fn mix_gain(
    mut dst: PyReadwriteArray1<'_, f32>,
    src: PyReadonlyArray1<'_, f32>,
    gain: f32,
) -> PyResult<()> {
    let a = dst.as_slice_mut()?;
    let b = src.as_slice()?;
    if a.len() != b.len() {
        return Err(PyValueError::new_err("Unequal PCM lengths"));
    }
    for (x, y) in a.iter_mut().zip(b) {
        *x += *y * gain;
    }
    Ok(())
}

/// Hardware POPCNT-friendly normalized XOR/OR distance between two boolean masks.
#[pyfunction]
fn hamming_distance(a: PyReadonlyArray2<'_, bool>, b: PyReadonlyArray2<'_, bool>) -> PyResult<f64> {
    let av = a.as_array();
    let bv = b.as_array();
    if av.shape() != bv.shape() {
        return Ok(1.0);
    }
    let mut union_cnt: u64 = 0;
    let mut diff_cnt: u64 = 0;
    for (&x, &y) in av.iter().zip(bv.iter()) {
        if x || y {
            union_cnt += 1;
            if x != y {
                diff_cnt += 1;
            }
        }
    }
    if union_cnt == 0 {
        Ok(0.0)
    } else {
        Ok(diff_cnt as f64 / union_cnt as f64)
    }
}

fn is_cjk_or_kana_or_hangul(ch: char) -> bool {
    let u = ch as u32;
    (0x3040..=0x30FF).contains(&u)
        || (0x3400..=0x4DBF).contains(&u)
        || (0x4E00..=0x9FFF).contains(&u)
        || (0xAC00..=0xD7AF).contains(&u)
}

#[pyfunction]
#[pyo3(signature = (text, target_lang="vi"))]
fn is_speakable_tts_text(text: &str, target_lang: &str) -> bool {
    let trimmed = text.trim();
    if trimmed.is_empty() {
        return false;
    }
    let alnum: Vec<char> = trimmed.chars().filter(|c| c.is_alphanumeric()).collect();
    if alnum.is_empty() {
        return false;
    }
    let lang = target_lang.trim().to_ascii_lowercase();
    if lang.starts_with("vi") || lang.starts_with("en") {
        let has_latin_or_digit = alnum.iter().any(|&c| !is_cjk_or_kana_or_hangul(c));
        if !has_latin_or_digit {
            return false;
        }
    }
    true
}

#[pyfunction]
fn clean_asr_segments<'py>(
    py: Python<'py>,
    segments: &Bound<'py, PyList>,
) -> PyResult<Bound<'py, PyList>> {
    let out = PyList::empty(py);
    for item in segments.iter() {
        if let Ok(dict) = item.downcast::<PyDict>() {
            let text_opt: Option<String> = dict
                .get_item("text")?
                .and_then(|v| v.extract::<String>().ok());
            if let Some(txt) = text_opt {
                if txt.chars().any(|c| c.is_alphanumeric()) {
                    out.append(dict)?;
                }
            }
        }
    }
    Ok(out)
}

#[pymodule]
fn capcap_rust_accel(m: &Bound<'_, PyModule>) -> PyResult<()> {
    timeline::register(m)?;
    vision::register(m)?;
    media::register(m)?;
    audio::register(m)?;
    storage::register(m)?;
    subtitles::register(m)?;
    ocr::register(m)?;
    m.add_function(wrap_pyfunction!(stroke_mask, m)?)?;
    m.add_function(wrap_pyfunction!(mdx_transform, m)?)?;
    m.add_function(wrap_pyfunction!(mix_gain, m)?)?;
    m.add_function(wrap_pyfunction!(hamming_distance, m)?)?;
    m.add_function(wrap_pyfunction!(is_speakable_tts_text, m)?)?;
    m.add_function(wrap_pyfunction!(clean_asr_segments, m)?)?;
    Ok(())
}
