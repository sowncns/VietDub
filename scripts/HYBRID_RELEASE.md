# Phát hành kết hợp

Chạy tại thư mục dự án với Python 3.11+, GitHub CLI đã đăng nhập và đúng commit mới nhất trên main. Hai máy phải dùng cùng mã nguồn và phiên bản. Công cụ ghép bộ cài dùng repo hiện tại làm nơi phát hành.

## Máy Linux x64

Dùng môi trường build Linux đã chuẩn bị của VietDub với Qt, Rust, Ninja, .venv sạch dành cho phát hành, mô hình Silero, FFmpeg và dpkg-deb. Ví dụ cho phiên bản 1.0.2, chạy hai lệnh sau để GitHub build Windows song song với máy Linux.

```bash
python3 scripts/hybrid_release.py start 1.0.2
bash scripts/build_deb.sh 1.0.2
```

Khi GitHub hoàn tất và tạo bản nháp chứa EXE, chạy lệnh ghép file. File DEB mặc định nằm trong buildapp.

```bash
python3 scripts/hybrid_release.py attach 1.0.2
```

## Máy Windows x64

Chạy cùng lệnh start bằng Python trên Windows. GitHub sẽ chỉ build Linux. Tạo EXE bằng Qt MinGW và Inno Setup theo các bước build-windows trong workflow. Dùng lệnh attach với đường dẫn file nếu nằm ngoài buildapp.

```powershell
python scripts/hybrid_release.py start 1.0.2
# Sau khi có EXE trên máy và DEB trong bản nháp
python scripts/hybrid_release.py attach 1.0.2 .\VietDub-1.0.2-windows-x64-setup.exe
```

Kiểm tra hai bộ cài và SHA-256 trước khi phát hành bản nháp. Lệnh attach kiểm tra HEAD của thư mục hiện tại với commit bản nháp. Người build cần bảo đảm bộ cài đã tạo từ chính commit đó. Nếu đã chạy start thì không push commit có tiêu đề chỉ gồm số phiên bản vì thao tác đó kích hoạt cả hai bản build.

Có thể chọn cloud_build trong Actions → Build and release → Run workflow. Giá trị windows hoặc linux là hệ điều hành chạy trên GitHub. Giá trị both giữ cách build cả hai trên GitHub.
