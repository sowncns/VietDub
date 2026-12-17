# CapCap OCR

Rust xếp hàng tối đa 64 yêu cầu trong mỗi tiến trình CapCap, gồm cả yêu cầu
đang chạy. Mỗi lần chỉ một worker Python đọc video. Đường dẫn, thiết lập OCR,
tiến độ và kết quả đi qua hai đường ống JSON UTF-8. Không mở cổng mạng.

Worker giữ model trong RAM giữa các yêu cầu và thoát sau 120 giây rảnh.
Nếu hủy tác vụ đang chạy, worker dừng. Nếu worker bị lỗi, tác vụ hiện tại
báo lỗi và yêu cầu kế tiếp khởi tạo worker mới. Thời gian chờ khi đang chạy
là 300 giây kể từ lúc bắt đầu hoặc lần báo tiến độ gần nhất.

## Linux CPU

Luồng này chỉ quét phụ đề cứng bằng RapidOCR và xuất JSON. Chưa bao gồm
trình biên tập Qt, Windows OCR, dịch thuật hay lồng tiếng. Đã thử chương
trình dòng lệnh trên Windows, chưa thử trên máy Linux thật.

Cần Python 3.11 kèm venv, Rust stable có Cargo, trình liên kết C, FFmpeg và
FFprobe trong PATH. Chạy từ thư mục gốc sau khi giải nén. Lần cài đầu cần
mạng để tải thư viện. Model PP-OCRv4 nằm trong `models/rapidocr/models`.
Nếu dùng bản Git, chép thư mục model từ máy Windows vì Git bỏ qua thư mục này.

```bash
bash scripts/setup_ocr_linux.sh
.venv-ocr-linux/bin/python app/ocr_cli.py --check
.venv-ocr-linux/bin/python app/ocr_cli.py "video.mp4" --language zh --start 0 --end 15 --output sample.json
```

Bỏ `--start` và `--end` để chạy toàn video. Chọn `--region top`,
`--region bottom` hoặc `--region full`. Mặc định là vùng dưới và chất lượng
`adaptive`. Dùng `--language en` cho tiếng Anh. Chương trình không ghi đè tệp có sẵn.
Mỗi lần gọi CLI tạo một phiên riêng. Phần lọc ảnh sử dụng OpenCV và NumPy
khi không có thư viện tăng tốc PyO3.

## Windows chạy từ mã nguồn

Trong PowerShell ở thư mục dự án, chạy `./scripts/build_rust_core.ps1`.
Sau khi mở lại CapCap, OCR dùng Rust nếu tìm thấy tệp thực thi trong
`rust_core/target/release`. Đặt `CAPCAP_RUST_CORE=0` để dùng luồng tại chỗ.
Bản đóng gói PyInstaller và yêu cầu truyền sẵn đối tượng model vẫn dùng
luồng tại chỗ.
