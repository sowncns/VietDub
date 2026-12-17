use pyo3::{
    prelude::*,
    types::{PyBytes, PyDict, PyList},
};
use std::{
    collections::{HashSet, VecDeque},
    fs,
    path::PathBuf,
};

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<QueuePlan>()?;
    m.add_class::<WaveCache>()?;
    m.add_function(wrap_pyfunction!(read_project, m)?)?;
    m.add_function(wrap_pyfunction!(project_bytes, m)?)?;
    m.add_function(wrap_pyfunction!(stale_previews, m)?)?;
    m.add_function(wrap_pyfunction!(save_compact, m)?)?;
    m.add_function(wrap_pyfunction!(visual_cache_valid, m)?)?;
    m.add_function(wrap_pyfunction!(queue_indices, m)?)?;
    Ok(())
}

// Read the current order on every dispatch. A running queue can be edited.
#[pyclass]
struct QueuePlan {
    allowed: Option<HashSet<String>>,
    visited: HashSet<String>,
    tail: VecDeque<char>,
    last_update: Option<std::time::Instant>,
}
#[pymethods]
impl QueuePlan {
    #[new]
    #[pyo3(signature=(allowed=None))]
    fn new(allowed: Option<Vec<String>>) -> Self {
        Self {
            allowed: allowed.map(|v| v.into_iter().collect()),
            visited: HashSet::new(),
            tail: VecDeque::new(),
            last_update: None,
        }
    }
    fn next_job<'py>(&mut self, jobs: &Bound<'py, PyList>) -> PyResult<Option<Bound<'py, PyDict>>> {
        for item in jobs.iter() {
            let job = item.downcast::<PyDict>()?;
            let Some(status) = job.get_item("status")? else {
                continue;
            };
            if !status.eq("pending")? {
                continue;
            }
            let Some(id) = job.get_item("id")? else {
                continue;
            };
            let key = id.extract::<String>()?;
            if self.allowed.as_ref().is_some_and(|a| !a.contains(&key)) || !self.visited.insert(key)
            {
                continue;
            }
            self.tail.clear();
            self.last_update = None;
            return Ok(Some(job.copy()?));
        }
        Ok(None)
    }
    fn record(&mut self, line: &str) {
        for c in line.chars() {
            if self.tail.len() == 3000 {
                self.tail.pop_front();
            }
            self.tail.push_back(c)
        }
    }
    fn diagnostics(&self) -> String {
        self.tail.iter().collect()
    }
    fn progress(&mut self, line: &str) -> Option<String> {
        self.record(line);
        let now = std::time::Instant::now();
        if self
            .last_update
            .is_some_and(|t| now.duration_since(t).as_millis() < 250)
        {
            return None;
        }
        self.last_update = Some(now);
        Some(line.trim().chars().take(500).collect())
    }
}

#[pyfunction]
#[pyo3(signature=(jobs,status,allowed=None))]
fn queue_indices(
    jobs: &Bound<'_, PyList>,
    status: &str,
    allowed: Option<Vec<String>>,
) -> PyResult<Vec<usize>> {
    let selected = allowed.map(|v| v.into_iter().collect::<HashSet<_>>());
    let mut result = Vec::new();
    for (idx, item) in jobs.iter().enumerate() {
        let job = item.downcast::<PyDict>()?;
        let Some(state) = job.get_item("status")? else {
            continue;
        };
        if !state.eq(status)? {
            continue;
        }
        if let Some(ref ids) = selected {
            let Some(id) = job.get_item("id")? else {
                continue;
            };
            if !ids.contains(&id.extract::<String>()?) {
                continue;
            }
        }
        result.push(idx);
    }
    Ok(result)
}

// Place a private staging file next to the destination, publish only once
// all data is flushed, and never remove a file if create_new failed.
#[pyfunction]
fn save_compact(py: Python<'_>, path: PathBuf, nonce: u128, data: String) -> PyResult<()> {
    use std::io::Write;
    py.allow_threads(move || -> std::io::Result<()> {
        let tmp = path.with_file_name(format!(".project-{nonce:032x}.tmp"));
        let mut opts = fs::OpenOptions::new();
        opts.write(true).create_new(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            opts.mode(0o600);
        }
        let mut file = opts.open(&tmp)?;
        let write = file
            .write_all(data.as_bytes())
            .and_then(|_| file.sync_all());
        drop(file);
        let result = write.and_then(|_| fs::rename(&tmp, &path));
        if result.is_err() {
            let _ = fs::remove_file(tmp);
        }
        result
    })?;
    Ok(())
}

