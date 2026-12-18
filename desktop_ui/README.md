# VietDub Studio 1.0.0

This directory contains the VietDub Studio desktop interface. Use `run_local_client.bat` on Windows or build the Qt application with CMake.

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
python -m pip install -r desktop_ui/requirements-build.txt
cmake -S desktop_ui -B build -G Ninja -DSTUDIO_PROTECTED=ON -DVIETDUB_VERSION=1.0.1 -DCMAKE_BUILD_TYPE=Release
cmake --build build --target capcap_ui
python desktop_ui/package_update.py build VietDub-1.0.1-linux-x64.zip
```

Dùng đúng Python của máy đích, cùng phiên bản CPython, nền tảng và kiến trúc. Cần trình biên dịch C và Python headers cho Cython. Trên Windows dùng bộ công cụ C/C++ tương thích với CPython. Có thể đặt STUDIO_BUILD_JOBS để đổi số tiến trình biên dịch (mặc định 4).

Chỉ phân phối ZIP do package_update.py tạo. Thư mục build chứa bản sao mã Python, mã C trung gian và tệp QML. ZIP dùng thư viện Python native, QML đã biên dịch và dữ liệu danh mục công khai. Các prompt nằm trong mô-đun native, vẫn có thể trích xuất khi chạy. Không đưa khóa bí mật vào bản phân phối.

**Chuyển từ bản cũ**. Trình cập nhật cũ yêu cầu tệp .py nên lần đầu phải cài trực tiếp bản mới vào thư mục riêng với đúng runtime. Không chép đè lên thư mục mã nguồn cũ. ZIP cập nhật không chứa Qt, môi trường .venv, FFmpeg, tài nguyên hoặc mô hình. Khi chạy từ thư mục riêng, đặt VIETDUB_WORKSPACE trỏ đến thư mục runtime chứa .venv, bin, assets và models. Khi đóng gói bộ cài đầu tiên, đặt runtime cạnh tệp chạy và không đặt biến này để ứng dụng tự mở bản cập nhật đã cài. Dùng đúng phiên bản Qt dùng lúc biên dịch QML.

Từ bản 1.0.2, dùng liên kết ZIP công khai của GitHub Releases hoặc HTTPS trực tiếp. Bản 1.0.1 chỉ hỗ trợ HTTPS không chuyển hướng, nên cần cài 1.0.2 trực tiếp hoặc phát hành bản chuyển tiếp qua máy chủ HTTPS trực tiếp.

### GitHub Releases

Giữ mã nguồn trong repo riêng tư. Dùng repo công khai riêng cho các bản phát hành, vì GitHub cũng cung cấp kho mã của tag cho người tải. Không đưa token GitHub vào ứng dụng.

Ví dụ sau khi build 1.0.3, thay OWNER/REPO bằng repo phát hành. Lệnh đầu kiểm tra cục bộ. Lệnh thứ hai dùng GitHub CLI để tạo bản nháp và tải ZIP lên. Có thể truyền đồng thời ZIP Linux và Windows cùng phiên bản.

```sh
python desktop_ui/github_release.py --repo OWNER/REPO VietDub-1.0.3-linux-x64.zip
python desktop_ui/github_release.py --repo OWNER/REPO --draft VietDub-1.0.3-linux-x64.zip
```

Trên GitHub, kiểm tra tệp đính kèm rồi chọn Publish release. Dùng URL chứa /releases/download/v1.0.3/ và đúng tên ZIP, không dùng Source code hoặc URL trang release. Kiểm tra tải được khi chưa đăng nhập. Trong Admin chọn nền tảng, nhập phiên bản khớp với build, URL và SHA-256 mà lệnh đóng gói in ra. Không dùng bộ cài EXE hoặc tar.gz. Giới hạn tải 256 MiB và giải nén 512 MiB.

Trong app, vào Key → Kiểm tra cập nhật → Cài và khởi động lại. Ứng dụng giữ các bản trong StudioUpdates ở AppLocalDataLocation. Bản cài ban đầu vẫn là điểm khởi chạy và cung cấp môi trường Python, Qt, model, FFmpeg và dữ liệu dùng chung. Bản cập nhật gồm giao diện, thư viện Rust, worker và mã app. Nếu cần thay đổi các thư viện hệ thống hoặc Python, phát hành bộ cài đầy đủ.

Chỉ chuyển current.json sau khi bản mới báo sẵn sàng. Nếu bản đã cài gặp lỗi sau này, mở chương trình gốc với --original để bỏ qua bản cập nhật. Muốn quay hẳn về bản gốc, đóng app và đổi tên current.json. Không xoá thư mục dự án hoặc model.

### Cài tài nguyên khi mở Studio

Khi mở ứng dụng, worker kiểm tra RapidOCR, SenseVoice, Nemotron, ERes2Net, Piper tiếng Việt và tiếng Anh, VieNeu. Studio chỉ tải các gói thiếu. Thanh tiến độ tổng chia đều theo gói, phần trăm bên tên gói là tiến độ của gói hiện tại. Chọn Thử lại để kiểm tra lại sau lỗi hoặc Để sau để dùng các tài nguyên đã cài. Whisper, CUDA và OmniVoice vẫn là tùy chọn.

Để tạo bản thử Linux x64, dùng môi trường Python sạch có đầy đủ thư viện chạy ứng dụng, PySide6 trùng phiên bản Qt của bản build và FFmpeg, FFprobe trong PATH. Chạy `bash desktop_ui/package_linux.sh /duong/dan/VietDub-1.0.3-linux-x64.zip /thu/muc/dich` với thư mục đích chưa chứa bản cùng tên. Giải nén ZIP có đuôi -portable.zip vào thư mục có quyền ghi rồi chạy `./VietDub`. Dùng ZIP nhỏ không có đuôi -portable cho Admin cập nhật. Bản thử yêu cầu Linux x64 tương thích với glibc và thư viện hệ thống trên máy build.

### Rust acceleration

Run `python desktop_ui/build_accel.py` with the worker's Python environment
after installing NumPy and the host Rust toolchain. On Windows use the native
MSVC Rust toolchain for CPython, independently of Qt's MinGW timeline DLL.
The script builds a Release extension in `app/`. Rebuild when changing Python
versions. Source runs retain the Python fallback. The protected update packager
always builds and checks its own copy in the staging directory.

### Quản lý bộ nhớ

Vào **Tài nguyên và model → Hiệu năng**. Cấu hình được lưu trên máy và áp
dụng khi bắt đầu tác vụ tiếp theo. Tự động chọn theo RAM khả dụng. Tiết kiệm
RAM chạy lần lượt STT và OCR, thu nhỏ lô nhận dạng và giới hạn số luồng.
Cân bằng và Hiệu năng cao cho phép chạy song song khi đủ bộ nhớ. Tùy chỉnh
đặt mục tiêu RAM, VRAM và số luồng cho các engine hỗ trợ. Các mục tiêu này
điều chỉnh lịch chạy và kích thước lô. Model vẫn cần đủ bộ nhớ để nạp.

Nhật ký hiển thị CPU toàn máy, RAM của worker và các tiến trình con, RAM
khả dụng, cùng số liệu GPU NVIDIA số 0 nếu nvidia-smi hoạt động. Các đỉnh
theo bước là số đo toàn tác vụ khi bước đó đang chạy, có thể bao gồm bước
chạy song song. Bản cài cũ thiếu psutil cần cập nhật môi trường Python
hoặc dùng gói đầy đủ để xem số liệu trực tiếp.

Mặc định giữ tổng cộng 1024 MiB kết quả OCR và STT. Khi bắt đầu và kết
thúc tác vụ xử lý, worker dọn các tệp kết quả tự sinh cũ nhất trong
`temp/studio_ocr` và `temp/studio_stt`. Các bộ đệm trộn âm thanh lớn có
thể dùng tệp tạm ở `~/.cache/VietDub/mix`. Cần đủ dung lượng đĩa cho chúng.
