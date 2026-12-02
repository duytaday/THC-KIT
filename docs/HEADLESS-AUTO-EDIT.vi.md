# Dựng cả thư mục khi UI đóng

## Tỷ lệ xuất và bộ đăng bài

Từ checkout trên ổ D, nạp runtime bằng `. .\talking-head-qc\tools\use_d_storage.ps1`.
Thêm `--profile 9:16`, `--profile 16:9` hoặc `--profile both` vào lệnh
`python app/cli.py auto-edit` bên dưới. Nếu bỏ cờ, mặc định vẫn là 9:16.
Trong **Hướng dẫn dựng video đầu tiên**, sao chép yêu cầu cho Codex và ghi tỷ lệ muốn xuất trước khi gửi. Outputs có bộ lọc tỷ lệ và
giữ bản mới nhất cho từng tỷ lệ cùng lịch sử.

Mỗi entry trong JSON có `outputs[profile]` với đường dẫn MP4, SRT, QC,
ZIP và hash. Các trường `output_path` và `export_id` ở cấp tập trỏ tới
bản ưu tiên để dùng được với script cũ. Khi hai tỷ lệ cùng revision,
bản ưu tiên là 9:16. Để giao đúng bản, chọn từ `outputs` và đối
chiếu profile, revision, export ID và MP4 SHA-256 trong `manifest.json`
của ZIP. Nếu encoder đã lưu xong một tỷ lệ, resume dùng lại đúng MP4
đó khi fingerprint và hash khớp. Lưu caption đăng bài hoặc chọn frame
thumbnail tạo gói mới cho cùng MP4. Thêm bìa bên trong video tạo bản
xuất mới riêng cho tỷ lệ đã chọn.

Catalog nhận `logo` dạng PNG/JPEG và `brand_clip` dạng video với
`rights.output: true` và tùy chọn `episodes`. Clip branding xuất hiện
dưới dạng overlay ngắn trên khoảng còn người nói sau hook, tránh các
cảnh minh họa và proof đã gắn. Âm thanh clip được loại khỏi mix. Nếu
thiếu khoảng phù hợp, báo lý do trong `edit-review.json`. Ảnh có vai
trò `image` được dùng để minh họa riêng.

Bản ngang dựng trực tiếp trên canvas 1920×1080, dùng lại các mốc lời
và nguồn demo, đồng thời tính lại vùng đọc. Cảnh motion dọc tự động
có thể bỏ phần trang trí ở bản ngang. Recipe và `profile_layout` ghi
rõ từng fallback. Cảnh motion dọc đã được biên tập viên chọn hoặc khóa
cần treatment ngang được kiểm. Với clip màn hình đã có khoảng đệm dọc, đặt `landscape_crop` theo
`[width,height,x,y]` nguồn trong Cutaways để lấy vùng cần xem. Khi đã
có mốc kết quả, phụ đề bản ngang tránh ROI từ thời điểm kết quả
xuất hiện. Từng master có QC độc lập và cần xem nghe riêng trước
khi giao.

Chạy từ checkout THC-KIT với Python 3.11+, FFmpeg/FFprobe. Không cần LoRA hoặc UI. Codex/Claude chuyển yêu cầu tiếng Việt thành các lệnh dưới đây; `cli.py` nhận tham số có cấu trúc, không phải một chatbot độc lập.

```powershell
python app/cli.py auto-edit --workspace './Kênh Ali' --inputs './recordings' --scripts './scripts' --components './components' --preset './examples/headless/tutorial-calm.json' --out './outputs' --json
```

Dùng `--template './examples/headless/tutorial-template.json'` thay `--preset` để nhập template dạng dữ liệu. Thêm `--plan-only` để kiểm tra mapping và nguồn trước khi dựng. Thiếu script: dùng `--allow-transcribe` nếu local ASR đã cấu hình; nếu chưa, tập đó nhận `NEEDS_INPUT` và các tập khác tiếp tục. Script TXT/SRT do creator cung cấp chưa được coi là đã kiểm tra khớp tiếng nói.

## Chuẩn bị nguồn

Mọi tham số đường dẫn CLI tương đối với CWD. Đường dẫn trong manifest/catalog tương đối với **file JSON chứa nó**. Giữ recording, demo, ảnh, nhạc, B-roll và style reference đúng vai trò. Không tự cấp quyền dùng reference trong output hoặc training.

