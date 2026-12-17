# Rust migration plan: app (Python)

1 package, 162 source files (37700 lines), 0 test files, 0 UI files, grouped into 41 units.

| Ready | Caution | Blocked | Keep in source language |
| ---: | ---: | ---: | ---: |
| 24 | 16 | 1 | 0 |

## Start here

Check runtime dependencies and side effects before porting. Priority combines readiness, loops, tests and size. Test counts show direct runtime imports.

| # | Unit | Status | Next step | Lines | Priority | Readiness | Tests | Bridge | Main risks |
| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| 1 | `subtitle_speakers.py` | ready | record | 52 | 72 | 81 | 0 | PyO3 | String offsets and slicing (4); Dynamic typing (5); Division and modulo (1) |
| 2 | `video_layout.py` | ready | record | 129 | 61 | 84 | 0 | PyO3 | Dynamic typing (10); Division and modulo (4); Exceptions (1) |
| 3 | `video_filter_chain.py` | ready | record | 113 | 59 | 88 | 0 | PyO3 | Dynamic typing (5); Exceptions (2) |
| 4 | `core/models/` | ready | record | 255 | 56 | 82 | 0 | PyO3 | Dynamic typing (7); Exceptions (7) |
| 5 | `language_support.py` | ready | record | 57 | 54 | 80 | 0 | PyO3 | Hash iteration order (3); Dynamic typing (5) |
| 6 | `voice_timing_status.py` | ready | record | 31 | 50 | 93 | 0 | PyO3 | Dynamic typing (6); Exceptions (1) |
| 7 | `vietnamese_tts_context.py` | ready | record | 67 | 49 | 76 | 0 | PyO3 | Regexes built at runtime (4); Regex features the `regex` crate lacks (1); Dynamic typing (7) |
| 8 | `audio_output.py` | ready | record | 14 | 48 | 92 | 0 | PyO3 | Dynamic typing (3) |
| 9 | `subtitle_builder.py` | ready | record | 48 | 54 | 87 | 0 | PyO3 | Division and modulo (4); Dynamic typing (2); Exceptions (1) |
| 10 | `subtitle_timing.py` | ready | review | 35 | 66 | 89 | 0 | PyO3 | Dynamic typing (5); Exceptions (1) |

### `subtitle_speakers.py`

52 lines in 1 file, full import wave 0, priority 72, readiness 81, bridge **PyO3**.

- Leaf: imports no other unit.
- No tests found: write characterization tests against the original code first.
- String offsets and slicing x4: `subtitle_speakers.py:26`, `subtitle_speakers.py:51`
- Dynamic typing x5: `subtitle_speakers.py:6`, `subtitle_speakers.py:10`, `subtitle_speakers.py:20`
- Division and modulo x1: `subtitle_speakers.py:16`
- Exceptions x1: `subtitle_speakers.py:12`

### `video_layout.py`

129 lines in 1 file, full import wave 0, priority 61, readiness 84, bridge **PyO3**.

- Leaf: imports no other unit.
- No tests found: write characterization tests against the original code first.
- Dynamic typing x10: `video_layout.py:15`, `video_layout.py:21`, `video_layout.py:40`
- Division and modulo x4: `video_layout.py:102`, `video_layout.py:106`
- Exceptions x1: `video_layout.py:30`

### `video_filter_chain.py`

113 lines in 1 file, full import wave 0, priority 59, readiness 88, bridge **PyO3**.

- Leaf: imports no other unit.
- No tests found: write characterization tests against the original code first.
- Dynamic typing x5: `video_filter_chain.py:20`, `video_filter_chain.py:21`, `video_filter_chain.py:24`
- Exceptions x2: `video_filter_chain.py:29`, `video_filter_chain.py:35`

### `core/models/`

255 lines in 3 files, full import wave 0, priority 56, readiness 82, bridge **PyO3**.

- Leaf: imports no other unit.
- No tests found: write characterization tests against the original code first.
- Dynamic typing x7: `core/models/segment.py:30`, `core/models/segment.py:91`, `core/models/segment.py:158`
- Exceptions x7: `core/models/segment.py:56`, `core/models/segment.py:62`, `core/models/segment.py:98`

