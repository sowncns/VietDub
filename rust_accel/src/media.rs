use numpy::{PyReadonlyArray1, PyReadwriteArray1};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use std::collections::VecDeque;
use std::io::{self, BufRead, BufReader, Read};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(run_ffmpeg, m)?)?;
    m.add_function(wrap_pyfunction!(waveform_block, m)?)?;
    m.add_class::<ThumbnailCache>()?;
    Ok(())
}

// Keep immutable RGB snapshots so an editor can mutate its own output arrays.
type Frame = (f64, usize, usize, Py<PyBytes>);
#[pyclass]
struct ThumbnailCache {
    entries: VecDeque<(String, usize, Vec<Frame>)>,
    used: usize,
    limit: usize,
}

#[pymethods]
impl ThumbnailCache {
    #[new]
    fn new(limit: usize) -> Self {
        Self {
            entries: VecDeque::new(),
            used: 0,
            limit,
        }
    }

    fn get(&mut self, py: Python<'_>, key: &str) -> Option<Vec<Frame>> {
        let index = self.entries.iter().position(|entry| entry.0 == key)?;
        let entry = self.entries.remove(index)?;
        let frames = entry
            .2
            .iter()
            .map(|(t, h, w, data)| (*t, *h, *w, data.clone_ref(py)))
            .collect();
        self.entries.push_back(entry);
        Some(frames)
    }

    fn put(&mut self, py: Python<'_>, key: String, frames: Vec<Frame>) {
        let size = frames
            .iter()
            .map(|frame| frame.3.bind(py).as_bytes().len())
            .sum::<usize>();
        if size == 0 || size > self.limit {
            return;
        }
        if let Some(index) = self.entries.iter().position(|entry| entry.0 == key) {
            self.used -= self.entries.remove(index).unwrap().1;
        }
        while self.entries.len() >= 32 || self.used > self.limit - size {
            self.used -= self.entries.pop_front().unwrap().1;
        }
        self.used += size;
        self.entries.push_back((key, size, frames));
    }
}

/// Accumulate one PCM block directly into the existing waveform cache buffers.
/// The bucket index is floor((offset+i)*scale/span), capped at the last bin.
#[pyfunction]
fn waveform_block(
    samples: PyReadonlyArray1<'_, f32>,
    offset: usize,
    scale: usize,
    span: usize,
    mut peaks: PyReadwriteArray1<'_, f32>,
    mut energy: PyReadwriteArray1<'_, f64>,
    mut counts: PyReadwriteArray1<'_, i64>,
) -> PyResult<f32> {
    let src = samples.as_slice()?;
    let peaks = peaks.as_slice_mut()?;
    let energy = energy.as_slice_mut()?;
    let counts = counts.as_slice_mut()?;
    if peaks.is_empty()
        || peaks.len() != energy.len()
        || peaks.len() != counts.len()
        || span == 0
        || scale == 0
        || offset
            .checked_add(src.len())
            .and_then(|n| n.checked_mul(scale))
            .is_none()
    {
        return Err(PyValueError::new_err("Invalid waveform dimensions"));
    }
    let mut pos = 0;
    let mut max = 0.0f32;
    while pos < src.len() {
        let scaled = (offset + pos) * scale;
        let b = (scaled / span).min(peaks.len() - 1);
        let take = if b + 1 == peaks.len() {
            src.len() - pos
        } else {
            (span - scaled % span).div_ceil(scale).min(src.len() - pos)
        };
        let mut peak = peaks[b];
        let mut sum = energy[b];
        for &sample in &src[pos..pos + take] {
            peak = if sample.is_nan() {
                sample
            } else if peak.is_nan() {
                peak
            } else {
                peak.max(sample.abs())
            };
            sum += f64::from(sample) * f64::from(sample);
        }
        max = max.max(peak);
        peaks[b] = peak;
        energy[b] = sum;
        counts[b] += take as i64;
        pos += take;
    }
    Ok(max)
}

fn diagnostics(pipe: impl Read) -> io::Result<String> {
    let mut tail = VecDeque::with_capacity(400);
    let mut fonts = Vec::new();
    for line in BufReader::new(pipe).split(b'\n') {
        let mut text = String::from_utf8_lossy(&line?)
            .trim_end_matches('\r')
            .to_owned();
        text.push('\n');
        if fonts.len() < 50 && text.to_ascii_lowercase().contains("fontselect:") {
            fonts.push(text.clone());
        }
        if tail.len() == 400 {
            tail.pop_front();
        }
        tail.push_back(text);
    }
    fonts.retain(|s| !tail.contains(s));
    Ok(fonts.into_iter().chain(tail).collect())
}

fn hms(seconds: f64) -> String {
    let s = seconds as u64;
    format!("{:02}:{:02}:{:02}", s / 3600 % 24, s / 60 % 60, s % 60)
}

#[pyfunction]
#[pyo3(signature = (args, duration, callback=None))]
fn run_ffmpeg(
    py: Python<'_>,
    args: Vec<String>,
    duration: f64,
    callback: Option<PyObject>,
) -> PyResult<(i32, String, String)> {
    if args.is_empty() {
        return Err(PyValueError::new_err("Missing FFmpeg command"));
    }
    py.allow_threads(move || {
        let mut command = Command::new(&args[0]);
        command
            .args(&args[1..])
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        let Some(callback) = callback else {
            let output = command.output()?;
            return Ok((
                output.status.code().unwrap_or(-1),
                String::from_utf8_lossy(&output.stdout).into_owned(),
                String::from_utf8_lossy(&output.stderr).into_owned(),
            ));
        };
        let mut child = command.spawn()?;
        let err = child.stderr.take().unwrap();
        let stderr = std::thread::spawn(move || diagnostics(err));
        let mut speed = String::new();
        let mut last = None;
        let total = hms(duration);
        let mut stream = BufReader::new(child.stdout.take().unwrap());
        let mut buf = Vec::new();
        loop {
            buf.clear();
            match stream.read_until(b'\n', &mut buf) {
                Ok(0) => break,
                Err(e) => {
                    let _ = child.kill();
                    let _ = child.wait();
                    let _ = stderr.join();
                    return Err(e.into());
                }
                _ => {}
            }
            let line = String::from_utf8_lossy(&buf);
            if let Some(rate) = line.trim().strip_prefix("speed=") {
                speed = rate.trim().to_owned();
            }
            let Some(us) = line
                .trim()
                .strip_prefix("out_time_us=")
                .and_then(|v| v.trim().parse::<i64>().ok())
            else {
                continue;
            };
            let seconds = us as f64 / 1_000_000.0;
            let pct = (seconds / duration * 100.0).clamp(0.0, 99.0) as u8;
            let now = Instant::now();
            if let Some((prev, at)) = last {
                if prev == pct && now.duration_since(at) < Duration::from_millis(500) {
                    continue;
                }
            }
            last = Some((pct, now));
            let suffix = if speed.is_empty() {
                String::new()
            } else {
                format!(" [{speed}]")
            };
            let msg = format!(
                "Encoding video: {pct}% ({} / {total}){suffix}",
                hms(seconds)
            );
            Python::with_gil(|py| {
                let _ = callback.call1(py, (pct, msg));
            });
        }
        let status = child.wait()?;
        let log = stderr
            .join()
            .map_err(|_| io::Error::other("FFmpeg log reader failed"))??;
        Ok((status.code().unwrap_or(-1), String::new(), log))
    })
}
