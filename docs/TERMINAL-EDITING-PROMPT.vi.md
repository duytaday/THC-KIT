# Prompt cho Codex/Claude trong terminal

Đây là prompt vận hành dựng video. Khi phát triển hoặc mở rộng kit, dùng [master prompt đầy đủ](THC-KIT-MASTER-PROMPT.vi.md); checkpoint và yêu cầu chưa hoàn tất được ghi riêng ở đó.

Chạy trong checkout THC-KIT. Đọc `docs/HEADLESS-AUTO-EDIT.vi.md`, xác nhận interpreter/FFmpeg và workspace hiện tại. Dựng toàn bộ recording trong thư mục tuần này theo preset Tutorial Calm bằng `app/cli.py auto-edit`, kể cả khi UI đóng. Dùng engine, workspace, assignment và QC hiện có; không viết pipeline render khác.

Lấy đường dẫn recording, scripts, components, preset/template và output từ yêu cầu/cấu trúc project. Giải thích đúng CWD-relative và manifest-relative; không sao chép đường dẫn episode cũ. Nếu đủ dữ liệu, chạy `--plan-only` rồi batch ngay trong phạm vi đã được yêu cầu. Mapping mơ hồ phải hiện theo tập; các tập đủ nguồn tiếp tục. Giữ source và take chưa quyết định.

Tự chọn demo, B-roll, ảnh, animation native, logo, transition, SFX và nhạc theo câu nói, vai trò và cảnh liền kề, quyền sử dụng, runtime và preset locks. Demo chỉ phù hợp khi recording có đúng target → action → readable result; tên file và reference đẹp không chứng minh điều đó. Giữ camera/SFX đã baked và một controller mỗi thuộc tính. Có thể giữ A-roll khi thêm hiệu ứng không giúp người xem. Khi chưa có adapter phù hợp, dùng rules + scoped local retrieval; ghi model thực dùng, không tự tải/train hoặc đưa media lên cloud.

Xuất trọn mỗi tập thành MP4 mới có phiên bản và chuẩn bị A/B/C hợp lệ trên cùng voice/cut/captions. Nếu thiếu demo, ghi đúng câu cần quay, dùng presenter/minh họa có nhãn trong draft khi có thể và tiếp tục tập sau. Không thay minh họa bằng tuyên bố đã chứng minh thao tác.

Theo dõi run ID, stderr progress và `status`. Nếu dừng, `resume` run cũ; không bắt đầu run mới chỉ để chạy lại các tập đã xong. Với yêu cầu sửa một tập/câu, dùng `revise` có scope cụ thể rồi resume. Kiểm tra export ID/hash các tập không liên quan và immutable preset vẫn giữ nguyên. Không tự ghi `human`, positive training label hoặc READY. Master chờ người xem/nghe toàn bộ 1× phải `NEEDS_REVIEW`.

Bàn giao lệnh thực chạy, đường dẫn từng master và A/B/C, preset/version/hash, component thực dùng, câu và nguồn chứng minh, lựa chọn thay thế/bị loại, QC, pickup và next action. Tách rõ thử nghiệm fixture khỏi review sản phẩm thật; không gọi source hash, pixel checks hoặc decode pass là nghe duyệt. Nếu UI cần mở sau đó, dùng cùng `--data` và ba mục Dự án / Library / Outputs.

## Sửa video bằng Codex qua THC CLI

Để chat trực tiếp với Codex trong terminal, mở PowerShell trong checkout THC-KIT
và truyền run cùng episode ID từ lệnh `status`:

```powershell
. .\talking-head-qc\tools\use_d_storage.ps1
python app/cli.py edit-prompt --workspace './Kênh Ali' --run RUN_ID --episode EPISODE_ID --chat
```

Trong phiên này, gõ yêu cầu bằng tiếng Việt và tiếp tục trao đổi sau mỗi lần
dựng. Bản sửa nằm trong Outputs của cùng workspace. Nếu cần gửi một yêu cầu
rồi để Codex chạy, dùng `--text`:

```powershell
python app/cli.py edit-prompt --workspace './Kênh Ali' --run RUN_ID --episode EPISODE_ID --text 'Ở câu nói về Save, giữ footage hiện có và chỉnh phụ đề thành “Lưu thay đổi”.' --preview
```

