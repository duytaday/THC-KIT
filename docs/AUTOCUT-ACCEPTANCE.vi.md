# Nghiệm thu THC AutoCut trên ổ D

CLI nhận `--profile 9:16`, `--profile 16:9` hoặc `--profile both`. Trong Files,
chọn tỷ lệ cạnh nút dựng. Trong Outputs, lọc theo tỷ lệ rồi chọn **Bộ đăng bài**
trên dòng của đúng revision. Mỗi ZIP có MP4, caption đăng bài, thumbnail và
manifest ghi tỷ lệ, revision, export ID, kích thước và hash của ba file. SRT
riêng nằm bên cạnh MP4. Hướng dẫn cấu hình ở [Headless Auto Edit](HEADLESS-AUTO-EDIT.vi.md).

## Bằng chứng cơ học

| Yêu cầu | Kiểm tra thực chạy |
|---|---|
| Batch từ recording và script | Ba tập fixture, sáu MP4 12 giây, mỗi bản 360 frame. Mỗi cặp có hai hash video, cùng PCM giải mã và cùng SRT. |
| Hai demo có nguồn, một demo thiếu | Khung hình kết quả Export lúc 00:06 đọc được ở cả hai tỷ lệ. Tập Add subtitles dùng một ảnh minh họa riêng và logo. Tập thiếu Save giữ draft, yêu cầu quay thêm và vẫn dùng được clip branding ở khoảng người dẫn. |
| Giữ đúng audio khi chèn branding | Clip fixture có track âm thanh riêng. Bản xuất chỉ dùng hình của clip. Timeline ghi khoảng nguồn, khoảng master và trạng thái loại audio. |
| Resume batch | Dừng sau tập đầu, tiếp tục bằng tiến trình mới. Hai output của tập đầu giữ export ID và SHA-256. |
| Resume giữa hai tỷ lệ | Ngắt sau khi bản dọc được lưu nhưng trước bản ngang. Lượt tiếp theo giữ ID `f2b5daca079943ad9741f2447cea7c59`, SHA-256 `21b29e89d77addc13e48fec99feb162823ba50fd21598aa2518cb25e04196638`, rồi xuất bản ngang còn thiếu. |
| CLI và UI cùng workspace | Chromium mở workspace CLI, lọc và tải ZIP của cả hai tỷ lệ. Kiểm đủ hash của từng member. Lượt xuất mới từ UI tạo hai bản cùng revision. Files cũng đã thử first cut chỉ 16:9. |
| Sửa gói đăng bài | Lưu hai thumbnail giữ revision và hash MP4. Thêm bìa trong bản ngang tạo revision 1 → 2, giữ voice stem, SRT, bản ngang cũ và bản dọc. |
| Tương thích project cũ | Render lại recipe dọc cũ bằng cùng NVENC, SHA-256 trùng `6489b09aa579c40e8fd38f4ddfe3c938a6a5abc7de39ee6c357cb852c143b559`. |

Biên bản cục bộ `output/a2/acceptance.json`, `output/a3/resumed.json`,
`output/agu/result.json` và `output/a4/legacy.json` giữ chi tiết nguồn, profile,
export IDs và QC. Fixture có chữ **SIMULATED TEST UI** và chỉ phục vụ nghiệm thu
cơ học. Cảnh dọc có motion tự động có thể dùng bố cục khác ở bản ngang.
Motion dọc đã khóa cần được gắn treatment ngang phù hợp.


## Vlog thật · 5 repo GitHub

Dùng bản ghi giọng đã lắp ghép với SRT có sẵn và các cảnh màn hình đã gắn.
Bản thử revision 2 cho thấy bản ngang thu nhỏ cả khoảng đệm đã có trong
nguồn dọc. Ở lần crop đầu, frame 01:30 còn bị caption che bảng giá fal.
Revision 4 lấy cửa sổ nguồn riêng cho từng cảnh, tách phần tên model
và phần giá tại 01:28,40, giữ nhạc và SFX như bản đối chứng. Giữ lại
các master trước trong workspace.

| File cuối | Codec | Kích thước | Khung | SHA-256 |
|---|---|---|---|---|
| 9:16 | h264_nvenc | 1080×1920 | 3.543 | `7409df62a20bd0a8087865895e3fc6d5c10fc9e60dfe4ca163dc791d33d8e97f` |
| 16:9 | h264_nvenc | 1920×1080 | 3.543 | `623ac4861517ab2b5471c5f2b3b677ed6f8ed9da0d680a65e16e97ec1cdf7e52` |

