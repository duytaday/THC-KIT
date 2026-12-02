# THC · Chú thích trên video, bộ nhớ style và harness

## Prompt triển khai

> Mở rộng trình xem Outputs thành nơi sửa theo chi tiết trên khung hình. Giữ bản xuất, hash, revision, tỷ lệ, mốc phát, frame, tọa độ theo phần hình thực và loại lớp do creator xác nhận. Khôi phục ghi chú với đúng phiên bản. Đối với phụ đề, ràng buộc cue đang hiện. Đối với B-roll, ràng buộc cảnh và asset đã gán. Chỉ thực thi lệnh đã qua bộ kiểm tra của THC. Nếu lớp cần công cụ chuyên dụng, lưu ghi chú để xử lý tiếp. Tạo phiên bản MP4 mới với NEEDS_REVIEW. Đưa ghi chú có lĩnh vực và đủ điều kiện vào hàng chờ học ngay. Chỉ đưa quy tắc dựng vào RAG sau khi có bằng chứng bản dựng và người dùng đồng ý. Tách quyền xuất bộ dữ liệu fine-tune. Chạy bộ đánh giá có đối chứng theo lĩnh vực và giữ nguyên tập đánh giá độc lập.

## Luồng sản phẩm

1. Trong **Outputs**, dừng video. Chọn **Ghim chú thích**, bấm vào chi tiết và xác nhận lớp. Vị trí ghim được tính theo phần hình thực, kể cả khi trình phát có viền đen.
2. Chọn lĩnh vực, chủ đề nếu có, mục tiêu rồi nhập yêu cầu. **Lưu chú thích** lưu ngay vào bản xuất đang mở. Ghim có lĩnh vực và đủ điều kiện vào hàng chờ. **Xem đề xuất** dùng chung Codex CLI và bộ kiểm tra playhead hiện tại. Bấm **Áp dụng và dựng lại** để tạo bản kết quả.
3. Mở bản dựng kết quả. **Lưu làm mẫu style** ràng buộc với cùng bản quay, revision mới và tỷ lệ đã dựng. Xác nhận xem lại, quyền RAG và quyền tùy chọn xuất dữ liệu fine-tune. Trạng thái duyệt phát hành của MP4 vẫn độc lập.

## Kiến trúc dữ liệu

| Lớp | Mục đích | Trường chính |
|---|---|---|
| Ghi chú theo phiên bản | Khôi phục điểm ghim và yêu cầu gốc trong dự án | Export ID, SHA-256, revision, tỷ lệ, mốc MP4, frame, tọa độ x/y từ 0 đến 1, loại lớp, cue hoặc passage, prompt riêng |
| Hàng chờ | Tạo ngay lúc lưu ghim có lĩnh vực và có thao tác hỗ trợ | domain, topic, goal, element, profile, style_candidate, revision kết quả nếu đã dựng |
| Ví dụ style | Bằng chứng và quyết định dùng lại | Schema version, loại thao tác, quy tắc dựng chuẩn hóa, nhóm bản quay, SHA nguồn, SHA trước/sau, đồng ý RAG và fine-tune |
| Ngữ cảnh gửi cho Codex | Lập đề xuất trên video đang mở | Lớp đã chọn, cue đang hoạt động, cảnh hợp lệ, hướng dẫn domain, tối đa 3 quy tắc phù hợp |
| Bộ dữ liệu xuất | Đầu vào cho đánh giá hoặc nghiên cứu huấn luyện chính sách style | input {domain, topic, goal, element, profile}, target {action, treatment}, lineage cục bộ đi kèm, checksum tập và holdout manifest |

Mẫu hậu kỳ tách phần dữ liệu dùng lúc suy luận khỏi lựa chọn được gắn nhãn. Ví dụ không có lời thoại hay tên asset của tập cũ. Nhãn chủ đề nên là taxonomy ngắn có thể dùng lại, ví dụ “lạm phát”. Chọn chủ đề thay vì điền tên người hoặc thông tin riêng vào trường dùng lại.

Truy xuất hiện dùng khóa có cấu trúc. Lọc domain, loại lớp, mục tiêu, tỷ lệ và quyền, rồi ưu tiên đúng topic trước quy tắc chung của domain. Loại cùng họ bản quay và checksum nguồn khi truy xuất. Mỗi domain có hướng dẫn nền, dùng khi chưa có mẫu. Nội dung lời yêu cầu và ngữ cảnh của cảnh đang sửa đi vào lần gọi Codex hiện tại. Ghi chú của tập cũ, hình, âm thanh và file video ở trong workspace.