Bỏ `--preview` để gửi trực tiếp cho Codex đã đăng nhập trên máy. Dùng
`--prompt-file './sua-tap.md'` hoặc `--stdin` cho yêu cầu nhiều dòng UTF-8.
Cả chế độ gửi một lần và chế độ chat dùng chung run, episode và lịch
sử bản xuất trong workspace THC, kể cả khi UI đóng. Kiểm tra `status` hoặc mở
Outputs sau khi Codex xong. Nếu thư mục render nằm ngoài checkout và workspace,
cấu hình quyền ghi cho vị trí đó trong sandbox Codex.

### Checklist kiểm tra luồng

- [ ] Dùng `status` để tìm đúng run, episode và phiên bản cần sửa.
- [ ] Dùng `--chat` để trao đổi liên tục hoặc `--preview` để xem trước yêu cầu.
- [ ] Sau lượt sửa, đối chiếu bản MP4 mới trong Outputs và kiểm bản cũ còn trong lịch sử.
- [ ] Xem và nghe bản MP4 mới ở 1× trước khi duyệt.

## Sửa tại mốc đang dừng trong Outputs

Mở bản mới nhất đúng tỷ lệ trong **Outputs → Xem lại**. Dừng ở khung hình cần sửa rồi chọn **Sửa đoạn này**. Với một chi tiết cụ thể, bấm **Chọn vùng** và kéo khung quanh chi tiết đó. Nhập yêu cầu, chọn **Xem đề xuất**, rồi chọn **Áp dụng và dựng lại** khi nội dung và mốc đã đúng. Chọn **Xem bản mới** để kiểm tra kết quả.

Lệnh giữ export ID, SHA-256, tỷ lệ và giây trên MP4. THC dùng bảng ánh xạ của
lần render để tìm câu tương ứng trên nguồn. Phạm vi hiện gồm một cue phụ đề
đang hiển thị, B-roll đã gán cho câu, hoặc quay về presenter khi lớp hiện tại
cho phép. Với yêu cầu khác, CLI nêu rõ giới hạn. Nếu đã có bản mới hoặc khung
hình không khớp một đoạn duy nhất, mở bản mới và dừng vào đúng câu.

- [ ] Đối chiếu mốc dừng với câu và cue mà `--preview` trả về.
- [ ] Kiểm tra bản mới đúng tỷ lệ trong Outputs và còn ở `NEEDS_REVIEW`.

## Tag và thư viện của dự án

Mở một dự án, chọn **Tùy chọn → Tư liệu dự án** và chọn loại tư liệu để thêm B-roll, logo PNG/JPEG, poster
hoặc clip logo động MP4/MOV. Poster mới nhất dùng làm ảnh thẻ dự án. Chọn
một bản quay rồi bấm **Sử dụng** cạnh logo hoặc logo động để áp dụng cho lượt
dựng tiếp theo. B-roll của dự án xuất hiện trong công cụ sửa đoạn của các
bản quay cùng dự án, kể cả bản quay thêm sau. Tag dựng giúp lọc dự án và cung
cấp ngữ cảnh cho Codex khi sửa tại mốc dừng. Preset tải theo workflow hiện có.

Prompt đã triển khai

> Chỉ hiển thị bản quay đang dùng trong danh sách nguồn và bản xuất mới nhất
> theo từng nguồn và tỷ lệ trong Outputs. Lưu trữ các mục nhập trùng đã xác
> minh bằng SHA-256 và giữ lịch sử xuất để đối chiếu. Cho gán và lọc tag dựng
> theo từng dự án. Tách B-roll và bộ branding của từng dự án, gồm logo, poster
> và logo động. Chỉ cho bản quay cùng dự án dùng tư liệu đó. Kiểm tra việc đổi
> tên dự án vẫn giữ nguồn, tag và liên kết tư liệu.

- [ ] Tạo dự án có tag và lọc danh sách theo tag.
- [ ] Thử gán logo cho một bản quay đúng dự án và kiểm ảnh thẻ khi thêm poster.
- [ ] Đối chiếu bản xuất mới nhất theo từng tỷ lệ trong Outputs.