Cả hai 118,10 giây, 30 fps, SAR 1:1, decode hoàn tất. PCM giải mã và SRT
trùng giữa hai tỷ lệ và trùng bản đối chứng. Mức nghe −16,07 LUFS-I,
true peak −1,60 dBTP. Faster-whisper large-v3-turbo chạy CUDA float16
trên đúng hash bản dọc. Mức khớp chuỗi token chuẩn hóa với SRT là 94,03%.
Tên kỹ thuật và CTA vẫn cần người nghe đối chiếu.

Các frame 360 px đã quan sát gồm mốc giới thiệu 00:00,50, Releases
00:47 và 00:54, tên hiển thị Remotion 01:03,30 và 01:06, giá fal
01:28,50–01:32,20, input Runway 01:39 và CTA 01:46,50. Bảng giá ghi
đơn vị mỗi giây trong footage, khoảng đó caption nằm ngoài bảng.
Chưa có lượt xem nghe toàn bộ master ở 1×.

- **00:34,73–00:37,33.** Hình hiện có là trang repo FFmpeg. Cần quay preview
  thực sự đổi từ người nói sang màn hình trong khi cùng câu vẫn chạy.
- **01:35,03–01:42,23.** Hình Runway chỉ chứng minh vị trí `promptImage`.
  Nếu cần claim về video trả về, bổ sung output từ chính lượt chạy.
- **01:44,84–01:49,88.** Nghe lại đúng từ khóa CTA và sự khớp với chữ trên màn hình.

Hai master giữ `NEEDS_REVIEW`. Biên bản `output/ar/v4-verified.json` lưu kiểm
MP4, `output/ar/v4-posting.json` lưu hai ZIP đã chọn và `output/ar/caption-check.json`
lưu so sánh ASR. Hai ảnh thumbnail dùng frame gốc 00:00,70. Lưu gói đăng bài
riêng giữ nguyên hash MP4. Bộ unit regression cuối cùng 448 ca, 435 đạt,
13 skip.


## Bổ sung proof FFmpeg · revision 7

Đã tìm lại bản xuất Recordly từ lượt quay preview thật, capture
`74436032-9848-458b-b4ea-5bd4eeeaf782`. Nguồn 1920×1080, 30 fps, chỉ có video.
Giữ project Recordly gốc. Dùng source 00:08,00–00:13,20 cho master
00:32,13–00:37,33. Chỗ cũ 00:34,73–00:37,33 chỉ hiển thị trang repo.

Ở khung mẫu 00:32,60 thấy presenter và nút Phát đoạn chuyển cảnh. 00:33,40 thấy
con trỏ ở nút. Ở 00:34,55 bản ngang đã thấy trang FFmpeg Skill. Các frame
chụp ở độ rộng 360 px xác nhận phụ đề không che nút và tên repo. Bản ngang
revision 5 và 6 bị guard từ chối vì một cue phụ đề chạm hai vùng bảo vệ liên
tiếp. Revision 7 đổi crop phần kết quả để chừa khoảng cho cue đó.

Hai master revision 7 decode đủ 3.543 frame, lời giải mã PCM và SRT bằng
revision 4 theo SHA-256. Các phần proof ngoài đoạn vừa sửa và các cue hiệu
ứng giữ đúng plan. Mỗi ZIP chứa caption và thumbnail đúng kích thước, đúng
revision, đúng profile và đúng MP4. Xem `output/ar/v7-verified.json` cho ID,
hash, đường dẫn và khoảng nguồn. Vẫn còn lượt xem/nghe toàn bộ 1×, đối chiếu
CTA, và bổ sung cảnh Runway chạy lại nếu cần minh họa kết quả của lượt chạy.
Giữ `NEEDS_REVIEW` cho hai master.

## Trạng thái duyệt theo tỷ lệ

Dùng verdict của đúng export ID, revision, tỷ lệ và hash. Sau khi duyệt một bản
trong job yêu cầu cả hai tỷ lệ, job vẫn chờ bản còn lại. Nếu dựng lại riêng một
tỷ lệ, lần duyệt của bản cũ vẫn đọc được trong lịch sử. Trạng thái tổng của job
chờ bản mới. CLI `status` đọc cùng verdict với Outputs. `COMPLETED` mô tả lượt
dựng. `READY` mô tả các master đầu ra đã hoàn tất duyệt.

