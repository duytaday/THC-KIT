# QTC Navy 1.6 · Diễn giải tài chính

Tham chiếu hình ảnh là QuanTechCap_Vid3_Demo_Redesign_v6.mp4, SHA-256 nằm trong style.json. Phần mô phỏng của mẫu giữ cùng đối tượng qua các bước và để người xem đọc kết quả cuối. Với tập ngân hàng, dữ liệu và tên hai bên giao dịch lấy theo nội dung của tập.

- **Chênh lệch lãi suất** nhận hai mức huy động, cho vay và ba mốc reveal theo local frame. Vẽ cả hai trên một thang đo bằng d3fc shapeBar. Mốc thứ ba nối hai đầu thanh và hiện hiệu số theo điểm phần trăm. Giữ kết quả đến cuối cảnh. Mức chênh trước chi phí có thể khác lợi nhuận thực nhận.
- **Giao dịch ngoại hối** dùng d3-shape linkHorizontal. Bên trái là khách hàng, bên phải là ngân hàng. Minh họa cùng một đối tượng là ngoại tệ, đổi hướng khi chuyển từ ngân hàng mua sang ngân hàng bán. Hai chuyển động diễn giải cụm “ngoại hối”; thời điểm chuyển chiều là nhịp dựng trong cụm lời. Chỉ dùng nến khi có nguồn OHLC.
- **Chi phí** giữ sổ trừ chi phí trên màn hình. Mỗi cụm “nhân sự”, “vận hành”, “dự phòng” thêm một dòng, giữ các dòng trước để người xem thấy quan hệ.
- Hai component chính nằm trong src/templates/talking-head/finance/mechanics-v1.cjs. Cả hai có bản xem trong nhóm Callouts của Library. Khóa thư viện và mã component cùng renderer khi dựng.

Lệnh dựng: `python app/navy_assets/qtc-navy-ai-v6-1.6.0/render.py <episode.json>`. Kiểm từ đầu tập đến CTA, nhất là mốc ngay trước và sau mỗi thay đổi. Đối chiếu hash MP4 với bản xuất hiện trong Outputs.
