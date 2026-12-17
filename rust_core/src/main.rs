//! Local OCR supervisor. Only the parent can enqueue jobs. One Python model
//! stays warm between jobs, and a fresh worker takes over after a crash.
use serde_json::{json, Value};
use std::collections::VecDeque;
use std::io::{self, BufRead, BufReader, Write};
use std::process::{Child, Command, Stdio};
use std::sync::mpsc::{self, Sender};
use std::thread;
use std::time::Duration;

// Generation zero is the client. Ignore late messages from a killed worker.
type Event = (u64, Option<Value>);

fn read_stream(input: impl BufRead, generation: u64, tx: Sender<Event>) {
    for line in input.lines().map_while(Result::ok) {
        let Ok(msg) = serde_json::from_str(&line) else {
            break;
        };
        if tx.send((generation, Some(msg))).is_err() {
            return;
        }
    }
    let _ = tx.send((generation, None));
}

struct Worker(Child);

impl Drop for Worker {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

impl Worker {
    fn spawn(generation: u64, tx: Sender<Event>) -> io::Result<Self> {
        let mut args = std::env::args_os().skip(1);
        let exe = args.next().ok_or(io::ErrorKind::InvalidInput)?;
        let mut cmd = Command::new(exe);
        cmd.args(args).stdin(Stdio::piped()).stdout(Stdio::piped());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000); // CREATE_NO_WINDOW
        }
        let mut worker = Self(cmd.spawn()?);
        let pipe = worker.0.stdout.take().unwrap();
        thread::spawn(move || read_stream(BufReader::new(pipe), generation, tx));
        Ok(worker)
    }

    fn submit(&mut self, job: &Value) -> io::Result<()> {
        let pipe = self.0.stdin.as_mut().unwrap();
        writeln!(pipe, "{job}")?;
        pipe.flush()
    }
}

fn emit(msg: Value) -> io::Result<()> {
    let mut out = io::stdout().lock();
    writeln!(out, "{msg}")?;
    out.flush()
}

fn main() -> io::Result<()> {
    let (tx, rx) = mpsc::channel();
    let input = tx.clone();
    thread::spawn(move || read_stream(io::stdin().lock(), 0, input));
    let mut jobs: VecDeque<Value> = VecDeque::new();
    let mut worker: Option<Worker> = None;
    let mut generation = 0;
    let mut running = false;
    loop {
        let (source, event) = match rx.recv_timeout(Duration::from_secs(120)) {
            Ok(e) => e,
            Err(mpsc::RecvTimeoutError::Timeout) => {
                if jobs.is_empty() {
                    worker = None;
                }
                continue;
            }
            Err(_) => break,
        };
        if source == 0 && event.is_none() {
            break;
        }
        let msg = event.unwrap_or(Value::Null);
        let id = &msg["id"];
        let kind = msg["type"].as_str().unwrap_or("");
        if source == 0 {
            match kind {
                "submit" if id.is_string() => {
                    if jobs.len() >= 64 {
                        emit(json!({"id":id,"type":"error","message":"OCR queue full"}))?;
                        continue;
                    }
                    jobs.push_back(msg);
                    if jobs.len() > 1 {
                        continue;
                    }
                }
                "cancel" => {
                    let Some(index) = jobs.iter().position(|j| j["id"] == *id) else {
                        continue;
                    };
                    if index == 0 && running {
                        worker = None;
                    }
                    jobs.remove(index);
                    emit(json!({"id":id,"type":"canceled"}))?;
                    if index != 0 {
                        continue;
                    }
                }
                "start" if !running && jobs.front().is_some_and(|j| j["id"] == *id) => {
                    // The client acquired the shared GPU stage for this job.
                    if worker.is_none() {
                        generation += 1;
                        match Worker::spawn(generation, tx.clone()) {
                            Ok(w) => worker = Some(w),
                            Err(err) => {
                                emit(json!({"type":"error","id":id,"message":err.to_string()}))?;
                            }
                        }
                    }
                    if let Some(w) = worker.as_mut() {
                        if w.submit(&jobs[0]).is_ok() {
                            running = true;
                            emit(json!({"type":"started","id":id,"pid":w.0.id()}))?;
                            continue;
                        }
                        worker = None;
                        emit(json!({"type":"error","id":id,"message":"OCR worker pipe closed"}))?;
                    }
                    jobs.pop_front();
                }
                _ => continue,
            }
        } else {
            if source != generation || worker.is_none() {
                continue;
            }
            if msg.is_null() {
                worker = None;
                if !running {
                    continue;
                }
                emit(
                    json!({"type":"error","id":jobs[0]["id"],"message":"OCR worker exited unexpectedly"}),
                )?;
            } else {
                if !running || jobs[0]["id"] != *id {
                    continue;
                }
                match kind {
                    "progress" => {
                        emit(msg)?;
                        continue;
                    }
                    "result" | "error" => emit(msg)?,
                    _ => continue,
                }
            }
            jobs.pop_front();
        }
        running = false;
        if let Some(next) = jobs.front() {
            emit(json!({"type":"ready","id":next["id"]}))?;
        }
    }
    Ok(())
}