### `language_support.py`

57 lines in 1 file, full import wave 0, priority 54, readiness 80, bridge **PyO3**.

- Leaf: imports no other unit.
- No tests found: write characterization tests against the original code first.
- Hash iteration order x3: `language_support.py:19`, `language_support.py:41`
- Dynamic typing x5: `language_support.py:24`, `language_support.py:29`, `language_support.py:39`

## Why these picks, and what is left to decide

- `subtitle_speakers.py`: Pick 1 of 10: priority 72, readiness 81, 52 lines, status ready. Runtime wave 0. Record representative inputs and expected outputs before porting.
  - Look at `subtitle_speakers.py:26`, `subtitle_speakers.py:51`.
- `video_layout.py`: Pick 2 of 10: priority 61, readiness 84, 129 lines, status ready. Runtime wave 0. Record representative inputs and expected outputs before porting.
  - Within 2 priority points of `video_filter_chain.py`: the scores do not tell them apart. Ask which the user needs first.
- `video_filter_chain.py`: Pick 3 of 10: priority 59, readiness 88, 113 lines, status ready. Runtime wave 0. Record representative inputs and expected outputs before porting.
- `core/models/`: Pick 4 of 10: priority 56, readiness 82, 255 lines, status ready. Runtime wave 0. Record representative inputs and expected outputs before porting.
  - Within 2 priority points of `language_support.py`: the scores do not tell them apart. Ask which the user needs first.
  - 3 of 4 exports cannot cross the bridge as declared: `bridge` keeps them in the original and says why.
- `language_support.py`: Pick 5 of 10: priority 54, readiness 80, 57 lines, status ready. Runtime wave 0. Record representative inputs and expected outputs before porting.
  - Look at `language_support.py:19`, `language_support.py:41`.
- `voice_timing_status.py`: Pick 6 of 10: priority 50, readiness 93, 31 lines, status ready. Runtime wave 0. Record representative inputs and expected outputs before porting.
  - Within 1 priority points of `vietnamese_tts_context.py`: the scores do not tell them apart. Ask which the user needs first.
- `vietnamese_tts_context.py`: Pick 7 of 10: priority 49, readiness 76, 67 lines, status ready. Runtime wave 0. Record representative inputs and expected outputs before porting.
  - Within 1 priority points of `audio_output.py`: the scores do not tell them apart. Ask which the user needs first.
  - 1 of 2 exports cannot cross the bridge as declared: `bridge` keeps it in the original and says why.
  - Look at `vietnamese_tts_context.py:16`, `vietnamese_tts_context.py:20`, `vietnamese_tts_context.py:21`, `vietnamese_tts_context.py:33`.
- `audio_output.py`: Pick 8 of 10: priority 48, readiness 92, 14 lines, status ready. Runtime wave 0. Record representative inputs and expected outputs before porting.
- `subtitle_builder.py`: Pick 9 of 10: priority 54, readiness 87, 48 lines, status ready. Runtime wave 1. Check `core/models/` first. Record representative inputs and expected outputs before porting.
  - 1 of 2 exports cannot cross the bridge as declared: `bridge` keeps it in the original and says why.
- `subtitle_timing.py`: Pick 10 of 10: priority 66, readiness 89, 35 lines, status ready. Runtime wave 0. Review the flagged boundaries before recording.
  - No Rust crate is known for `app`: find one, or port it first.
  - 1 of 4 exports cannot cross the bridge as declared: `bridge` keeps it in the original and says why.
