# QTC Navy V6 · 1.2

Dựng bằng `python app/navy_assets/qtc-navy-ai-v6-1.2.0/render.py <thư-mục-tập>/episode.json`. Dùng Python có NumPy, Pillow, Node với Canvas của Finance V6 và FFmpeg. Bản MP4, kết quả kiểm tra và mã SHA-256 nằm cạnh kế hoạch tập.

## Lập kế hoạch

Đếm toàn bộ frame trên timeline 30 fps. Phân nửa cho demo, làm tròn lên một frame khi tổng lẻ. Sau khi giữ 143 frame cho intro và 328 cho CTA, phần dư là ngân sách B-roll. Ví dụ, 1.889 frame dành 945 cho demo và 473 cho B-roll. Nếu thời lượng quá ngắn để giữ hai đầu và các bước demo đủ đọc, cần đổi kế hoạch hoặc dùng mẫu khác.

Mỗi cảnh demo dùng `component=explain`, video người nói thu nhỏ và `props.demo` tương ứng. Chọn `flow` để giải thích dòng chuyển, `spread` cho hai lãi suất, `costs` cho các khoản khấu trừ, `services` cho quan hệ giữa hai đối tượng, `drivers` cho các yếu tố cùng dẫn tới một kết quả. Khai ba mốc `reveal` theo frame cục bộ của từng cảnh. Chốt thời điểm từ transcript của tập và giữ kết quả cuối ít nhất một giây. Mỗi B-roll có từ khóa, hành động nhìn thấy, nguồn và quyền sử dụng.

## Âm thanh

`style.json` ánh xạ thao tác hình sang âm thanh và mức đỉnh tối đa. Renderer đặt đỉnh năng lượng theo frame của sự kiện, điều chỉnh theo giọng tại chỗ và dùng một cue chuyển cảnh khi vào B-roll. Có thể dùng `soundFrame` để dời cue B-roll đến hành động trong cảnh. Bảng nguồn và mã băm của từng hiệu ứng nằm trong `sfx/library.json`.

`qc.json` ghi số frame theo loại cảnh, chuyển động presenter, độ lớn tiếng, mức đỉnh và phép đối chiếu từng hiệu ứng trên AAC cuối với stem riêng sau khi loại tín hiệu tương quan với giọng. Kiểm nghe lại đúng MP4 ở 1× để duyệt độ rõ của từng chữ.
