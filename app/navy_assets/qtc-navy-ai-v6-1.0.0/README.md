# QTC Navy · AI Reference V6 1.0.0

Gói này dành cho THC có renderer Finance V6. Giải nén vào gốc checkout THC với cấu trúc app/navy_assets đi kèm. Gói lưu component, font, SFX, màu và chuyển động của template nền, hai thẻ đồ họa bổ sung, bản vẽ tiền minh họa và quy tắc dựng trong style.json. SHA256SUMS.json liệt kê từng file được lưu.

## Dựng một tập

Tạo thư mục tập mới, sao chép episode.example.json vào đó thành episode.json. Điền recording, transcript SRT, tài sản B-roll và SHA-256 của từng file. Đổi headline, câu hỏi CTA, con số và các khoảng frame theo đúng lời thoại. Đường dẫn trong dấu < > là các trường cần điền. Kiểm tra scene đầu bắt đầu ở frame 0, các scene nối tiếp nhau và kết thúc đúng thời lượng bản quay ở 30 fps.

Từ gốc THC, dùng Python của THC chạy `python app/navy_assets/qtc-navy-ai-v6-1.0.0/render.py DUONG_DAN_TAP/episode.json`. Node cùng native Canvas của Finance V6 và FFmpeg cần chạy được trên máy. Chạy trong thư mục tập mới cho mỗi phiên bản. File edit.mp4 và qc.json xuất hiện cạnh episode.json. Dùng lệnh THC sync-outputs để đưa đúng hash MP4 vào Outputs. Người duyệt xem và nghe đúng bản xuất ở 1×.

## Quy ước theo cảnh

Giữ một hook hai dòng ở đầu khung. Mở với người nói, thẻ số vốn và đồng hồ. Khi lời nói nhắc một món hàng, chèn cảnh hàng hóa đúng ngữ cảnh. Với tiền tệ, ghi rõ số dư danh nghĩa và giá trị quy về hiện tại. Thẻ số dư tự chọn đơn vị tỷ khi số vốn từ 1.000 triệu trở lên. Số liệu, thời điểm, footage và CTA thuộc từng tập. Khung tròn lấy video người nói đang chuyển động. Cho lời mời bình luận và theo dõi xuất hiện ở mốc nói tương ứng. Các cue dùng chung timeline với hình.