Ưu tiên `recordings/thc-manifest.json`:

```json
{"episodes":[
  {"id":"01","recording":"01.mp4","script":"../scripts/01.srt"},
  {"id":"02","recording":"02.mp4","script":"../scripts/02.srt"}
]}
```

Nếu không có manifest: dùng mapping đã xác nhận cùng hash nguồn, rồi ghép basename duy nhất bằng matcher hiện có. Hai `capture.mp4` ở hai thư mục không được ghép cùng một script theo phỏng đoán. Multi-take assembly/EDL chưa được CLI này hỗ trợ: chỉ định recording đã chọn rõ ràng; manifest còn `takes` bị giữ lại để creator xử lý, không âm thầm bỏ take.

`components/catalog.json` chứa các component đã được quan sát. Ví dụ schema demo (phải thay mốc và ROI bằng nguồn thật):

```json
{"components":[{
  "id":"export-demo","file":"capture.mp4","role":"screen_recording",
  "demonstrates":"export_video","runtime":"native",
  "rights":{"output":true,"analysis":true,"listen":false,"train":false},
  "permission_evidence":"Recording của creator; được phép dùng trong tập này",
  "anchors":{"offset":0,"target":0.5,"contact":1.2,"result":2,
    "target_roi":[80,180,240,70],"contact_point":[180,210],"result_roi":[80,300,540,90]},
  "framing":"control_result_cuts","result_hold_seconds":1
}]}
```

`source_sha256` tùy chọn ràng buộc metadata với đúng bytes; nên dùng cho catalog đã kiểm tra. Khi hash đổi, component bị loại thay vì tái dùng mốc cũ. Action hỗ trợ hiện tại: `export_video`, `add_subtitles`, `save`, `open_file`. Claims ngoài grammar này cần mapping scene/component rõ ràng và review, không được coi là engine đã hiểu hết ngữ nghĩa.

Các role khác: `broll`, `image`, `logo`, `music`. B-roll/ảnh dùng `tags` và `description` khớp câu đang nói; ảnh PNG/JPEG được render qua engine hiện có. Có thể giới hạn `creator`, `episodes`, khai báo `baked_camera`, `baked_sfx` để tránh chồng camera/click. Chỉ source có quyền output và runtime hợp lệ mới được chọn. Component runtime ngoài native vẫn cần cấu hình/import render; có trong catalog không có nghĩa đã chạy được.

## Quyết định dựng và review

Engine dùng rules + truy xuất preference local theo style/episode/beat; không gọi provider ngoài và không tự train. Hook, demo, CTA và các đoạn giải thích được gắn lại từ script hiện tại. Native component, transition hard-cut, SFX và nhạc từ preset được ghi trong receipt. Giữ nguyên trường `locked_fields`; chỉ các trục được phép mới có biến thể A/B/C. Preset khóa hết trục sẽ có ít biến thể thực sự khác nhau; không tạo bản trùng để giả đủ ba.

Thiếu demo: ghi đúng câu cần quay, giữ presenter và gắn nhãn minh họa trong draft, dựng phần còn lại rồi tiếp tục tập sau. Auto selection dùng `reviewer_kind=auto`; không trở thành nhãn SFT hay lượt xem/nghe của người thật. Cảnh runtime/safe-area không render được được báo trong decisions.

Mỗi master dùng chung Workspace → planner → renderer → sáu QC gate với UI. Mặc định decode/identity/QC; render đối chứng lần hai chỉ khi bật `CUTROOM_VERIFY_REPRODUCTION=1`. Các source, hash, revision, preset, component, lý do chọn/loại và pickup nằm trong JSON kết quả, workspace và `receipt.json` cạnh output. Master đang chờ xem/nghe toàn bộ ở 1× luôn `NEEDS_REVIEW`. Full decode và fixture pixel pass không thay thế review đó.

## Dừng, chạy tiếp và sửa một tập

