# VietDub Studio 1.0.0

This directory is the new desktop interface. It is independent from the legacy
PySide6 UI under `ui/`.

## Stack

- Qt 6 Quick/QML for the desktop interface
- Rust for native commands and high-throughput timeline operations
- Python worker process for AI, OCR, STT and TTS

## Layout contract

The UI is split into four stable regions.

```text
Project bar
Tool rail | Preview canvas | Inspector
          Timeline
```

Stage 3 imports one video per project. Studio stores new .ccstudio files and
JPEG thumbnails in `%LOCALAPPDATA%\CapCap\CapCap\Studio`. Copies reference
the same original video. Keep it at its original path. Legacy projects are
separate. Stage 4 requires Qt Multimedia with the FFmpeg backend. Space toggles
playback, Left and Right seek five seconds, Home rewinds and M toggles mute.
The output selector defaults to the system device and resets to it when the
device list changes. Click or drag the timeline ruler to seek. Use the wheel to
zoom at the pointer and Shift + wheel to scroll horizontally.

S1 holds the original captions. Each translation creates a separate subtitle
track. Click a track header to style the whole track. Its eye toggles preview
and rendering. Dubbing uses the newest visible subtitle track, while translation
uses S1 when available. V1 and A1 share cuts, so either lock protects both
tracks from trimming. Horizontal and vertical flips affect the footage only.

Run `.venv\Scripts\python.exe desktop_ui\check_layout.py path-to-video.mp4`
with a local clip longer than six seconds containing audio and video. This
exercises QML with PySide6, separately from the native CMake build.

Stage 5 builds a Rust DLL with the x86_64-pc-windows-gnu target and Qt's
MinGW compiler. Install the target using `rustup target add x86_64-pc-windows-gnu`
and build once before running the playback checks.

Use Ctrl+B at the playhead to split. Drag a clip to another clip to reorder
it, or drag an edge inward to shorten it. Video and original sound stay
linked. Join works for adjacent source intervals. Delete keeps at least
one clip. Ctrl+Z and Ctrl+Y navigate the last 50 edits in the open session.
Changes are saved immediately to the current Studio project. Save a copy
first to preserve an earlier cut. Export is planned for Stage 8.

## Build

Run `desktop_ui\run.bat` on the configured Windows workstation. It uses Qt
6.8.3, MinGW 13.1, CMake and Ninja under `%LOCALAPPDATA%\CapCapQt`.

## Implementation stages

Each stage requires a passing check before moving to the next.

| Stage | Scope | Check |
|---|---|---|
| 1 | SDK and independent QML shell | Build and launch with all five regions visible |
| 2 | Navigation, Vietnamese labels, shortcuts and resizable panels | Switch tools and resize at 1280×720 and 1920×1080 |
| 3 | Project home and media import | Open, save a copy and reopen without modifying the original |
| 4 | Video player and audio | Play, pause, seek and switch audio devices on real media |
| 5 | Timeline and Rust integration | Split, trim, undo, redo and verify saved timing |
| 6 | Subtitle inspector, blur and mask | Check overlays against source coordinates on portrait and landscape clips |
| 7 | Python worker, OCR, STT, translation and TTS | Run a short clip, cancel and retry a failed step |
| 8 | Export and queue | Compare preview to rendered frames and resume interrupted jobs |
| 9 | Settings, packaging and migration | Test clean Windows installation and opening legacy project copies |


## Phát hành bản cập nhật VietDub Studio

Tạo bản build riêng cho Linux x64 hoặc Windows x64 bằng bộ Qt và Rust tương thích với bản cài ban đầu. Trong thư mục gốc của dự án, dùng ví dụ sau với phiên bản mới hơn bản đang chạy.

```sh
cmake -S desktop_ui -B build -G Ninja -DVIETDUB_VERSION=1.0.1 -DCMAKE_BUILD_TYPE=Release
cmake --build build --target capcap_ui
python desktop_ui/package_update.py build VietDub-1.0.1-linux-x64.zip
```

Đưa ZIP lên đường dẫn HTTPS trực tiếp, không chuyển hướng. Trong Admin chọn nền tảng, nhập phiên bản khớp với build, URL và SHA-256 mà lệnh đóng gói in ra. Không dùng bộ cài EXE hoặc tar.gz. Giới hạn tải 256 MiB và giải nén 512 MiB.

Trong app, vào Key → Kiểm tra cập nhật → Cài và khởi động lại. Ứng dụng giữ các bản trong StudioUpdates ở AppLocalDataLocation. Bản cài ban đầu vẫn là điểm khởi chạy và cung cấp môi trường Python, Qt, model, FFmpeg và dữ liệu dùng chung. Bản cập nhật gồm giao diện, thư viện Rust, worker và mã app. Nếu cần thay đổi các thư viện hệ thống hoặc Python, phát hành bộ cài đầy đủ.

Chỉ chuyển current.json sau khi bản mới báo sẵn sàng. Nếu bản đã cài gặp lỗi sau này, mở chương trình gốc với --original để bỏ qua bản cập nhật. Muốn quay hẳn về bản gốc, đóng app và đổi tên current.json. Không xoá thư mục dự án hoặc model.
