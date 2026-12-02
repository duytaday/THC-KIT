# Template Lib cho video dọc

Trong **Library → Component Talking Head**, chọn bản quay. Chọn một thẻ để xem thử trên phần hình dọc. Sửa chữ, màu, vị trí và mốc frame, rồi bấm **Chèn vào overlay**. Một giây bằng 30 frame. Chọn một lớp trong timeline để sửa hoặc bỏ. **Lưu timeline** giữ các lớp theo ID bản quay. **Xuất MP4 dọc** dựng recording với các lớp đã lưu. Mở **Outputs → Bản bàn giao** để xem kết quả.

## Catalog

| Nhóm | Component và thuộc tính riêng |
| --- | --- |
| Hooks | Hook mở đầu, Tiêu đề nhấn từ |
| Captions | Highlight từng từ, Chữ bật theo lời, Karaoke tích lũy. Các lớp có thể mang mốc từng từ. |
| Badges | Thẻ diễn giả có chức danh, Thẻ chủ đề, Sóng âm mini lấy âm thanh recording |
| Layouts | Chia khung trên dưới và Khung người nói PiP hỗ trợ ảnh minh họa của project. Zoom nhấn ý có mức phóng 1–3. Cả ba layout có chuyển mềm theo số frame ở hai đầu. Đặt 0 để cắt thẳng. |
| Callouts | Danh sách ý chính nhận mỗi dòng một mục. Thẻ trích dẫn và Hộp nhấn từ khóa nhận chữ. Số liệu nổi bật nhận số và đơn vị. Biểu đồ so sánh nhận hai nhãn, hai giá trị không âm và đơn vị. |

Mọi lớp có chữ, màu nhấn, vị trí, frame bắt đầu và thời lượng. Zoom dùng vị trí làm tâm crop. Vùng dành cho chữ cách trái 80, phải 176, trên 188 và dưới 360 pixel trong khung 1080×1920. Đây là khoảng chừa cố định của pack. Hãy xem lại khi chữ dài hoặc che mặt.

## Transcript và batch

Nạp SRT hoặc JSON rồi chọn **Auto-Map theo transcript**. Mốc tính theo giây từ đầu recording. Câu đầu cho tiêu đề tối đa ba giây. Mỗi câu tạo một lớp phụ đề. Trong lúc có lời, cứ khoảng 4,5 giây hệ thống lấy số liệu, từ khóa hoặc cụm lời ngắn để nhấn. Quy tắc chạy local. Khoảng im lặng giữ nguyên. JSON có thể chứa danh sách câu hoặc object với mảng `segments`.

```json
[{"start":0,"end":1,"text":"Xin chào","words":[{"text":"Xin","start":0,"end":0.4},{"text":"chào","start":0.4,"end":1}]}]
```

Các cue cần tuần tự. SRT chỉ có mốc theo câu nên nhịp từ được ước tính. Khi sửa chữ phụ đề, kiểm lại timing.

Từ `src/templates`, chạy `npm ci` rồi `npm run build`. Cần Node, Chrome, FFmpeg và FFprobe. Có thể đặt `THC_CHROME` thành đường dẫn Chrome. Chạy batch bằng `node transcript-batch.mjs episodes.json output-folder`. Manifest là mảng các object có `id`, `recording`, `transcript`. Đường dẫn nguồn tính từ manifest. CLI ghi MP4 vào thư mục chỉ định. Khi xuất từ Library, THC ghi thêm vào Outputs.

## Thêm component

Mã React/TS nằm trong `src/templates/talking-head/{hooks,captions,badges,layouts,callouts}`. Đăng ký ID, nhóm, tiêu đề, thời lượng mặc định và các props trong `catalog.json`. Thêm cách vẽ theo frame ở component của nhóm. Cùng Scene cấp hình cho Player và render. Khai báo kiểu/nhãn và validation cho prop mới ở `model.ts`, `Library.tsx`, `app/portrait_tracks.py`. Chạy build để cập nhật bundle cùng origin trong `app/ui`. Commit nguồn, lockfile và bundle cùng nhau. `upstream/sources.json` ghim SHA của từng repo, `upstream/files.json` ánh xạ về file gốc. Tài liệu và thông báo upstream đi kèm. Khi đóng gói thương mại cần xem điều kiện của từng nguồn và Remotion.

## Kiểm tra

Chạy `node check-library.mjs http://127.0.0.1:PORT input-5s.mp4 result.json` trên workspace THC thử nghiệm. Ca này nhập clip, kiểm năm nhóm, auto-map, đổi chữ/màu/vị trí, lưu, tải lại, xuất và kiểm bản bàn giao.

- [ ] Người dùng phân biệt được chọn xem thử, chèn lớp và lưu timeline.
- [ ] Người dùng nhận biết khi nào nhịp phụ đề là mốc thật và khi nào là ước tính.
- [ ] Người dùng mở đúng bản bàn giao để đối chiếu hình và tiếng.
