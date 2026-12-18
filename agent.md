# VietDub Studio — Kế hoạch cải thiện độ nét khi xuất 2K/4K

Ghi ngày 18/12/2026. Đã triển khai bản thử nghiệm Linux CPU. Ưu tiên video hoạt hình Trung Quốc, cả ngang và dọc.

## Trạng thái bản thử nghiệm

- Trong Xuất video, chọn độ phân giải, tỉ lệ khung, chất lượng nén và chế độ tăng cường. Xem thử dùng cùng tùy chọn tại vị trí đang phát.
- Vào Tài nguyên → Tăng nét để tải trọng số trực tiếp từ bản phát hành Real-ESRGAN v0.2.5.0. AI Anime và AI Anime đa khung hình dùng realesr-animevideov3. AI người thật dùng realesr-general-x4v3. Bản cập nhật yêu cầu môi trường Python có ONNX, ONNX Runtime và PyAV.
- Các model có hệ số gốc ×4. Mức ×2 giới hạn kích thước ảnh trung gian sau suy luận. Chế độ đa khung hình thử nghiệm căn chỉnh khung trước bằng luồng quang học và trộn vùng tương đồng trước khi chạy model một ảnh. Không phải model phục hồi video được huấn luyện trên chuỗi khung hình.
- Đã kiểm tra trên CPU Linux với nguồn tổng hợp. Còn cần đánh giá chất lượng trên phim thực tế và thử phần cứng Windows, CUDA, FP16, NVENC, AMD. Vulkan chưa được tích hợp.

## Hiện trạng trước khi triển khai

- `desktop_ui/qml/components/Jobs.qml` gửi lựa chọn độ phân giải dưới dạng chiều cao 720, 1080, 1440 hoặc 2160.
- `desktop_ui/worker.py` trong `render()` vẽ phụ đề trước khi đổi kích thước, dùng FFmpeg scale hoặc `app/video_layout.py`, sau đó mã hóa H.264 bằng libx264, preset veryfast, CRF 18. Phóng to đơn thuần không phục hồi chi tiết đã mất.
- Với khung 9:16, chọn 2160p hiện cho khoảng 1216 × 2160. Cần sửa cả trường hợp giữ tỉ lệ nguồn và chọn khung dọc thủ công.

## Thứ tự làm tiếp

1. **Sửa kích thước đầu ra.** Rà soát `app/output_geometry.py` để dùng chung phép tính. Khi chọn độ phân giải cụ thể, lấy cạnh ngắn làm chuẩn, giữ tỉ lệ và kích thước chẵn. Giữ nguyên tùy chọn kích thước gốc. Hiển thị số pixel thực tế trước khi xuất.

   | Lựa chọn | Ngang 16:9 | Dọc 9:16 |
   | --- | --- | --- |
   | 2K / 1440p | 2560 × 1440 | 1440 × 2560 |
   | 4K / 2160p | 3840 × 2160 | 2160 × 3840 |

2. **Thêm mục Tăng cường chất lượng video** trong form xuất. Giữ Tiêu chuẩn làm mặc định. Thêm Nâng cao với giảm nhiễu tùy chỉnh, Lanczos và làm nét nhẹ. Tránh làm nét vùng đã chủ động làm mờ để che chữ hoặc logo.
3. **Thêm AI Anime** với Real-ESRGAN Anime. Kiểm tra giấy phép model trước khi phân phối. Cho tải model trong Tài nguyên, kiểm tra SHA-256, chọn CPU/GPU trên Linux và Windows. Chia ảnh thành ô khi thiếu VRAM. Cho chọn mức phóng đại phù hợp model và đưa về đúng kích thước đích. Báo rõ nếu thiếu model hoặc hết bộ nhớ. AI có thể tạo thêm chi tiết sai.
4. **Vẽ phụ đề ở độ phân giải cuối** sau khi xử lý hình. Quy đổi tọa độ, cỡ chữ, viền và vùng FX theo khung hình sau khi cắt, lật, xoay hoặc thêm nền. Giữ đồng bộ âm thanh và lời thoại.
5. **Xem thử 5 giây** tại vị trí phát với cùng cấu hình xuất. Thêm lựa chọn chất lượng nén và NVENC khi khả dụng, giữ libx264 cho CPU. Bổ sung FPS và thời gian còn lại cho tiến trình hiện có. Chỉ báo 100% khi lưu thành công.
6. **Để sau** phần Real-ESRGAN cho video người thật và phục hồi nhiều khung hình. Đánh giá tốc độ, độ ổn định giữa các khung hình và mức dùng VRAM trước khi đưa vào app.

## Kiểm thử trước khi phát hành

- Dùng nguồn 720p và 1080p, thử ngang, dọc, metadata xoay, tỉ lệ gốc, 1:1 và 4:5. Dùng ffprobe kiểm tra kích thước, FPS, thời lượng và âm thanh.
- So sánh cùng khung hình ở mức phóng 100% giữa Tiêu chuẩn, Nâng cao và AI Anime. Kiểm tra nét tóc, viền nhân vật, nhiễu, quầng sáng, nhấp nháy và chữ phụ đề.
- Kiểm tra vị trí phụ đề và vùng mờ khi đổi tỉ lệ, video cắt ghép có lồng tiếng, xem thử và xuất thật.
- Thử thiếu model, GPU không hỗ trợ, hủy giữa chừng và hàng đợi nhiều video. Dọn tệp tạm và đặt lại tiến trình cho từng video.

## AI cao cấp đa khung hình — kế hoạch GPU

Ưu tiên xử lý cục bộ trên GPU, không cần dịch vụ AI trả phí. Dùng các khung hình liền kề để phục hồi chi tiết, giảm nhiễu và hạn chế nhấp nháy. Tách lựa chọn GPU chạy AI khỏi bộ mã hóa video như NVENC.

- Tự nhận diện GPU, VRAM còn trống và khả năng chạy model. Hiển thị tên GPU, chế độ thực tế và cho người dùng chọn thiết bị.
- Với NVIDIA, ưu tiên CUDA và thử FP16 nếu model hỗ trợ. Với AMD, đánh giá Vulkan hoặc ROCm theo model, hệ điều hành và driver. Chỉ bật lựa chọn đã kiểm tra tương thích.
- Dùng 8 GB VRAM làm mốc thử nghiệm ban đầu, không coi là yêu cầu tối thiểu. Chọn kích thước ô và số khung hình xử lý cùng lúc theo VRAM thực tế và giới hạn của model.
- Khi thiếu VRAM, thử giảm kích thước ô có phần chồng lấn để tránh đường nối. Nếu model cho phép, giảm số khung hình xử lý cùng lúc. Không gộp khung hình thuộc hai cảnh khác nhau.
- Nếu GPU không tương thích hoặc vẫn thiếu bộ nhớ, báo rõ và cho chọn AI Anime, Nâng cao hoặc CPU nếu model hỗ trợ. Không tự chuyển sang CPU khi chưa thông báo vì thời gian xuất có thể tăng mạnh.
- Dùng bản xem thử 5 giây để đo FPS, VRAM cao nhất và ước tính thời gian xuất. So sánh FP16 với FP32, kiểm tra bóng mờ ở cảnh chuyển động nhanh, đường nối giữa các ô và nhấp nháy khi chuyển cảnh.