Hồi quy dùng dữ liệu giả lập để thử duyệt ngang trước, dọc sau, rồi thay bản
ngang bằng export mới cùng revision. Không ghi approval vào workspace vlog thật.
Kiểm tra lại đúng hai export v007 của vlog thấy cả hai vẫn `NEEDS_REVIEW`.
Ở 01:35,03–01:42,23, nguồn Runway trên D ghi trường `promptImage`; manifest lưu
cảnh mã image-to-video và tiêu đề “Thay ảnh ở promptImage”. Chưa tìm thấy output
có thể đối chiếu với chính lượt chạy. Lượt nghe/xem 1× vẫn cần người duyệt.

## Đối chiếu master v007 và API tải gói

Kiểm lại SHA-256 của MP4, ZIP và các dependency ghi trong render project ngay
trên workspace thật. Cả hai hồ sơ QC vẫn có sáu gate A–F chờ người duyệt.
Hai master chưa có review.json gắn với file thực.

Dùng API Cutroom localhost trên bản sao cô lập của revision 7. Mỗi ZIP đúng
trả HTTP 200 và trùng hash đã ghi. Dùng ID gói của tỷ lệ còn lại trả 404.
Khi chỉ thay tỷ lệ khai trong manifest của bản sao, API thông tin trả 409 và
link tải trả 404. Dùng SHA-256 của bản kia để đề nghị READY trả 400. Gửi đúng
hash mà thiếu kiểm xem/nghe cũng trả 400. Sau khi khôi phục manifest, cả hai
ZIP lại tải được và hash MP4 vẫn đúng. Hồ sơ `output/cq7/results.json` ghi
kết quả theo từng tỷ lệ. Workspace gốc giữ trạng thái chờ duyệt.

Các phép thử hai tỷ lệ của harness xác nhận khả năng ingest recording/script,
dùng B-roll, ảnh, logo và clip thương hiệu, giữ PCM và phụ đề, resume và đóng
gói. Lượt thực tế v007 xác nhận hai master và proof FFmpeg, Recordly, Remotion,
fal từ nguồn gắn trong timeline. Đoạn Runway minh hoạ trường đầu vào; nguồn cho
clip trả về chưa được xác nhận. Việc xem/nghe toàn bộ ở 1× vẫn chờ người duyệt
và phải ghi riêng đúng hai export ID.

## Mở đúng hai master để duyệt

Cutroom nhận `/?review=<export_id>&sha256=<hash>`. Link chỉ mở khi ID và hash
trùng trong workspace hiện tại. Ở khung xem ngang, player giữ 16:9; bản dọc
giữ 9:16. Form gửi chiều rộng và tốc độ đang dùng của player. Việc xem và
nghe toàn bộ vẫn do người duyệt tự xác nhận.

Tệp cục bộ `output/ar/v7-review-links.json` ghi link cho cả hai master.
Chromium đã tải đúng kích thước nguồn và bắt đầu phát cả hai ở 1×, từng
khung rộng 360 px. Khi trộn ID và hash giữa hai tỷ lệ, dialog không mở
player. Trên viewport 390 px, thử form ghi đúng độ rộng 288 px và tốc độ
đã đổi 1,25×; yêu cầu thử được chặn trước máy chủ. Lượt thử phát đã tắt
tiếng. Biên bản chỉ xác nhận hành vi giao diện.


## Lưu nhận xét từng bản khi còn chờ duyệt

Nút Save review draft lưu người ghi nhận, các ghi chú A–F có timestamp và
ghi chú sửa tùy chọn theo export ID và SHA-256. Mở lại đúng bản để tiếp tục
ghi. Checkbox xem/nghe và xác nhận phê duyệt vẫn cần người duyệt đánh dấu
ở lần gửi quyết định. Bản nháp không thay revision, verdict hay review.json.

Chromium ở khung 390 px thử hai bản sao v007 có cùng hash với master. Lưu
nhận xét riêng cho hai tỷ lệ trả HTTP 200, mở lại sau khi restart vẫn đọc
đúng nội dung, dùng hash tỷ lệ còn lại trả HTTP 400. Giữ NEEDS_REVIEW cho
cả hai và không lưu lượt xác nhận xem/nghe. Gói đăng đối chiếu đủ revision,
profile và SHA-256 từng file. Biên bản: `output/rd7/results.json`. Dữ liệu
thử chỉ nằm trong workspace sao chép. Hai link duyệt trên localhost 62461
tiếp tục trỏ đến workspace thật.


