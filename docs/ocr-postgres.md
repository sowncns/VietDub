# Quét phụ đề qua PostgreSQL trên VPS

Chỉ bật cho máy và người dùng tin cậy. Dùng database riêng, cùng phiên bản source ở hai đầu.
Máy khách gửi vùng ảnh PNG sau lọc khung trống và lặp. Worker đọc từng ảnh bằng RapidOCR.
Chế độ adaptive dùng cạnh 416 px cố định trên VPS. Ghép câu và xuất SRT vẫn chạy trên máy khách.

## Ubuntu trên VPS

Chạy từ thư mục repo. Dùng tài khoản PostgreSQL riêng có quyền tạo bảng trong database vietdub.
Ví dụ bên dưới dùng xác thực peer qua socket với user Linux cùng tên, trên PostgreSQL mới.

```bash
sudo apt-get update
sudo apt-get install -y postgresql python3-venv
sudo systemctl enable --now postgresql
sudo -u postgres createuser "$USER"
sudo -u postgres createdb -O "$USER" vietdub
sudo -u postgres psql -c "\password $USER"
python3 -m venv .venv-vps
source .venv-vps/bin/activate
pip install 'psycopg[binary]>=3.2,<4' rapidocr==3.10.1 'onnxruntime>=1.20,<2' opencv-python-headless numpy
export VIETDUB_PG_DSN='dbname=vietdub'
python app/ocr_postgres.py --init
export CAPCAP_DEVICE=cpu STUDIO_THREADS=2
python app/ocr_postgres.py
```

Giữ worker chạy. Nếu thiếu model, sao chép thư mục model RapidOCR đang dùng vào
models/rapidocr/models trên VPS. Không mở cổng 5432 ra Internet.

## Windows trong thư mục dự án

Mở một terminal giữ đường hầm SSH, thay USER và VPS bằng thông tin máy thuê.

```powershell
ssh -N -L 127.0.0.1:55432:127.0.0.1:5432 USER@VPS
```

Trong terminal thứ hai, đặt mật khẩu bằng file pgpass của libpq ở
%APPDATA%\postgresql\pgpass.conf với dòng 127.0.0.1:55432:vietdub:USER:PASSWORD.
Giới hạn quyền đọc file cho tài khoản hiện tại. Xóa dòng này trước khi trả máy.

```powershell
.\.venv\Scripts\python.exe -m pip install "psycopg[binary]>=3.2,<4"
$env:VIETDUB_PG_DSN='host=127.0.0.1 port=55432 dbname=vietdub user=USER'
$env:OCR_POSTGRES='1'
.\run_local_client.bat
```

Tắt ứng dụng và chạy lại với OCR_POSTGRES=0 để dùng local. Chọn quét lại nếu đã có cache.

## Giới hạn

Mỗi tháng UTC, database cấp tối đa 20 GB PNG và 100.000 lô cho mọi máy khách cộng lại.
Mỗi lô tối đa 8 ảnh và 4 MiB. Hàng đợi tối đa 32 lô và 32 MiB. Ngừng nhận khi
database đã đạt 1 GiB. Không hoàn lại lượt lỗi. Chờ tối đa 180 giây mỗi lô.
Worker xóa ảnh khi ghi kết quả. Client xóa hàng sau khi nhận. Worker hoặc lần
đặt chỗ sau dọn hàng bỏ dở quá 5 phút. PostgreSQL có thể giữ dữ liệu trong WAL và backup.

Xem mức dùng bằng SELECT * FROM vietdub_usage ORDER BY month DESC;
Đây là ngưỡng ứng dụng cho client chuẩn, không đo lưu lượng OCI, WAL, ổ đĩa thực,
dịch vụ khác hoặc giờ máy. Không tự tạo hay nâng cấp tài nguyên Oracle.
Kiểm tra hạn mức toàn tenancy và chỉ dùng tài nguyên Always Free trong home region.

## Máy Windows đã cấu hình VPS VietDub

Chạy `scripts\VietDub-OCR-VPS.cmd` từ bản source local. Thêm đối số `check` để chỉ
kết nối và kiểm tra database. Launcher dùng khóa SSH riêng của máy
`%USERPROFILE%\.ssh\vietdub_oracle_ed25519` và file `%USERPROFILE%\.ssh\vietdub-ocr.pgpass`
dành cho user vdocr_client, database vietdub_ocr, host 127.0.0.1, port 55432.
Đường hầm SSH chạy nền và có thể dùng lại sau khi đóng UI. Máy mới cần được cấp
quyền riêng. Git không chứa thông tin đăng nhập. Không sao chép khóa quản trị
sang máy thuê. Dịch vụ systemd mẫu trong scripts/vietdub-ocr.service dùng user
vdocr, đường dẫn /opt/vietdub-ocr và database vietdub_ocr riêng, khác ví dụ
chạy thủ công ở trên.
