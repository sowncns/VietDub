# Tối ưu kiến trúc xuất video Studio — 19/12/2026

Đã thử trên Linux CPU, chưa đo trên GPU. Giữ Qt/QML, Python điều phối và FFmpeg. Chỉ chuyển phần xử lý khung hình sang C++/CUDA hoặc Rust khi số liệu cho thấy cần thiết.

## Hiện trạng và điểm cần đo

- `desktop_ui/qml/components/Jobs.qml` gửi lựa chọn Tự động, CPU hoặc NVENC. `desktop_ui/worker.py` trong `render()` ghép hiệu ứng, phụ đề và âm thanh bằng FFmpeg, cho phép giữ luồng H.264 khi chỉ thay tiếng. NVENC tăng tốc khâu mã hóa. Các bộ lọc hiện tại chủ yếu chạy trên CPU.
- `app/services/studio_enhance.py` trong `pipe_video()` nhận RGB24 từ FFmpeg qua PyAV, xử lý từng khung bằng NumPy, RIFE hoặc Real-ESRGAN rồi gửi RGB24 về FFmpeg qua NUT. Ở 3840 × 2160, 60 FPS, riêng một chiều RGB24 tương đương 1,49 GB/s dữ liệu thô. Đây là phép tính dung lượng, chưa phải số đo truyền PCIe.
- Phân biệt luồng Studio với `app/workflows/export_workflow.py` dùng cho hàng đợi và API. Kiểm tra đúng điểm gọi trước khi sửa.

## P0 — Đo hiệu năng và bỏ công việc thừa

- [ ] Lập mốc so sánh trên cùng máy và cùng đoạn phim. Đo thời gian toàn tác vụ, FPS xuất, CPU, GPU, RAM và VRAM đỉnh. Tách thời gian nạp model, giải mã, AI, lọc, mã hóa và lưu tệp khi đo được. Ghi rõ thiết bị AI và encoder thực tế.
- [x] Thêm chế độ Tự động. Thử NVENC với codec và kích thước đích, báo rõ khi chuyển sang CPU nếu không khả dụng. Giữ lựa chọn CPU hoặc NVENC thủ công và tách biệt với thiết bị chạy AI.
- [x] Dùng `-c:v copy` khi chỉ thay hoặc trộn âm thanh, codec tương thích MP4 và người dùng muốn giữ nguyên luồng hình. Bỏ bộ lọc video kể cả `null` ở nhánh này. Nếu cắt ghép, đổi FPS, kích thước, codec, áp hiệu ứng, phụ đề cứng hoặc AI thì dùng nhánh render.

## P1 — Tối ưu theo kết quả đo

- [ ] Thử NVDEC và scale CUDA trên cấu hình hỗ trợ. Đo cả chi phí chuyển khung hình về CPU cho phụ đề, mask hoặc bộ lọc chưa chạy được trên GPU.
- [ ] Thử chạy chồng các bước giải mã, AI và mã hóa bằng hàng đợi giới hạn theo bộ nhớ. Bảo toàn thứ tự khung, timestamp, đồng bộ tiếng và khả năng hủy tác vụ.
- [ ] Đánh giá ONNX Runtime I/O Binding để giữ tensor trên GPU giữa các bước tương thích. Đo chi phí hai đầu NumPy/PyAV trước và sau thay đổi.

## P2 — Thử nghiệm chuyên sâu

- [ ] Đánh giá ghép lớp hình ảnh trên GPU và TensorRT nếu khâu tương ứng vẫn là điểm nghẽn. Giữ đường chạy CPU cho máy không hỗ trợ.

## Kiểm tra trước khi bật mặc định

- [ ] So sánh trước và sau với ba ca gồm chỉ thay tiếng, xuất có phụ đề/logo/vùng mờ và xuất 4K có AI. Thử thêm RIFE bật và tắt trên cùng nguồn.
- [ ] Dùng ffprobe kiểm tra codec, kích thước, FPS, thời lượng và timestamp. Với stream copy, đối chiếu hash các khung hình đã giải mã. Kiểm tra đồng bộ tiếng ở đầu, giữa và cuối video.
- [ ] So sánh chất lượng hình và dung lượng tệp ở cùng mục tiêu chất lượng. Thử thiếu VRAM, NVENC lỗi, hủy tác vụ và xuất liên tiếp nhiều video. Ghi kết quả đo vào mục này trước khi kết luận mức tăng tốc.

## Kết quả thử cục bộ ngày 19/12/2026

- Tự động thử NVENC ở kích thước đích trước khi render. Khi phép thử lỗi hoặc quá hạn, ứng dụng báo chuyển sang CPU. Chọn NVENC thủ công vẫn báo lỗi nếu không dùng được. Đã mô phỏng các trường hợp này trong `tests/test_studio_export.py`.
- Tùy chọn giữ hình mặc định tắt. Đo riêng hàm render với nguồn testsrc2 H.264 1920×1080, 30 FPS, 6 giây, âm lượng gốc 30%, ba lần mỗi chế độ. Trung vị libx264 veryfast CRF 18 là 0,723 giây, giữ hình 0,092 giây. Tệp lần cuối lần lượt 6,54 MB và 11,70 MB do giữ nguyên luồng nguồn. Không suy rộng cho tác vụ có hiệu ứng.
- Kiểm thử thay tiếng bằng FFmpeg thật xác nhận dữ liệu H.264 và hình giải mã khớp nguồn, âm thanh thay đổi và thời lượng hai luồng đúng. Nhật ký xuất hiển thị bộ mã hóa, thời gian xử lý, lưu tệp và FPS nếu có số khung. Monitor hiện có lấy mẫu CPU, RAM và GPU khi khả dụng.
- P1 đã thử đọc trước một khung RGB24 khi bộ đệm cho phép. Thử 90 khung 720p với GaussianBlur thay cho model, ba lần mỗi chế độ, trung vị từ 0,429 xuống 0,405 giây. So sánh framemd5 khớp cả thời điểm và dữ liệu hình. Cần đo lại với model thật, RIFE và GPU trước khi kết luận về tốc độ AI.
