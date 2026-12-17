use numpy::{IntoPyArray, PyArray1, PyReadonlyArray1, PyReadonlyArray2, PyUntypedArrayMethods};
use pyo3::{exceptions::PyValueError, prelude::*};

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(downmix, m)?)?;
    m.add_function(wrap_pyfunction!(resample_fir, m)?)?;
    Ok(())
}

#[pyfunction]
fn downmix<'py>(
    py: Python<'py>,
    pcm: PyReadonlyArray2<'py, f32>,
    planar: bool,
) -> PyResult<Bound<'py, PyArray1<f32>>> {
    let shape = pcm.shape();
    let (channels, n) = if planar {
        (shape[0], shape[1])
    } else {
        (shape[1], shape[0])
    };
    if !(1..=7).contains(&channels) {
        return Err(PyValueError::new_err("invalid channel count"));
    }
    let src = pcm.as_slice()?;
    let mut out = Vec::with_capacity(n);
    if channels == 2 && !planar {
        out.extend(src.chunks_exact(2).map(|s| (s[0] + s[1]) * 0.5));
    } else if planar {
        out.resize(n, 0.);
        if n > 0 {
            for plane in src.chunks_exact(n) {
                for (dest, v) in out.iter_mut().zip(plane) {
                    *dest += *v
                }
            }
            for v in &mut out {
                *v /= channels as f32
            }
        }
    } else {
        out.extend(
            src.chunks_exact(channels)
                .map(|s| s.iter().sum::<f32>() / channels as f32),
        );
    }
    Ok(out.into_pyarray_bound(py))
}

// Zero-phase, zero-padded polyphase filtering using the same taps as SciPy.
// Group by phase once so each dot product reads contiguous samples and taps.
#[pyfunction]
fn resample_fir<'py>(
    py: Python<'py>,
    pcm: PyReadonlyArray1<'py, f32>,
    taps: PyReadonlyArray1<'py, f32>,
    up: usize,
    down: usize,
) -> PyResult<Bound<'py, PyArray1<f32>>> {
    let src = pcm.as_slice()?;
    let h = taps.as_slice()?;
    if up == 0
        || down == 0
        || up > 4096
        || down > 4096
        || h.len() != 20 * up.max(down) + 1
        || src.len().checked_mul(up).is_none()
    {
        return Err(PyValueError::new_err("invalid resampling parameters"));
    }
    let length = (src.len() * up).div_ceil(down);
    if length > 128 * 1024 * 1024 {
        return Err(PyValueError::new_err("audio block too large"));
    }
    let phases: Vec<Vec<_>> = (0..up)
        .map(|p| h[p..].iter().step_by(up).rev().copied().collect())
        .collect();
    let mut out = Vec::with_capacity(length);
    for i in 0..length {
        let center = i * down + h.len() / 2;
        let weights = &phases[center % up];
        let end = center / up + 1;
        let start = end.saturating_sub(weights.len());
        let offset = weights.len().saturating_sub(end);
        let mut v = 0.;
        for (x, k) in src[start..end.min(src.len())]
            .iter()
            .zip(&weights[offset..])
        {
            v += x * k
        }
        out.push(v);
    }
    Ok(out.into_pyarray_bound(py))
}
