use pyo3::{exceptions::PyValueError, prelude::*};
use std::fmt::Write;

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(ass_cues, m)?)?;
    m.add_function(wrap_pyfunction!(word_times, m)?)?;
    m.add_function(wrap_pyfunction!(render_srt, m)?)?;
    m.add_function(wrap_pyfunction!(karaoke_events, m)?)?;
    Ok(())
}

fn timestamp(t: f64, rounded: bool) -> PyResult<String> {
    if !t.is_finite() || !(0.0..1e10).contains(&t) {
        return Err(PyValueError::new_err("invalid SRT time"));
    }
    let ms = if rounded {
        (t * 1000.).round_ties_even() as u64
    } else {
        (t as u64) * 1000 + (t.fract() * 1000.) as u64
    };
    Ok(format!(
        "{:02}:{:02}:{:02},{:03}",
        ms / 3600000,
        ms / 60000 % 60,
        ms / 1000 % 60,
        ms % 1000
    ))
}

#[pyfunction]
fn render_srt(
    py: Python<'_>,
    rows: Vec<(f64, f64, String)>,
    gap: f64,
    rounded: bool,
) -> PyResult<String> {
    py.allow_threads(move || {
        let mut s = String::new();
        for (i, (start, end, text)) in rows.iter().enumerate() {
            let mut last = *end;
            if let Some((next, _, _)) = rows.get(i + 1) {
                if *next > last && *next - last <= gap {
                    last = *next
                }
            }
            writeln!(
                s,
                "{}\n{} --> {}\n{}\n",
                i + 1,
                timestamp(*start, rounded)?,
                timestamp(last, rounded)?,
                text
            )
            .unwrap();
        }
        Ok(s)
    })
}
fn ass_time(t: f64) -> String {
    let cs = (t * 100.).round_ties_even() as u64;
    format!(
        "{}:{:02}:{:02}.{:02}",
        cs / 360000,
        cs / 6000 % 60,
        cs / 100 % 60,
        cs % 100
    )
}

#[pyfunction]
fn karaoke_events(
    text: &str,
    words: Vec<(f64, f64, usize, usize)>,
    color: &str,
    position: &str,
    margin: i64,
) -> PyResult<Vec<String>> {
    let offsets: Vec<_> = text
        .char_indices()
        .map(|(i, _)| i)
        .chain([text.len()])
        .collect();
    let pos = if position.is_empty() {
        String::new()
    } else {
        format!("{{{position}}}")
    };
    let mut events = Vec::with_capacity(words.len());
    for (start, end, a, b) in words {
        if end <= start {
            continue;
        }
        if a > b || b >= offsets.len() || !start.is_finite() || !end.is_finite() {
            return Err(PyValueError::new_err("invalid ASS span"));
        }
        let (a, b) = (offsets[a], offsets[b]);
        let escape = |s: &str| s.replace('\n', r"\N");
        events.push(format!(r"Dialogue: 1,{},{},Default,,0,0,{margin},,{pos}{{\alpha&HFF&}}{}{{\alpha&H00&\c{color}}}{}{{\alpha&HFF&\c}}{}",ass_time(start),ass_time(end),escape(&text[..a]),escape(&text[a..b]),escape(&text[b..])));
    }
    Ok(events)
}

// Accept only canonical SRT. Unusual separators, missing cue numbers and
// malformed blocks go through the editor's permissive Python parser.
type AssCue = (f64, f64, String, String, String, usize);

fn parse_stamp(s: &str) -> Option<(f64, String)> {
    let b = s.as_bytes();
    if b.len() != 12 || b[2] != b':' || b[5] != b':' || b[8] != b',' || !s.is_ascii() {
        return None;
    }
    let mut values = [0u32; 4];
    for (v, field) in values
        .iter_mut()
        .zip([&s[..2], &s[3..5], &s[6..8], &s[9..]])
    {
        if !field.bytes().all(|c| c.is_ascii_digit()) {
            return None;
        }
        *v = field.parse().ok()?;
    }
    let [h, m, sec, ms] = values;
    Some((
        (h * 3600 + m * 60 + sec) as f64 + ms as f64 / 1000.,
        format!("{h}:{m:02}:{sec:02}.{:02}", ms / 10),
    ))
}

#[pyfunction]
fn ass_cues(py: Python<'_>, content: String) -> Option<Vec<AssCue>> {
    py.allow_threads(move || {
        let mut cues = Vec::new();
        let mut last = Vec::<f64>::new();
        for block in content.trim().split("\n\n") {
            let mut lines = block.splitn(3, '\n');
            let number = lines.next()?;
            if number.is_empty() || !number.bytes().all(|c| c.is_ascii_digit()) {
                return None;
            }
            let (a, b) = lines.next()?.split_once(" --> ")?;
            let (start, start_ass) = parse_stamp(a)?;
            let (end, end_ass) = parse_stamp(b)?;
            let text = lines.next()?.trim();
            if text.is_empty() || text.lines().any(|s| s.trim().is_empty()) {
                return None;
            }
            let row = last.iter().position(|t| *t <= start).unwrap_or(last.len());
            if row == last.len() {
                last.push(end)
            } else {
                last[row] = last[row].max(end)
            }
            cues.push((start, end, start_ass, end_ass, text.to_owned(), row));
        }
        Some(cues)
    })
}

// Source checkpoints and target weights increase monotonically, so a single
// forward cursor replaces a new search through every source word per target.
#[pyfunction]
fn word_times(
    weights: Vec<f64>,
    source: Vec<(f64, f64, f64)>,
    duration: f64,
) -> PyResult<Vec<(f64, f64)>> {
    if !duration.is_finite()
        || duration < 0.
        || weights.iter().any(|w| !w.is_finite() || *w <= 0.)
        || source
            .iter()
            .any(|(s, e, w)| !s.is_finite() || !e.is_finite() || !w.is_finite() || *w <= 0.)
    {
        return Err(PyValueError::new_err("invalid karaoke timing"));
    }
    if weights.len() == source.len() {
        return Ok(source.into_iter().map(|(a, b, _)| (a, b)).collect());
    }
    let total = weights.iter().sum::<f64>();
    let mut out = Vec::with_capacity(weights.len());
    let mut cursor = source.first().map_or(0., |s| s.0.clamp(0., duration));
    let mut points = vec![(0., cursor)];
    for &(_, end, w) in &source {
        points.push((points.last().unwrap().0 + w, end.clamp(0., duration)));
    }
    let (mut index, mut accumulated) = (1, 0.);
    for (i, &weight) in weights.iter().enumerate() {
        let final_word = i + 1 == weights.len();
        let end = if source.is_empty() {
            if final_word {
                duration
            } else {
                cursor + duration * (weight / total)
            }
        } else {
            accumulated += weight;
            let &(limit, last) = points.last().unwrap();
            let progress = limit * (accumulated / total);
            while index + 1 < points.len() && progress > points[index].0 {
                index += 1
            }
            let (a, left) = points[index - 1];
            let (b, right) = points[index];
            if progress >= limit || final_word {
                last
            } else {
                left + (right - left) * ((progress - a) / (b - a).max(1e-6))
            }
        }
        .min(duration)
        .max(cursor);
        out.push((cursor, end));
        cursor = end;
    }
    Ok(out)
}