- `mcp_assets.py`: Defer this unit until the checks below are resolved. Runtime wave 5. Check `capcut/`, `language_support.py`, `runtime_paths.py` first.
  - Runtime dependency `capcut/`. `cue_key` is defined twice. Rename one export. If they are in separate files, you can bridge a file alone.
  - Runtime dependency `capcut/`. Resolve the blocker or isolate this dependency behind a data-only interface.
  - Runtime dependency `capcut/`. Verify the external package boundary before choosing a Rust replacement.
  - Runtime dependency `capcut/`. Trace one entry through the cycle and test that boundary before splitting it.
  - Runtime dependency `capcut/`. Check for shared state on this path. Compare repeated calls and a fresh run.
  - Runtime dependency `capcut/`. Check for time or randomness on this path. Pin those inputs before recording.
  - Runtime dependency `capcut/`. Check concurrent access and verify ordering under repeated runs.
  - Runtime dependency `capcut/`. Compare arguments after each call as well as the return value.
  - Runtime dependency `capcut/`. Capture and compare stdout. Check constructor output separately from class replay.
  - 2 of 8 exports cannot cross the bridge as declared: `bridge` keeps them in the original and says why.
  - Look at `services/character_workspace.py:60`, `services/result_review.py:30`, `capcut/draft_fonts.py:11`, `capcut/api.py:21`, `capcut/pc_worker.py:35`.
- `mcp_server.py`: Defer this unit until the checks below are resolved. Runtime wave 7. Check `mcp_assets.py`, `mcp_worker.py`, `runtime_paths.py` first.
  - Runtime dependency `capcut/`. `cue_key` is defined twice. Rename one export. If they are in separate files, you can bridge a file alone.
  - Runtime dependency `capcut/`. Resolve the blocker or isolate this dependency behind a data-only interface.
  - Runtime dependency `capcut/`. Trace one entry through the cycle and test that boundary before splitting it.
  - Check for shared state on this path. Compare repeated calls and a fresh run.
  - Check for time or randomness on this path. Pin those inputs before recording.
  - Runtime dependency `capcut/`. Check concurrent access and verify ordering under repeated runs.
  - Runtime dependency `capcut/`. Compare arguments after each call as well as the return value.
  - Runtime dependency `capcut/`. Capture and compare stdout. Check constructor output separately from class replay.
  - No Rust crate is known for `mcp`: find one, or port it first.
  - 5 of 6 exports cannot cross the bridge as declared: `bridge` keeps them in the original and says why.
  - Look at `services/character_workspace.py:60`, `services/result_review.py:30`, `mcp_server.py:184`, `mcp_server.py:126`, `capcut/pc_worker.py:35`.
- `subtitle_presentation.py`: Defer this unit until the checks below are resolved. Runtime wave 5. Check `capcut/`, `video_processor.py` first.
  - Runtime dependency `capcut/`. `cue_key` is defined twice. Rename one export. If they are in separate files, you can bridge a file alone.
  - Runtime dependency `capcut/`. Resolve the blocker or isolate this dependency behind a data-only interface.
  - Runtime dependency `capcut/`. Trace one entry through the cycle and test that boundary before splitting it.
  - Runtime dependency `capcut/`. Check for shared state on this path. Compare repeated calls and a fresh run.
  - Runtime dependency `capcut/`. Check for time or randomness on this path. Pin those inputs before recording.
  - Runtime dependency `capcut/`. Check concurrent access and verify ordering under repeated runs.
  - Compare arguments after each call as well as the return value.
  - Capture and compare stdout. Check constructor output separately from class replay.
  - No Rust crate is known for `app`: find one, or port it first.
  - Look at `services/character_workspace.py:60`, `services/result_review.py:30`, `capcut/draft_fonts.py:11`, `capcut/api.py:21`, `capcut/pc_worker.py:35`.

## Order by package

The full import wave includes type-only dependencies. Use the runtime plan under Start here for port order.

### 1. app (`.`, portable, 0 test files)