Năm domain có chính sách khởi đầu riêng. Tài chính giữ đúng đơn vị và phân biệt hình minh họa với chứng cứ. Bất động sản giữ địa điểm và số đo. Khóa học AI giữ đủ nút, thao tác và kết quả thật. Chia sẻ kiến thức ưu tiên hình giải thích đọc được. Phát triển bản thân ưu tiên người nói khi hình chèn ít giá trị.

## Eval và harness

```powershell
python -X utf8 app/cli.py style status --workspace "<workspace>"
python -X utf8 app/cli.py style eval --out "<new-file.json>"
python -X utf8 app/cli.py style eval --codex --domain finance --out "<new-file.json>"
python -X utf8 app/cli.py style export --use training --workspace "<workspace>" --holdout "<holdout.json>" --out "<new-file.json>"
```

`--use rag` xuất tập quy tắc RAG. Manifest holdout có hai mảng `families` và `source_sha256` chứa khóa nhóm và checksum của tập giữ lại. Giữ toàn bộ retake, resize, bản cắt và bản gốc liên quan trong cùng split. Khi có nguồn cắt lại hoặc re-encode được nhập riêng, người quản lý dữ liệu cần khai báo nhóm và hash của các bản liên quan. Tập giữ lại chỉ được dùng để chấm bởi người phụ trách đánh giá. Chưa có dữ liệu đánh giá niêm phong hoặc bộ dữ liệu độc lập theo domain trong lần này.

Harness mặc định chạy contract bằng fixture công khai theo năm domain. Các kiểm tra gồm đúng cue dù lời lặp, đúng mốc, loại tài nguyên sai mục tiêu, chỉ lấy hàng approved, quyền huấn luyện độc lập với quyền RAG và tách họ/hash/partition. Chế độ `--codex` giữ nguyên prompt, context và bộ chấm cho mỗi cặp, rồi đối chiếu hướng dẫn domain với hướng dẫn domain có ví dụ đã duyệt. Một cặp lặp chỉ là kiểm tra tích hợp. Để chọn challenger, dùng các điều kiện đã có của `editing_evals.py`, tách dev/validation/sealed, kiểm thay đổi từng biến, xem render và ghi thời gian sửa cũng như kết quả duyệt ở 1×. Báo cáo lưu fingerprint fixture, planner, grader và từng prompt gửi đi. Chưa có bằng chứng cache hit hoặc tăng chất lượng biên tập từ điểm contract.

## Prompt audit và đối chứng

| Phát hiện từ mã đang chạy | Thay đổi | Phép kiểm |
|---|---|---|
| Chỉ gửi timestamp có thể chọn nhầm chi tiết. Một frame có thể chứa nhiều lớp và nhiều cue. | UI thêm ghim và loại lớp. Máy chủ gắn cue/mốc với đúng bản xuất. Prompt nêu rõ tọa độ chỉ là vị trí do người dùng chọn. | Ý định sửa cue thứ nhất và một cue thứ hai trùng text. Gửi cue thứ hai hoặc đổi mốc khi áp dụng phải bị từ chối. |
| Một yêu cầu mới là ví dụ khó, chưa khẳng định cách sửa nào thành công. | Lưu hàng chờ khi nhận chú thích. Curation dùng đúng render đã thực thi và quyền dùng lại. | Chưa render hoặc hash render sai thì không có hàng được xuất. Cho phép RAG và tắt fine-tune thì chỉ có hàng RAG. |
| Chọn ví dụ đúng chủ đề nhưng sai domain, tỷ lệ, họ nguồn hoặc partition có thể làm lẫn ngữ cảnh. | Bộ truy xuất giữ phạm vi và loại các hàng sai. | Harness chèn hàng cùng action từ domain khác, từ hash hiện tại hoặc từ sealed. Các hàng đó không xuất hiện trong ngữ cảnh. |

Phạm vi trực tiếp của ghim hiện gồm phụ đề có mốc, cảnh chèn hợp lệ và quay lại người nói. Ghim motion, logo/bìa, demo và chi tiết khác lưu thành chú thích. Xử lý các lớp này qua công cụ chuyên dụng vẫn là bước tiếp theo. Model planner nhận dữ liệu văn bản và metadata. Không có nhận dạng tự động đối tượng theo pixel trong sprint này. Bộ export chuẩn bị dữ liệu có phép. Lần triển khai chưa chạy cập nhật trọng số hoặc dùng model adapter mới.


## Chọn vùng và chat trên khung hình

### Prompt triển khai

