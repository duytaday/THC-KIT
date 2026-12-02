# Dựng demo tài chính theo V11

THC dùng intro, CTA, người nói và tiếng thoại của bản V11 đã kiểm. Mỗi cảnh thay thế có mốc đầu và cuối theo frame ở 30 fps. Renderer đặt đồ họa vào cửa sổ phía trên người nói. Tên tập, số liệu và tài sản đến từ kế hoạch từng tập trong `app/automarketing/finance_motion.py`. Đồ thị định tính cần ghi rõ khi dữ liệu là minh họa.

## Chọn hình theo câu nói

| Lời thoại | Dạng hình | Điều cần kiểm trên MP4 |
|---|---|---|
| Mức kỳ vọng và tăng trưởng đạt được | Hai thanh chung một thang, ngoặc đo chênh lệch | 30% và 10% cách nhau 20 điểm phần trăm |
| Vẫn lỗ nhưng lỗ thu hẹp | Hai cột nằm dưới đường hòa vốn | Cả hai cột đều nằm dưới mốc hòa vốn |
| Giá mua và ước tính giá trị | Điểm giá mua trên cùng trục với dải định giá | Không gắn giá chứng khoán thực cho sơ đồ minh họa |
| Đầu cơ dựa vào biến động giá | Nến đã quan sát và nhánh kỳ vọng nét đứt | Nhãn phân biệt quan sát với dự đoán |
| Ngân hàng đổi ngoại tệ | Một shot liên tục và hai dòng tiền ngược chiều | Xác định được hai bên, hai đồng tiền, hai nhịp nhận/trao và nguồn sạch |

## AutoCheck trước khi bàn giao

1. Đối chiếu hash bản cha và bản xuất. Kiểm hình của intro, CTA, presenter, viền và caption trong các vùng giữ lại xuyên suốt video.
2. Đếm ít nhất 7 loại thành phần đồ họa dựng mới và ít nhất 3 cảnh đồ thị khác nhau trên từng tập 4–5. Đối chiếu khung hình của bản xuất với asset đã render và đo chuyển động trong vùng vẽ.
3. Kiểm demo chiếm một nửa thời lượng tập theo frame, sai số tối đa nửa frame. Đối chiếu hình B-roll với file nguồn và hash nội dung giữa các vị trí. Tính phù hợp ngữ nghĩa và độ dễ đọc cần xem trên điện thoại.
4. Với cảnh đổi ngoại tệ, đối chiếu toàn shot với clip thật, nghe lại hai cue và đo tương quan của cue trong âm thanh MP4. Nếu nguồn là bản xem thử, đánh dấu REWORK. Bản master cần file từ thư viện đã mua.
5. Chỉ đưa đúng SHA-256 qua `thc sync-outputs`. Bản qua kiểm kỹ thuật sẽ xuất hiện ở **Outputs → Bản bàn giao** để xem và nghe tại 1×.

## Chạy lại

Từ repo THC, đặt `PYTHONPATH` thành thư mục `app`. Bộ Remotion dùng runtime video-shotcraft, bộ HyperFrames dùng CLI 0.9.33 qua `app/hyperframes_bridge.py`. Các file HTML dùng GSAP cục bộ.

```powershell
node src/templates/qtc-finance-motion/render.cjs output/finance-motion-11/boards Outlook Growth Valuation Horizon Price
python -m automarketing.finance_motion vid4
python -m automarketing.finance_motion vid5 --valuation
python -m automarketing.forex_handoff "duong-dan-ban-goc-PIXTA-42855815.mov"
python -m unittest test_finance_motion_delivery -v
```

Các file HTML bổ sung là `valuation.html` cho dải định giá và `forex-cash.html` cho USD/EUR. Khi cập nhật HTML, tạo thư mục project mới gồm `index.html` và `gsap.min.js`, render bằng bridge, lưu receipt và chạy lại AutoCheck trên MP4. Phiếu duyệt gắn với đúng bytes của bản xuất.

## SFX cho những lần dựng tiếp theo

Áp dụng [chính sách SFX](sfx-policy.json) khi lập timeline từng tập. Đánh dấu frame của biến cố hình rồi đặt đỉnh cue tại frame đó. Căn intro và CTA theo lời của tập. Ghi cue và gain vào kế hoạch, xuất MP4 rồi nghe lại ở 1× để kiểm độ rõ giọng. Hai master vid4 và vid5 đã chốt giữ nguyên bản phối.
