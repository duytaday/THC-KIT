# QuanTechCap · Flow V11 1.0.0

Áp dụng cho video talking head dọc 720 × 1280, 30 fps. Phiên bản này khóa component intro, CTA, viền avatar, font, cue âm thanh và bộ chấm bằng SHA-256 trong `lock.json`. Đổi các yếu tố đó tạo phiên bản thử tiếp theo. Nội dung, footage, vị trí crop và mốc thoại là dữ liệu của từng tập.

1. Dùng danh mục tập để đối chiếu số tập, tên file và SHA-256 của recording. Đồng bộ recording với transcript theo lời thật. Giữ file nguồn và ghi mốc cắt.
2. Dựng intro bằng recording mới. Tên, thương hiệu, chức danh, chuyên môn và hai cue đi theo nhịp V11. Kiểm mắt, miệng và chỗ trống quanh mặt.
3. Giữ hook cố định. Dành khoảng một nửa số frame cho demo. Chọn biểu đồ khi lời có số liệu, hoặc diễn giải từng bước khi lời mô tả cách ra quyết định. Ghi mốc hiện, đơn vị, nguồn B-roll và từ khóa tương ứng. Trộn cue theo từng lần đồ họa xuất hiện.
4. Dùng hình và tiếng của tập ở CTA. Ghi mốc câu hỏi, bình luận và theo dõi. Nếu recording kết thúc mà không kêu gọi hành động, có thể đặt câu hỏi và lời mời bằng chữ. Ghi rõ lựa chọn này trong manifest. Viền bao ngoài avatar.
5. Dựng lại bằng `thc reference-edit render <final/episode.json>` trong revision mới. Có thể chạy lại cổng kiểm bằng `thc reference-edit recheck <final>`. Hai ví dụ đầy đủ nằm trong `output/vid4-v11-flow` và `output/vid5-v11-flow`. Quyết định của từng yêu cầu nằm ở `checkpoints` trong `reference-review.json`, gắn với SHA-256 của file xuất.
6. REWORK trả lại editor kèm yêu cầu và mốc lỗi. PASS kỹ thuật cho phép đưa bản vào Outputs để xem. Các checkpoint PENDING gồm kiểm nội dung, độ sát nghĩa của B-roll, khả năng đọc trên điện thoại và nghe trọn MP4 ở 1×. Phiếu phát hành cần gắn với chính bytes đã duyệt.

Ví dụ cho vid4: đối chiếu thanh kỳ vọng 30% với kết quả 10% khi người nói nêu tăng trưởng lợi nhuận. Ví dụ cho vid5: xem demo tiêu chí ra quyết định rồi kiểm CTA bằng chữ có tách bạch khỏi câu nói cuối hay không.