#[pyfunction]
fn visual_cache_valid(
    py: Python<'_>,
    source: PathBuf,
    size: u64,
    mtime_ns: u128,
    thumbnails: Vec<PathBuf>,
) -> bool {
    py.allow_threads(move || {
        let Ok(meta) = fs::metadata(source) else {
            return false;
        };
        let Ok(modified) = meta.modified() else {
            return false;
        };
        meta.len() == size
            && modified
                .duration_since(std::time::UNIX_EPOCH)
                .is_ok_and(|t| t.as_nanos() == mtime_ns)
            && thumbnails.iter().all(|p| p.is_file())
    })
}

#[pyfunction]
fn read_project(py: Python<'_>, path: PathBuf) -> PyResult<String> {
    Ok(py.allow_threads(move || fs::read_to_string(path))?)
}

// Python owns the temporary file, fsync and atomic rename. Convert line
// endings in native code to match text-mode writes on each platform.
#[pyfunction]
fn project_bytes<'py>(py: Python<'py>, compact: String, pretty: bool) -> Bound<'py, PyBytes> {
    let s = if pretty {
        crate::timeline::indent_project_json(py, compact)
    } else {
        compact
    };
    #[cfg(windows)]
    let s = if pretty {
        py.allow_threads(move || s.replace('\n', "\r\n"))
    } else {
        s
    };
    PyBytes::new_bound(py, s.as_bytes())
}

#[pyfunction]
fn stale_previews(py: Python<'_>, root: PathBuf) -> PyResult<Vec<PathBuf>> {
    py.allow_threads(move || {
        let mut files = Vec::new();
        for entry in fs::read_dir(root)? {
            let entry = entry?;
            let name = entry.file_name();
            let Some(name) = name.to_str() else { continue };
            if name.starts_with("preview_vi_voice_")
                && name.to_ascii_lowercase().ends_with(".mp4")
                && entry.file_type()?.is_file()
            {
                files.push((entry.metadata()?.modified()?, entry.path()));
            }
        }
        files.sort_by(|a, b| b.0.cmp(&a.0));
        Ok(files.into_iter().skip(2).map(|(_, p)| p).collect())
    })
}

#[pyclass]
struct WaveCache {
    entries: VecDeque<(String, Vec<f64>, f64)>,
    #[pyo3(get)]
    used: usize,
    budget: usize,
    limit: usize,
}
#[pymethods]
impl WaveCache {
    #[new]
    fn new(budget: usize, limit: usize) -> Self {
        Self {
            entries: VecDeque::new(),
            used: 0,
            budget,
            limit,
        }
    }
    fn get(&mut self, key: &str) -> Option<(Vec<f64>, f64)> {
        let i = self.entries.iter().position(|e| e.0 == key)?;
        let item = self.entries.remove(i)?;
        let result = (item.1.clone(), item.2);
        self.entries.push_back(item);
        Some(result)
    }
    fn put(&mut self, key: String, values: Vec<f64>, duration: f64) {
        let bytes = 128 + values.len() * 8;
        if let Some(i) = self.entries.iter().position(|e| e.0 == key) {
            if let Some(old) = self.entries.remove(i) {
                self.used -= 128 + old.1.len() * 8
            }
        }
        if bytes > self.budget || self.limit == 0 {
            return;
        }
        while self.entries.len() >= self.limit || self.used > self.budget - bytes {
            if let Some(old) = self.entries.pop_front() {
                self.used -= 128 + old.1.len() * 8
            } else {
                break;
            }
        }
        self.used += bytes;
        self.entries.push_back((key, values, duration))
    }
    fn clear(&mut self) {
        self.entries.clear();
        self.used = 0;
    }
}