```powershell
# Lần đầu: dừng có kiểm soát sau tập đầu, dùng để xác minh checkpoint
python app/cli.py auto-edit --workspace './Kênh Ali' --inputs './recordings' --scripts './scripts' --components './components' --preset './examples/headless/tutorial-calm.json' --out './outputs' --stop-after 1 --json
python app/cli.py status --workspace './Kênh Ali' --run RUN_ID --json
python app/cli.py resume --workspace './Kênh Ali' --run RUN_ID --json

# episode-02-patch.json: {"when_quote":"Add subtitles","music_delta_db":-3}
python app/cli.py revise --workspace './Kênh Ali' --run RUN_ID --episode 02 --patch './episode-02-patch.json' --json
python app/cli.py resume --workspace './Kênh Ali' --run RUN_ID --json
```

Scoped music cần một câu duy nhất có timing SRT trong tập. Envelope được map qua EDL sang master clock, trước ducking. Không đổi gain cơ sở của preset. Đổi lựa chọn scene bằng patch `{"round":"ROUND_ID","choice":"B"}`; đây là directive của terminal, không phải xác nhận đã xem/nghe. Retry cùng patch chỉ tạo một logical change, kể cả sau export; dùng `--request-id` mới nếu cố ý muốn áp dụng cùng delta lần nữa. ID đã dùng với payload khác bị từ chối. `resume` chỉ reuse tập có fingerprint và master hash còn khớp; dependency đổi tạo revision mới. Bản cũ vẫn còn. Nghiệm thu dừng sau tập hoàn tất không chứng minh khôi phục chính xác frame đang encode khi máy mất điện.

JSON stdout phục vụ agent, progress JSONL trên stderr và `auto-runs/RUN_ID/progress.jsonl`. CLI thường ghi `.thc-workspace.json` tại CWD để lần sau tìm đúng workspace; `--no-remember` tắt việc đó.

## UI dùng chung dữ liệu

```powershell
python app/app.py --data './Kênh Ali'
```

- **Dự án** quản lý bản quay, kịch bản và tư liệu theo từng dự án.
- **Library**: nhập/chọn preset, template JSON, component cá nhân và xem runtime. Component JSON `format=thc-component/1` tham chiếu `asset` đã thêm trong workspace; `role`, `name`, `tags`, `output_permission=true`, `permission_evidence` là dữ liệu, không chạy code. Screen demo còn cần action + anchors như catalog.
- **Outputs**: master, phiên bản, lý do chọn nguồn, pickup và link A/B/C từng scene sau batch. Công cụ reference/style nâng cao nằm trong Library.

App và CLI dùng cùng OS lock. Khi UI đang mở, CLI gửi thao tác về API loopback của **đúng workspace**; không mở writer thứ hai. Đóng UI không mất lịch sử. Không sửa `workspace.json` thủ công khi một writer đang dùng nó.

## Giới hạn đã công bố

Nghiệm thu ba tập dùng giọng tổng hợp và màn hình test có nhãn, kiểm tra source correspondence, âm thanh A/B/C, checkpoint/resume và phân biệt trạng thái. Chưa chứng minh chất lượng sáng tạo trên ba episode thật hoặc tự hiểu mọi claim. Không có LoRA mới được train/promote; prompt-prefix hash ổn định không phải provider prompt-cache hit. Bản cài đặt đóng gói mới chưa được phát hành.


## Sửa một câu từ bản xuất

Trang **Dự án** dùng để quản lý bản quay và tư liệu dự án. Mở **Outputs** để
xác định đúng bản xuất và mốc cần sửa. Thực hiện sửa theo batch bằng CLI.

CLI dùng `revise --run RUN --episode EPISODE --revision REV --request-id ID --patch FILE`.
FILE có dạng:

```json
{"passage":{"export":"EXPORT_ID","sha256":"MASTER_HASH","beat":"caption-1","cues":[{"index":1,"text":"Bấm nút này."}],"asset":"ASSIGNED_ASSET_ID"}}
```

Khi app đang chạy, lấy beat/cue của bản xuất từ
`GET /api/creator/editor?id=SOURCE_ID&export=EXPORT_ID`. Bỏ `asset` để giữ hình, hoặc đặt
chuỗi rỗng để về presenter. Bỏ `cues` để chỉ thay hình. Demo có claim đã gắn
cần chỉnh trong trình chỉnh demo để xác minh lại nguồn và mốc. Sau khi lưu bằng revise, CLI
`resume` dựng revision đã lưu bằng cùng queue. MP4 mới và QC nằm trong thư mục
export của workspace, được trả về qua `status`. Bản cũ vẫn có trong history.
