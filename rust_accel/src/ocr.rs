use numpy::{IntoPyArray, PyArray1};
use pyo3::{exceptions::PyValueError, prelude::*};
use std::io::{self, Read};
use std::process::{Child, Command, Stdio};
use std::sync::{mpsc, Mutex};
use std::thread::{self, JoinHandle};

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<OcrFrames>()?;
    m.add_function(wrap_pyfunction!(ocr_crop_box, m)?)?;
    m.add_function(wrap_pyfunction!(ocr_noise, m)?)?;
    m.add_function(wrap_pyfunction!(ocr_merge, m)?)?;
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (w,h,region,ratio,rect=None))]
fn ocr_crop_box(
    w: usize,
    h: usize,
    region: &str,
    ratio: f64,
    rect: Option<(f64, f64, f64, f64)>,
) -> PyResult<(usize, usize, usize, usize)> {
    if w == 0 || h == 0 || !ratio.is_finite() {
        return Err(PyValueError::new_err("invalid dimensions"));
    }
    if let Some((x, y, width, height)) = rect {
        if ![x, y, x + width, y + height].iter().all(|v| v.is_finite()) {
            return Err(PyValueError::new_err("invalid crop"));
        }
        let x1 = ((x * w as f64) as usize).min(w - 1);
        let y1 = ((y * h as f64) as usize).min(h - 1);
        let x2 = (((x + width) * w as f64) as usize).clamp(x1 + 1, w);
        let y2 = (((y + height) * h as f64) as usize).clamp(y1 + 1, h);
        return Ok((x1, y1, x2 - x1, y2 - y1));
    }
    let top = ((h as f64 * (1. - ratio)) as usize).min(h - 1);
    Ok(match region {
        "bottom" => (0, top, w, h - top),
        "top" => (0, 0, w, ((h as f64 * ratio) as usize).clamp(1, h)),
        _ => (0, 0, w, h),
    })
}

// FFmpeg decodes and crops before the pipe. Each returned array owns its
// allocation so an inference worker can retain it while the next read runs.
#[pyclass]
struct OcrFrames {
    child: Option<Child>,
    frames: Option<Mutex<mpsc::Receiver<io::Result<Vec<u8>>>>>,
    reader: Option<JoinHandle<()>>,
}
impl OcrFrames {
    fn stop(&mut self) {
        // Disconnect first: the producer may be waiting on a full queue.
        self.frames.take();
        if let Some(mut proc) = self.child.take() {
            drop(proc.stdout.take());
            let _ = proc.kill();
            let _ = proc.wait();
        }
        if let Some(reader) = self.reader.take() {
            let _ = reader.join();
        }
    }
}
impl Drop for OcrFrames {
    fn drop(&mut self) {
        self.stop()
    }
}
#[pymethods]
impl OcrFrames {
    #[new]
    #[pyo3(signature = (args, size, depth=1))]
    fn new(py: Python<'_>, args: Vec<String>, size: usize, depth: usize) -> PyResult<Self> {
        if args.is_empty() || size == 0 || size > 512 * 1024 * 1024 {
            return Err(PyValueError::new_err("invalid OCR frame"));
        }
        let mut child = py.detach(move || {
            let mut cmd = Command::new(&args[0]);
            #[cfg(windows)]
            {
                use std::os::windows::process::CommandExt;
                cmd.creation_flags(0x08000000);
            }
            cmd.args(&args[1..])
                .stdin(Stdio::null())
                .stdout(Stdio::piped())
                .stderr(Stdio::null())
                .spawn()
        })?;
        let mut pipe = child.stdout.take().expect("piped FFmpeg stdout");
        let capacity = depth.min(16).min((64 * 1024 * 1024) / size);
        let (tx, rx) = mpsc::sync_channel(capacity);
        let reader = thread::Builder::new()
            .name("ocr-decode".into())
            .spawn(move || loop {
                let mut data = vec![0u8; size];
                match pipe.read_exact(&mut data) {
                    Ok(()) => {
                        if tx.send(Ok(data)).is_err() {
                            break;
                        }
                    }
                    Err(e) => {
                        if e.kind() != io::ErrorKind::UnexpectedEof {
                            let _ = tx.send(Err(e));
                        }
                        break;
                    }
                }
            });
        let reader = match reader {
            Ok(handle) => handle,
            Err(err) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(err.into());
            }
        };
        Ok(Self {
            child: Some(child),
            frames: Some(Mutex::new(rx)),
            reader: Some(reader),
        })
    }
    fn read<'py>(&mut self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyArray1<u8>>>> {
        let Some(rx) = self.frames.as_mut() else {
            return Ok(None);
        };
        let rx = rx.get_mut().expect("exclusive frame receiver");
        let frame = py.detach(move || rx.recv().ok().transpose())?;
        Ok(frame.map(|v| v.into_pyarray(py)))
    }
    fn close(&mut self, py: Python<'_>) {
        py.detach(|| self.stop())
    }
}