## Demo bị từ chối khi dựng, rồi resume

Ca `output/pr8/results.json` dùng recording và capture fixture của tập Export.
Đã đưa capture qua bước chọn nguồn, mô phỏng guard từ chối framing ở bước
dựng cảnh, rồi ngắt trước khi queue bản master. Tiến trình CLI mới resume
đúng checkpoint. Hai bản 360 frame decode đầy đủ, giữ cùng PCM và SRT. Mỗi
gói chứa đúng revision, profile và hash MP4. Cả hai timeline có đúng một
yêu cầu quay lại Export, giữ hình người dẫn và giữ NEEDS_REVIEW.

Ở master thật 01:35,03–01:42,23, đối chiếu nhận dạng trên PCM trùng khớp với
cả hai v007 xác nhận câu “Rồi sau đó thay ảnh vào và chạy lại”. Pickup cần
cho thấy ảnh nguồn được thay, lần Runway chạy lại, rồi trạng thái hoặc clip
của đúng lượt chạy. Phần CTA chứa tên riêng GitHub mà ASR đọc sai. Lượt
nghe toàn bộ 1× và việc nghe lại CTA vẫn cần người duyệt.
Xem `output/pr8/v7-dialogue-check.json` cho PCM hash và kết quả theo mốc.


## Bổ sung capture trong Library và resume

Lượt đầu phát hiện lỗi quyền: bản ghi Library có metadata quyền, trong khi
AutoCut cần các quyết định độc lập như output, listen và train. Sau khi chỉ
truyền các quyết định và giữ căn cứ quyền, Library chọn capture thành công.
Nguồn đánh dấu minh họa, style reference hoặc fixture kỹ thuật vẫn bị
chặn theo vai trò. Fixture kỹ thuật dùng được trong episode thử nghiệm.

Trên đúng run test đang giữ pickup Export, đã lưu và ưu tiên capture qua
API Library của Cutroom. Lệnh CLI resume đi vào server đang mở workspace.
Cả 9:16 và 16:9 chuyển revision 3 → 4, hết pickup và giữ NEEDS_REVIEW.
Timeline bản mới có target 00:00,50, contact 00:01,20 và result 00:02,00
trên nguồn fixture. Hai bản cũ và ZIP cũ giữ nguyên SHA-256. Voice stem
và SRT trùng trước/sau. Đã decode bản mới và đối chiếu ZIP mới theo export,
revision, profile và hash. Xem `output/pr8/repair-result.json`.


## Resume từ Outputs

Outputs mở nút Tiếp tục dựng cho lượt dở hoặc còn pickup, và hiển thị nút
duyệt MP4/gói đăng riêng theo tỷ lệ. Nút gọi cùng dịch vụ AutoCut mà CLI dùng.
Một workspace chỉ nhận một thao tác AutoCut tại một thời điểm.

Chromium thử từ một lượt CLI thiếu capture Export. Sau khi thêm capture vào
Library, bấm Tiếp tục dựng trả HTTP 200. Gửi một yêu cầu resume khác khi
lượt đó đang chạy trả HTTP 409. Hai MP4 từ revision 3 lên 4. Button duyệt
mở đúng profile và link ZIP mang đúng export ID. Gọi CLI resume lần nữa
ghi REUSED_COMPLETED và giữ cả hai ID, SHA-256. Các bản cũ và ZIP cũ vẫn
trùng SHA-256. Biên bản `output/u9/result.json` và `output/u9/cli-repeat.json`
dùng fixture, verdict của MP4 là NEEDS_REVIEW.


## Mở thẳng mốc cần duyệt

Link duyệt có thể thêm `&t=<giây>` sau ID export và hash. Trên hai master
v007, Chromium mở chính xác click FFmpeg 00:33,40, đầu đoạn Runway 01:35,03
và mốc nghe CTA 01:44,84. Player dừng ở mốc, tốc độ 1×. Một mốc âm hoặc
nằm ngoài thời lượng mở ở 0:00. Trộn hash của tỷ lệ còn lại không mở được
player. Xem `output/ar/v7-review-checkpoints.json` cho các mốc kiểm thật.
Để duyệt toàn tập, mở từ 0:00.