| Full import wave | Unit | Status | Lines | Readiness | Bridge | Main risks |
| ---: | --- | --- | ---: | ---: | --- | --- |
| 0 | `core/` | ready | 0 | 100 | PyO3 | - |
| 0 | `tts_audio_policy.py` | ready | 7 | 100 | PyO3 | - |
| 0 | `runtime_profile.py` | ready | 13 | 96 | PyO3 | State outside the arguments (globals, environment) (1) |
| 0 | `core/state/` | caution | 89 | 94 | PyO3 | Clock and random numbers (3); Exceptions (1) |
| 0 | `voice_timing_status.py` | ready | 31 | 93 | PyO3 | Dynamic typing (6); Exceptions (1) |
| 0 | `audio_output.py` | ready | 14 | 92 | PyO3 | Dynamic typing (3) |
| 0 | `ocr_quality.py` | caution | 24 | 92 | PyO3 | State outside the arguments (globals, environment) (3) |
| 0 | `worker_stdio.py` | caution | 14 | 92 | PyO3 | Dynamic typing (1); Exceptions (2) |
| 0 | `subtitle_timing.py` | ready | 35 | 89 | PyO3 | Dynamic typing (5); Exceptions (1) |
| 0 | `video_filter_chain.py` | ready | 113 | 88 | PyO3 | Dynamic typing (5); Exceptions (2) |
| 0 | `asr_options.py` | caution | 72 | 85 | PyO3 | Dynamic typing (8); State outside the arguments (globals, environment) (1) |
| 0 | `remote_api.py` | ready | 71 | 84 | PyO3 | Dynamic typing (3); State outside the arguments (globals, environment) (3) |
| 0 | `video_layout.py` | ready | 129 | 84 | PyO3 | Dynamic typing (10); Division and modulo (4) |
| 0 | `core/models/` | ready | 255 | 82 | PyO3 | Dynamic typing (7); Exceptions (7) |
| 0 | `subtitle_speakers.py` | ready | 52 | 81 | PyO3 | String offsets and slicing (4); Dynamic typing (5) |
| 0 | `language_support.py` | ready | 57 | 80 | PyO3 | Hash iteration order (3); Dynamic typing (5) |
| 0 | `vietnamese_tts_context.py` | ready | 67 | 76 | PyO3 | Regexes built at runtime (4); Regex features the `regex` crate lacks (1) |
| 0 | `output_geometry.py` | ready | 69 | 67 | PyO3 | String offsets and slicing (2); Regex features the `regex` crate lacks (2) |
| 0 | `runtime_paths.py` | ready | 112 | 65 | PyO3 | State outside the arguments (globals, environment) (17); Dynamic typing (8) |
| 0 | `experimental_mpv_lut.py` | caution | 361 | 62 | PyO3 | String offsets and slicing (2); Regexes built at runtime (1) |
| 0 | `layout_presets.py` | ready | 154 | 59 | PyO3 | String offsets and slicing (7); Hash iteration order (4) |
| 0 | `native_accel.py` | ready | 114 | 56 | PyO3 | String offsets and slicing (4); numpy array parameters (3) |
| 0 | `media_decode.py` | caution | 999 | 13 | PyO3 | String offsets and slicing (8); numpy array parameters (5) |
| 0 | `layers/` | caution | 1640 | 0 | PyO3 | String offsets and slicing (13); Hash iteration order (2) |
| 1 | `subtitle_builder.py` | ready | 48 | 87 | PyO3 | Division and modulo (4); Dynamic typing (2) |
| 1 | `vad_processor.py` | ready | 106 | 72 | PyO3 | String offsets and slicing (3); numpy array parameters (1) |
| 1 | `h264_encoding.py` | ready | 72 | 71 | PyO3 | String offsets and slicing (3); Hash iteration order (2) |
| 1 | `vocal_processor.py` | caution | 262 | 42 | PyO3 | String offsets and slicing (10); State outside the arguments (globals, environment) (7) |
| 1 | `vieneu_tts.py` | caution | 553 | 34 | PyO3 | String offsets and slicing (3); Hash iteration order (1) |
| 1 | `audio_mixer.py` | caution | 1040 | 0 | PyO3 | String offsets and slicing (30); numpy array parameters (4) |
| 1 | `ocr_processor.py` | caution | 1189 | 0 | PyO3 | String offsets and slicing (14); Regex features the `regex` crate lacks (3) |
| 2 | `sensevoice_processor.py` | caution | 204 | 68 | PyO3 | Hash iteration order (2); String offsets and slicing (1) |
| 2 | `video_processor.py` | caution | 2138 | 0 | PyO3 | String offsets and slicing (24); Regex features the `regex` crate lacks (6) |
| 3 | `preview_processor.py` | ready | 631 | 57 | PyO3 | String offsets and slicing (3); Dynamic typing (4) |
| 4 | `capcut/` | blocked | 25237 | 0 | PyO3 | String offsets and slicing (169); Hash iteration order (152) |
| 5 | `mcp_assets.py` | ready | 189 | 79 | PyO3 | Hash iteration order (1); Dynamic typing (10) |
| 5 | `subtitle_presentation.py` | ready | 239 | 71 | PyO3 | String offsets and slicing (3); Dynamic typing (18) |
| 5 | `queue_worker.py` | caution | 206 | 67 | PyO3 | String offsets and slicing (2); Dynamic typing (5) |
| 5 | `remote_api_server.py` | caution | 514 | 48 | PyO3 | String offsets and slicing (1); State outside the arguments (globals, environment) (22) |
| 6 | `mcp_worker.py` | caution | 243 | 55 | PyO3 | Hash iteration order (3); Regex features the `regex` crate lacks (1) |
| 7 | `mcp_server.py` | ready | 337 | 57 | PyO3 | String offsets and slicing (1); Dynamic typing (12) |

