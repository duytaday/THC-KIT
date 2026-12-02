# Chart trading trong QTC V11

Đây là bộ cảnh thử cho vid7–vid11. V11 tiếp tục định hình intro, CTA, presenter, phụ đề và bản phối. Quyết định duyệt một bản xuất gắn với SHA-256 của chính MP4 đó.

| Cụm lời thoại | Hình cần dựng | B-roll phù hợp |
|---|---|---|
| “7 lệnh thắng”, “3 lệnh thua” | Nhật ký mười lệnh, rồi đường lãi/lỗ tích lũy theo lần đóng lệnh. Ghi rõ thứ tự minh họa khi recording chỉ cho số tổng. | Cận sổ lệnh có hai cột tiền thắng và tiền thua. Cả hai số phải đọc được ngay khi cắt vào cảnh. |
| “Lãi nhập vốn”, “sau mười năm” | Hai đường lãi đơn và lãi kép trên cùng thang vốn và thời gian. | Thao tác tính lãi, rồi kiểm kết quả. |
| “Cần rút tiền”, “tài khoản còn 50 triệu” | Vốn ban đầu, mức giảm và điểm rút trên đường vốn. | Đối chiếu thị trường ở câu về tài sản, cân ngân sách ở câu về thu nhập. |
| “Nhiều cổ phiếu cùng ngành” | Các mã cùng chịu một cú sốc. Với kịch bản tương quan, gắn nhãn minh họa. | Rà danh mục theo mã và ngành. |
| “9,5% một năm” | Đặt giả định, kỳ hạn và số vốn trên chart tiền lãi. | So lãi suất và kỳ hạn trong bảng phân tích. |

Chỉ dùng nến giá khi có chuỗi OHLC, kỳ quan sát và nguồn đối chiếu được. Với ví dụ đếm lệnh, ưu tiên đường vốn hoặc đường lãi/lỗ; trục dọc cần ghi rõ đơn vị. Các cảnh trong `episodes.json` và số liệu của ví dụ trong `boards.js` thuộc từng tập. Kiểm lại khi dùng cho lời thoại mới.

B-roll gồm footage thực và bảng minh họa do THC dựng cho câu đang nói. Hồ sơ từng shot lưu nguồn, giấy phép, tác giả, hash, điểm vào và keyword. Kiểm khung hình ở đầu, giữa và cuối, đối chiếu chuyển động với recording. File `episode.json` của bản xuất ghi các cửa sổ frame và dữ liệu nguồn của từng cảnh.

### Checklist duyệt cảnh sổ lệnh

- [ ] Khi nghe “tổng thắng trừ tổng thua”, người xem đọc được hai cột và đơn vị trên điện thoại ở tốc độ 1×. Nhật ký dựng từ số liệu minh họa của tập.
- [ ] So phép tính của sổ với diễn biến chart. Ở vid8, bảy lệnh thắng 1 triệu và ba lệnh thua 3 triệu đưa kết quả từ +7 xuống +4, +1 rồi −2 triệu.
- [ ] AutoCheck đối chiếu từng khung hình của hai cột và kết quả, cửa sổ theo phụ đề, vị trí các điểm trên chart và tài sản bị dùng lặp. Phiếu kiểm gắn với SHA-256 của MP4. Người duyệt nghe lại câu và kiểm độ dễ đọc trước khi duyệt bản xuất.