fn spike(text: &str) -> bool {
    let (mut n, mut vowels, mut run, mut longest, mut letters) = (0, 0, 0, 0, 0);
    for c in text
        .chars()
        .filter(|c| !c.is_whitespace() && !matches!(*c, '\u{1c}'..='\u{1f}'))
    {
        if !c.is_ascii_uppercase() && !c.is_ascii_digit() {
            return false;
        }
        n += 1;
        if c.is_ascii_uppercase() {
            letters += 1
        }
        if "AEIOU".contains(c) {
            vowels += 1;
            run = 0
        } else if c.is_ascii_uppercase() {
            run += 1;
            longest = longest.max(run)
        } else {
            run = 0
        }
    }
    n >= 4 && letters > 0 && (vowels == 0 || longest >= 4 || (n >= 5 && vowels * 5 < n))
}

#[pyfunction]
#[pyo3(signature = (text, lang, score=None))]
fn ocr_noise(text: &str, lang: &str, score: Option<f64>) -> bool {
    let han = text
        .chars()
        .any(|c| matches!(c,'\u{3400}'..='\u{4dbf}'|'\u{4e00}'..='\u{9fff}'));
    let matches = match lang {
        "zh" => han,
        "ja" => han || text.chars().any(|c| matches!(c, '\u{3040}'..='\u{30ff}')),
        "ko" => han || text.chars().any(|c| matches!(c, '\u{ac00}'..='\u{d7af}')),
        _ => true,
    };
    if !matches {
        return match score {
            Some(s) => s < 0.92,
            None => text.chars().filter(|&c| c != ' ').take(2).count() <= 1 || spike(text),
        };
    }
    score.is_some_and(|s| s < 0.80) && spike(text)
}

// SequenceMatcher without junk: split at the longest contiguous block,
// breaking ties by earliest offset in a, then b. Longer lines use Python's
// autojunk implementation instead.
fn matching(a: &[char], b: &[char]) -> usize {
    let (mut x, mut y, mut best) = (0, 0, 0);
    let mut lengths = [0usize; 200];
    for (i, c) in a.iter().enumerate() {
        let mut prev = 0;
        for (j, d) in b.iter().enumerate() {
            let n = if c == d { prev + 1 } else { 0 };
            prev = lengths[j];
            lengths[j] = n;
            if n > best {
                best = n;
                x = i + 1 - n;
                y = j + 1 - n;
            }
        }
    }
    if best == 0 {
        return 0;
    }
    best + matching(&a[..x], &b[..y]) + matching(&a[x + best..], &b[y + best..])
}
fn similar(a: &str, b: &str) -> bool {
    if a == b {
        return true;
    }
    let a_chars: Vec<_> = a.chars().collect();
    if a_chars.len() <= 3 {
        return false;
    }
    let b_chars: Vec<_> = b.chars().collect();
    if b_chars.len() <= 3 {
        return a.contains(b);
    }
    let (n, m) = (a_chars.len(), b_chars.len());
    if n == m
        && n >= 5
        && a_chars
            .iter()
            .zip(&b_chars)
            .filter(|(x, y)| x != y)
            .take(2)
            .count()
            == 1
    {
        return true;
    }
    40 * n.min(m) >= 17 * (n + m) && 40 * matching(&a_chars, &b_chars) >= 17 * (n + m)
}

type Cue = (String, f64, f64, i64, Option<f64>, bool);
type Group = (usize, usize, f64, i64, Option<f64>, bool);
#[pyfunction]
fn ocr_merge(py: Python<'_>, rows: Vec<Cue>, gap: f64) -> PyResult<Vec<Group>> {
    py.detach(move || {
        let mut groups: Vec<Group> = Vec::new();
        for (i, (text, start, end, count, score, meta)) in rows.iter().enumerate() {
            if text.is_empty() {
                continue;
            }
            if text.chars().count() >= 200 || *count < 1 {
                return Err(PyValueError::new_err("legacy OCR row"));
            }
            if let Some((_, chosen, last, n, avg, has_meta)) = groups.last_mut() {
                let old = &rows[*chosen].0;
                if start - *last <= gap && similar(old, text) {
                    *last = last.max(*end);
                    let (a, b) = (old.chars().count(), text.chars().count());
                    if b > a
                        || (b == a && text != old && (*count > *n || (*count == *n && score > avg)))
                    {
                        *chosen = i
                    }
                    if *has_meta || *meta {
                        let total = n
                            .checked_add(*count)
                            .ok_or_else(|| PyValueError::new_err("frame count overflow"))?;
                        if let Some(s) = score {
                            *avg = Some(match *avg {
                                Some(v) => (v * (*n as f64) + s * (*count as f64)) / total as f64,
                                None => *s,
                            })
                        }
                        *n = total;
                        *has_meta = true;
                    }
                    continue;
                }
            }
            groups.push((i, i, *end, *count, *score, *meta));
        }
        Ok(groups)
    })
}