## PyPI dependencies

| Package | Units | Rust | Fit | Note |
| --- | ---: | --- | --- | --- |
| `app` | 14 | ? | unknown |  |
| `soundfile` | 5 | ? | unknown |  |
| `pyside6` | 4 | ? | unknown |  |
| `cv2` | 3 | ? | unknown |  |
| `dotenv` | 3 | ? | unknown |  |
| `onnxruntime` | 3 | ? | unknown |  |
| `sherpa-onnx` | 3 | ? | unknown |  |
| `pydub` | 2 | ? | unknown |  |
| `rapidocr` | 2 | ? | unknown |  |
| `capcap-rust-accel` | 1 | ? | unknown |  |
| `ctranslate2` | 1 | ? | unknown |  |
| `edge-tts` | 1 | ? | unknown |  |
| `faster-whisper` | 1 | ? | unknown |  |
| `huggingface-hub` | 1 | ? | unknown |  |
| `librosa` | 1 | ? | unknown |  |
| `mcp` | 1 | ? | unknown |  |
| `openai` | 1 | ? | unknown |  |
| `piper` | 1 | ? | unknown |  |
| `sea-g2p` | 1 | ? | unknown |  |
| `soxr` | 1 | ? | unknown |  |
| `torch` | 1 | ? | unknown |  |
| `vieneu` | 1 | ? | unknown |  |
| `vietnormalizer` | 1 | ? | unknown |  |
| `winocr` | 1 | ? | unknown |  |
| `winrt` | 1 | ? | unknown |  |
| `numpy` | 9 | ndarray | partial | Broadcasting and dtype rules differ; check numerics. |
| `scipy` | 4 | ndarray, statrs | partial |  |
| `av` | 3 | ffmpeg-next | partial | Binds the C libraries. For pure Rust, remade-ffmpeg covers a subset of codecs (and has an ffmpeg-compatible CLI): check its codec table. |
| `pil` | 2 | image | partial |  |
| `pydantic` | 1 | serde, garde | partial | Validation errors will differ. |
| `requests` | 2 | reqwest | good |  |

## Blocked

- `capcut/`: Uses dynamic code (eval, code built at runtime or computed imports).

## Risk guide