> Thay thao tác ghim điểm bằng vùng chọn theo khung hình đã dừng. Dùng vị trí chữ trong bản render để gợi ý vùng khi người dùng rê hoặc bấm. Cho phép kéo hình chữ nhật tự do, ghi tọa độ tương đối theo phần hình thật, bỏ phần viền đen. Mở và đặt focus cho ô chat ngay sau khi chọn vùng. Tự lấy lĩnh vực khi dự án có đúng một tag tương ứng. Giữ loại lớp, chủ đề và mục tiêu trong chi tiết tùy chọn. Gắn mọi yêu cầu với export, hash, frame và vùng đã chọn. Lưu vùng và yêu cầu khi gửi. Sau render, ghi hiệu ứng đủ điều kiện vào hàng chờ style. Cần xem lại đúng kết quả và quyền trước khi xuất mẫu cho fine-tune.

### Luồng

1. Trong **Outputs**, mở bản dựng, dừng hình, bấm **Chọn vùng**. Rê chuột hoặc bấm lên caption/title có bố cục do bộ dựng lưu để xem khung gợi ý. Kéo để chọn vùng bất kỳ. Nếu bấm vào nơi chưa có lớp nhận diện, THC tạo một vùng nhỏ quanh điểm bấm.
2. Nhập yêu cầu ngay khi chat mở. **Chi tiết vùng và style** cho phép thay loại lớp hoặc bổ sung topic. Chat giữ nguyên vùng đã chọn khi bạn tua tiếp. Mở ghi chú cũ sẽ quay lại khung hình của ghi chú.
3. Gửi yêu cầu và xem đề xuất. Với phụ đề, THC ràng buộc một cue có mốc. B-roll và khung người nói dùng bộ kiểm tra đang có khi xác định được lớp. Vùng logo, motion, demo hoặc chưa xác định có thể lưu dưới dạng ghi chú gắn với bản xuất để mở công cụ phù hợp.
4. Sau khi render đúng, **Lưu làm mẫu style**. Nếu dự án chưa có một lĩnh vực rõ ràng, chọn lĩnh vực tại bước duyệt thay vì chặn chat. Việc xuất bộ dữ liệu fine-tune vẫn cần quyền riêng và lọc holdout.

### Hợp đồng và phép kiểm

- Bản ghi mới thêm `region {x,y,w,h}` và `region_origin`. Khung tự động có nguồn `layout`. Khung do người dùng kéo có nguồn `drag`. Bấm tự do có nguồn `point`. Ghi chú chỉ có pin cũ vẫn mở lại được.
- Vùng gợi ý đến từ metadata chữ đã render trong `captions.ass`. Khung có đệm quanh vị trí và dòng chữ. Vùng kéo tự do định vị do người dùng chọn. Tác vụ này dùng bố cục cục bộ và không gửi ảnh cắt ra cho model. Không suy ra đối tượng bất kỳ từ các pixel đã ghi sẵn.
- Dùng cùng clip thử có hai câu phụ đề giống nhau. Đề xuất theo vùng tự động phải sửa câu đang hiển thị. Vùng vượt khung hoặc vùng giả nhận là `layout` bị từ chối.
- Ghim có vùng và thao tác hỗ trợ vẫn có thể vào hàng chờ khi chưa có lĩnh vực. Trước khi xuất dữ liệu, kiểm tra lĩnh vực, bản render đúng và quyền huấn luyện. Dữ liệu train/RAG vẫn giữ cấu trúc của quy tắc style.


## Hiệu ứng theo vùng và nhận diện video trùng

**Luồng.** Chọn vùng trong Outputs tự đợi video tải xong hoặc tua đến mốc. Sau khi khoanh logo hoặc motion, nhập yêu cầu nhấn sáng vùng bằng viền vàng nhạt, xanh cyan hoặc trắng. THC lập đề xuất trên vùng đã lưu, dựng hiệu ứng tối đa 0,8 giây trong đúng shot, rồi mở bản mới. Với hình đã gộp vào MP4, di chuyển hoặc sửa chữ gốc cần asset có lớp riêng.

**Kiểm thử trên bản dựng thật.** Dùng chính UI để khoanh hàng “SAU 10 NĂM” tại 00:12 trên vid1.mp4 v007. Codex đề xuất `region_emphasis` màu `amber`. Áp dụng tạo v008, 9:16, revision 9, với `NEEDS_REVIEW`. So khung ở 00:12.200 thấy viền quanh đúng vùng. SHA của v007, phụ đề SRT và ba stem giọng/SFX/nhạc được đối chiếu. Chú thích có mẫu Tài chính chờ duyệt để xuất cho fine-tune. Mẫu có thông số palette và quan hệ với bản render.

**Video trùng.** Trong cùng dự án và vai trò, hash nguồn trùng đưa ra tên bản có sẵn và không nhập thêm bản sao. Cùng tên khác nội dung nhận hậu tố (2), (3) theo thứ tự, so tên không phân biệt chữ hoa/thường. Tên nguồn được giữ để nhận diện ghép script mơ hồ. Tên script có hậu tố chọn đúng bản được đánh số.

