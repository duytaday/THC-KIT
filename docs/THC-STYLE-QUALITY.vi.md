# Nghiệm thu style pack THC

Quy trình này đánh giá file và trạng thái do THC thật tạo. Bộ thử development dùng các clip tổng hợp có thời điểm biết trước. Một pack dự kiến không nhận quyền phát hành từ kết quả bộ thử này.

## Lệnh chạy

Từ checkout triển khai, dùng Python có Pillow và một thư mục runtime chứa FFmpeg và FFprobe trong PATH. Tham số `--checkout` chỉ checkout hoặc thư mục cài đặt đã có các lệnh `style reverse`, `style extract` và `style nct-scene`. Bản thử ghi nhận commit và SHA của các file Python để phân biệt mã đang sửa với Git HEAD.

```powershell
python -B -X utf8 app/cli.py style-quality run --checkout "$THC_REPO" --out "./output/style-quality-new-trial" --font "C:/Windows/Fonts/arialbd.ttf"
python -B -X utf8 app/cli.py style-quality summary "./output/style-quality-new-trial/report.json"
python -B -X utf8 app/cli.py style-quality rubric-request "./output/style-quality-new-trial/report.json" --artifact "B/after/render.mp4"
```

Mở `review.html` trong thư mục chạy để xem checkpoint, lỗi, thời điểm và MP4. Mỗi trial dùng thư mục mới. Lượt bị lỗi vẫn được giữ. File `report.json` ghi cấu hình, phiên bản, lần gọi lệnh và hash của artifact. Lệnh summary kiểm lại các file trước khi tổng hợp. `rubric-request` tạo yêu cầu đọc đúng MP4 đã ghi dấu và chỉ cấp quyền quan sát. Phiên này không gọi model hay dùng dịch vụ có phí.

## Duyệt và khóa một ứng viên đã được đánh giá độc lập

Dùng `THC.cmd style-quality register --workspace <workspace> --candidate <candidate.json> --contract <contract.json>`
để đăng ký SHA chính xác của ứng viên và hợp đồng. Lệnh trả mã `style`. Dùng mã
này trong các bước tiếp theo, kể cả khi nhiều ứng viên dùng cùng tên. Đóng phiên UI
của workspace trong lúc chạy ba lệnh này để CLI có quyền ghi độc quyền.

