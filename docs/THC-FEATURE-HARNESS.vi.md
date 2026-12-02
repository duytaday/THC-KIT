
# Kiểm thử tính năng THC

## Chạy từ checkout

Mở terminal đã có Python 3.12, FFmpeg và FFprobe trên PATH. Dùng một thư mục kết quả chưa tồn tại.

```powershell
python -B -X utf8 app/cli.py harness --out output/harness-dev-01
python -B -X utf8 app/cli.py harness --codex --out output/harness-codex-01
python -B -X utf8 -m unittest discover -s app -p 'test_*.py'
```

Lệnh harness tạo hai clip tín hiệu kỹ thuật trong một workspace mới. Máy chủ chỉ mở loopback trên cổng tạm thời. Chế độ mặc định gửi quyết định mẫu để kiểm bộ xác thực và renderer. `--codex` lập đúng một đề xuất phụ đề qua Codex CLI đang cài. Cả hai chế độ lưu `report.json`, media thử và biên nhận trong thư mục đã chỉ định. Mã thoát khác 0 báo kiểm thử không đạt. Mỗi bước ghi `PASS`, `FAIL` hoặc `NOT_RUN` nếu bước phụ thuộc không chạy được.

| Ca | Điều kiện đạt |
| --- | --- |
| Dự án và nhập video | Xác thực API, phát hiện trùng nội dung, đánh số khi chỉ trùng tên và đưa đúng vào dự án |
| Kịch bản và hàng đợi | Tên mơ hồ cần gán rõ ràng, gọi lại cùng ID không render thêm, đổi payload bị từ chối |
| Outputs và QC | MP4 dọc 1080×1920 và ngang 1920×1080, mỗi bản có SHA đúng và NEEDS_REVIEW |
| Chú thích và phiên bản | Khoanh đúng cue, từ chối vùng ngoài hình và cue hàng xóm, bản cũ giữ checksum |
| Quyền style và holdout | Đúng hash bản render, xác nhận và quyền học, loại họ hoặc nội dung nguồn thuộc holdout |
| Nhấn đồ họa | Phải có vùng đã chọn, dựng viền đúng loại, giữ nguyên phụ đề và các track âm thanh |
| Nghe thử | Ba nguồn phát chỉ âm thanh, SHA của MP4 giữ nguyên |
| Bộ đăng bài | ZIP có MP4 đúng hash, thumbnail, caption và manifest |
| Chọn mẫu style | Các phép kiểm hợp đồng style trên năm lĩnh vực trong harness hiện có |

Báo cáo dùng dữ liệu development tổng hợp. Quyền style trong ca thử chỉ thuộc workspace giả lập. Chất lượng dựng, lip-sync theo lời thực và quyết định phát hành cần ca đánh giá độc lập có người xem và nghe. Quy trình chỉnh toàn bộ batch theo yêu cầu nằm trong bộ hồi quy và tài liệu sprint hiện có.

## Kiểm nhanh giao diện

- Mở **Dự án**, chọn một dự án. **Thêm video** và **Bản xuất** nằm cạnh tên. **Tùy chọn** mở tư liệu, chuyển video, đổi tên và lưu trữ theo trạng thái dự án.
- Mở bản xuất. Ba nút nghe thử nằm ngay dưới video. Rê chuột vào mỗi nút để xem mô tả. Bấm nghe, chuyển nguồn ở cùng vị trí và đóng cửa sổ để dừng.