- **String offsets and slicing** (High): Rust slices strings at UTF-8 byte offsets that fall on character boundaries. Convert offsets from the source's indexing units as needed and test with non-ASCII text.
- **Regex features the `regex` crate lacks** (High): Lookaround, backreferences and the `y` flag are not in the `regex` crate. Use `fancy-regex` for those patterns, or rewrite them, and test them on non-ASCII text: `\w`, `\b` and case-insensitive matching differ between engines even where a pattern compiles. JS `/i` without `u` never matches a non-ASCII letter to an ASCII one, Rust `(?i)` does (`ſ` matches `s`, the Kelvin sign `K` matches `k`): write `(?i-u)` or compare with `eq_ignore_ascii_case`.
- **Regexes built at runtime** (High): Patterns come from data or config, in the original language's regex syntax. Rust regex syntax differs, so user-visible behavior can change. Pin it with tests on real patterns.
- **Dynamic code (eval, code built at runtime, computed import)** (High): eval, code built and run at runtime, and computed imports have no Rust equivalent. Keep this part in the original language or replace it with an explicit registry.
- **Dynamic typing** (Medium): Values whose shape is checked at runtime need an explicit Rust enum or `serde_json::Value`.
- **Exceptions** (Low): Represent source exceptions with `Result`. Preserve the original exception type and message when errors cross the bridge.
- **Async and promises** (Medium): Promises become futures. Bridge with napi-rs `async fn` or `wasm-bindgen-futures`, or keep the async shell in JS and port the sync core.
- **Generators** (Medium): Lazy generators become iterators, or return a collected Vec across the bridge.
- **Class inheritance** (Medium): Class hierarchies become traits plus composition; `instanceof` checks become enums.
- **Reflection and prototypes** (Medium): Proxy, Reflect, Symbol and prototype tricks need a redesign, not a translation.
- **Number semantics** (Low): Python ints have no width: `&`, `|`, `^` and `>>` work on any size and read a negative number as two's complement with endless sign bits (`(1 << 70) | 1` is exact). A Rust integer has a fixed width: pick `i64`, `i128` or a bignum crate deliberately, and test negative values and values past 64 bits.
- **Integer width and overflow** (Medium): Python ints never overflow; C, Go and Java ints wrap or are undefined on overflow. Pick i64, i128 or a bignum crate deliberately, and use wrapping_* where the source wraps.
- **Division and modulo** (Medium): Python integer `//` and `%` floor toward negative infinity and the remainder takes the sign of the divisor. Rust `/` and `%` truncate. `div_euclid` and `rem_euclid` equal the floor forms only for a positive divisor (`7.div_euclid(-2)` is -3, Python's `7 // -2` is -4): write `q = a / b; if a % b != 0 && (a < 0) != (b < 0) { q - 1 }` and `r = a % b; if r != 0 && (r < 0) != (b < 0) { r + b }`, and record negative divisors. Floats floor too, but the formulas are for ints: `1.0 // 0.1` is 9.0 where `(1.0 / 0.1).floor()` is 10. A zero divisor raises ZeroDivisionError for ints and floats, where Rust panics for ints and gives an infinity or NaN for floats. Ints never overflow in Python, but `i64::MIN / -1` and `i64::MIN % -1` panic in Rust: use `checked_div` for the first and `wrapping_rem` for the second, whose answer is 0.
- **Hash iteration order** (High): Set and map iteration order comes from the source language's hash function. A port cannot reproduce it: sort before output, or make the order part of the contract.
- **Concurrency** (Medium): Threads, goroutines and locks need a design in Rust (channels, Send/Sync), not a line-by-line translation; keep concurrency in the caller where possible.
- **Runtime changes to code** (High): Code that rewrites classes or modules at runtime has no Rust equivalent: keep it in the source language and port the stable parts.
- **numpy array parameters** (High): `record` passes JSON values, never numpy arrays, so a function that takes `np.ndarray` gets no valid cases on the unit path. Record the app instead (`app record`, `app replay`), or port the function together with a caller that takes and returns plain lists.
- **Clock and random numbers** (Low): Results that depend on the time or on random numbers differ on every run, so a plain recording cannot pin them down. Record with `record --pin-clock` (TS/JS with the napi bridge, Python): `Date.now()`, `new Date()` and `Math.random` (`time.time`, `datetime.now` and `random`) then return fixed values during record, diff and gate, and the port reads the same ones from `src/port/pinned.rs` (`now_ms()`, `random()`, a documented mulberry32). Or pass the time and the seed in as parameters.
- **State outside the arguments (globals, environment)** (Medium): A function that reads or changes a module, package or global variable, or reads the environment, does not depend on its arguments alone: a port owns a second copy of the variable (other code of the source module no longer sees its changes) and a recording holds this machine's value. `bridge` keeps such an export in the source language; port it together with the state, or pass the state in as a parameter.