Trên Windows, quản trị viên đặt `Talking Head Cutroom/style-approval-trust.json`
trong thư mục ProgramData, với quyền ghi giới hạn cho người quản trị cấu hình.
File có `format` là `thc-style-approval-trust/1`, `workspace_path` là đường dẫn
tuyệt đối, `workspace_id` là định danh cố định, `creator` là người sở hữu preset,
và hai mục `evaluator` và `operator`, mỗi mục có `id` và `public_key` Ed25519.
Hai vai trò dùng danh tính và khóa riêng biệt. Người giữ khóa ký bên ngoài workspace.
THC kiểm chữ ký qua OpenSSH. [Tài liệu OpenSSH](https://man.openbsd.org/ssh-keygen#ALLOWED_SIGNERS)

1. Đơn vị đánh giá độc lập chuẩn bị báo cáo `release-proving` với `test_only: false`,
   `workspace_id`, `evaluator_id` và `review_artifact` đúng một MP4 có trong bằng chứng
   của ca transfer đạt. Hồ sơ cùng thư mục gồm ứng viên, clip trích, hai preview
   tương đương và đổi nội dung, và các file đã được băm trong báo cáo. Đơn vị đánh
   giá ký `report.json` bằng namespace `thc-style-evaluation-v1`.
2. Người duyệt mở MP4 được ghi trong `review_artifact`, xem và nghe ở 1×, rồi ghi
   quyết định vào `observations.json`. File có `decision: "APPROVE"`,
   `playback_speed: 1`, `watched_entire_media: true`, `listened_entire_media: true`
   và `ratings` gồm bảy mục trong [rubric](THC-STYLE-QUALITY-RUBRIC.vi.md). Mỗi mục
   cần `rating`, `time_range`, `observation`, `impact` và `suggested_fix`.
3. Tạo phiếu gắn đúng phiên bản, ký bằng namespace của người duyệt, rồi khóa
   preset bằng hai chữ ký. Dùng PowerShell trong thư mục gói và đặt đường dẫn
   cho các biến theo hồ sơ của bạn.

```powershell
.\THC.cmd style-quality review-request --workspace $workspace --style $styleId --report $report --evaluation-signature "$report.sig" --observations $observations --out $review
ssh-keygen -Y sign -f $operatorKey -n thc-style-approval-v1 $review
.\THC.cmd style-quality promote --workspace $workspace --style $styleId --report $report --evaluation-signature "$report.sig" --review $review --review-signature "$review.sig"
```

THC kiểm lại báo cáo, phiên bản draft, khóa công khai và SHA của MP4 ở lúc ghi.
Khi nhận `LOCKED`, dùng mã `style` làm `--preset` cho lần dựng. Gửi lại đúng phiếu
trả cùng preset. Quyết định này cấp quyền dùng preset trong workspace đã khai.
Duyệt một master, cấp quyền đăng và cấp quyền huấn luyện vẫn dùng các quyết định
riêng. Chữ ký xác thực khóa đã được cấp vai trò, còn nội dung quan sát là xác
nhận của người duyệt. Bộ thử local chỉ kiểm cơ chế bằng khóa và dữ liệu thử.

## Audit từ backend đến trạng thái

| Vị trí và quyết định | Phản ví dụ | Thay đổi và cách kiểm |
|---|---|---|
| `reverse_edit.candidate` / `evaluate` trong checkout THC chính. Một candidate gắn hai hash props khác nhau và một file có thể mở | Props mới nhưng biên nhận hoặc anchor thuộc recording cũ | Harness đối chiếu input, source clock và vùng glyph của MP4. B dùng clip có 5%, rồi dùng một recording mới khai báo 4%. G4 vẫn cần mắt/nghe |
| `series_library.freeze` là lệnh chụp cấu hình sau một lựa chọn A/B | Client tự khai reviewer là human, gọi freeze thay cho duyệt pack đã ghi contract | Candidate quản lý bằng contract bị chặn tại domain service. JSON candidate cũng bị từ chối trên API nhập preset và CLI auto-edit. Preset cũ vẫn có thể lưu và dùng để xem thử |
| `Workspace.review` và `qc_bridge.approve` là cùng service cho hai bề mặt. Trước sửa, một số đối chiếu source/bundle diễn ra sau khi lưu biểu mẫu | Giữ nguyên MP4 nhưng thay profile hoặc phụ đề ngay trước khi duyệt | Kiểm lại bundle và demo đang thiếu trước khi ghi review. C kiểm bản cũ trên revision mới. Unit test đổi profile mà giữ nguyên MP4 |
| `automarketing.native.adopt` nhập bản dựng. Trước sửa, package luôn có danh sách pickup rỗng | MP4 giải mã tốt nhưng THC yêu cầu quay rõ kết quả Save | Gói mới giữ phiếu theo đúng QC và acceptance profile của export đã chọn. AutoCheck báo `scene.pickup`. Gói có pickup chặn APPROVED |
| `style_quality.verify_report_target` dùng chung cho summary, yêu cầu rubric và kiểm promotion. Trước sửa, summary chỉ đối chiếu SHA manifest và các file bằng chứng | Đổi version được hiển thị mà giữ SHA. Dùng lại check từ trial khác có cùng artifact | Đối chiếu ID, version, SHA và trial với hợp đồng đã khóa. CLI nhận report gốc và từ chối cả hai đối chứng. [Ca thử R7](../output/style-quality-native-r7/report-validation.json) |
| `autocheck.record_presenter_audio` kiểm lời trên MP4 cuối của suất quay. Trước sửa chỉ hiện từ lệch đầu tiên | Whisper bỏ sót từ phủ định đầu câu và nghe nhầm một từ ở câu tiếp theo | Lưu từng cụm lệch kèm khoảng nghe, đối chiếu trên toàn bộ Video‑02 và test hai lỗi rời nhau. Verdict vẫn dựa trên chuỗi đã chuẩn hóa. [Báo cáo R10](../output/pe-r10/full-master-narration-eval.json) |

Audit dựa trên file, service và bằng chứng chạy. Không có thay đổi prompt gửi model sản xuất. Prompt mới chỉ phục vụ grader development, có hash riêng. Lượt đầu phát hiện bộ đọc chờ JSON từ một CLI chỉ trả receipt file. Đã sửa adapter và chạy lại cùng fixture. Đây là sửa harness, không phải cải thiện mô hình dựng.

## Bằng chứng theo gate

| Gate | Phần đã thực thi | Phần cần thêm |
|---|---|---|
| G0 | Phân tích thật, full decode, source SHA và hash mẫu PTS. Bộ dò màu độc lập dùng truth ở frame 30 và 84 | Nhãn thật cho event đã chọn và độ phủ ngoài mẫu |
| G1 | Xuất và decode parent/crop, đo entry/hold/exit, cạnh vùng di chuyển ở bốn khung và audio track. Crop gán nhãn trong suốt bị từ chối | Mặt nạ và track bị che theo thời gian trên footage người thật |
| G2 | Renderer đọc tài liệu thật của fixture, tạo MP4 và đóng dấu props. Kiểm clip tương đương và clip có payload mới | Motion fidelity cho chart có entry, settle, hold, exit và nguồn đo |
| G3 | Thay 5% bằng 4%, thay recording và mốc. Đo thấy vùng text thay đổi và vùng nền đối chứng giữ nguyên | Đọc giá trị và nguồn trên bản toàn tập, độ phủ nhiều cảnh và 16:9 cho style này |
| G4 | Chấm thiếu quan sát là NEEDS_REVIEW, chuẩn bị rubric và yêu cầu observer cho đúng file | So người và model. Đánh giá khả năng đọc, voice/SFX, hook, CTA, style và tác động tới người xem |
| G5 | Render B từ một preset version đã lưu. Thay đúng demo, mở lại workspace, render file mới, chặn stale update và stale review. Report development không đủ quyền promote | Duyệt pack qua bề mặt có xác nhận người duyệt đáng tin, chạy đủ chuỗi 8 lượt trước nghiệm thu |

Ca C dùng bản ghi, nhận cảnh và kết quả demo tổng hợp. Duyệt dùng `validate_only`. Bản ghi đầu của case C là snapshot preset để thử đổi cảnh. Chứng nhận style pack còn ở trạng thái candidate. Khi thiếu runtime hoặc có lỗi thao tác, check mang ERROR. Bộ tổng hợp giữ required check chưa giải quyết và buộc từng suite có đối chứng âm thật sự FAIL.

## Hook đang dùng

- `after_reference_analysis/1`, `after_excerpt_export/1`, `after_component_extraction/1` chạy trong harness sau lệnh native. Owner là Reference Lab và grader code. Đầu vào là source SHA, ranges, media và evidence. Kiểm có lỗi chặn trial đạt G0/G1.
- `before_reconstruction/1` lấy schema, payload, font, input clip và SRT đóng dấu khi gọi renderer. `after_component_render/1` giải mã MP4 và ràng buộc receipt với mọi input. Owner là renderer và grader G2/G3.
- `before_style_validation/1` đóng hợp đồng, target và dataset trước khi chạy. `style-quality promote` gọi `before_style_promotion/1` sau khi kiểm báo cáo và phiếu ký. App snapshot route chặn pack đã đăng ký contract. Pilot thật cần quản trị viên nạp hai khóa công khai và đơn vị đánh giá cung cấp hồ sơ release.
- `on_asset_replaced/1` và `on_revision_commit/1` kiểm bản cha trong Workspace. Sau khi thay source ở ca thử, cả review cũ lẫn cập nhật từ tab cũ đều bị từ chối. Thay duration cần một ca riêng để kiểm downstream.
- `after_master_export/1` dùng QC bundle theo file. `before_master_approval/1` đối chiếu lại MP4, SRT, profile, render project, dependencies, trạng thái demo và phạm vi xem/nghe. Dữ liệu thiếu hoặc sửa sau QC giữ trạng thái chờ.

Khoá chạy của ca thử gồm trial ID, case, control, candidate hash, contract hash và phiên bản grader. Lỗi có thể chạy lại trong trial mới trong ngân sách đã khai báo. Runtime render riêng giữ logic retry hiện có. Bộ eval chưa tái sử dụng cache giữa hai trial, chưa đo warm-cache hoặc best-of-three. Khả năng cache của provider chưa đo.

## Tách split và hill climb

Manifest development chỉ nhận bốn role được phép và family theo ca. Các file gốc, trích, crop, transcript và lịch sử của một family phải đi cùng split. Workspace case C giới hạn SHA được import. Runner dùng clip tổng hợp và không mở kho sealed. Việc phân quyền OS cho independent evaluator phải thiết lập riêng trước khi chạy final.

Dùng quy trình `editing_evals` hiện có khi so baseline và candidate. Mỗi vòng chỉ thay một yếu tố. Giữ grader, dataset và ngân sách, ghi phản ví dụ trước khi sửa, giữ baseline nếu phát sinh hard regression. Vòng này chưa có phép so chất lượng model, chưa có telemetry cache và chưa hiệu chỉnh rubric với người thật. [Rubric](THC-STYLE-QUALITY-RUBRIC.vi.md)
