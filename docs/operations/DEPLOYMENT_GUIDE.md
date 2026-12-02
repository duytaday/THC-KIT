# Vận hành AutoMarketing

Chạy từ thư mục chứa `AutoMarketing.cmd` trên Windows, với Python, FFmpeg và FFprobe của THC. Để dùng AutoContent và AutoPost, chọn checkout có `src/autocontent.mjs`, `src/posting-calendar.mjs` và Node tương thích. Chọn một thư mục dữ liệu riêng cho chiến dịch.

## Chạy workflow cho một video

```powershell
$state = '.\output\qtc-release'
$brief = '.\examples\automarketing\qtc-brief.json'
$companion = 'D:\.codex\visualizations\2026\11\24\01a20dea-104e-7f70-80eb-da857c78de83\tiktok-autoposting'
.\AutoMarketing.cmd --workspace $state workflow --brief $brief --companion $companion
.\AutoMarketing.cmd --workspace $state community-target --campaign qtc-time-split --definition total --note 'Chủ chiến dịch xác nhận tổng thành viên cuối kỳ'
```

Workflow chuẩn bị nội dung, dựng bản còn thiếu và chuyển từng đích đạt AutoCheck vào lịch AutoPost. Dashboard cho biết phiên bản, tài khoản được nhận và mục cần sửa. Dùng `feedback --campaign qtc-time-split --team AutoContent` để mở phiếu. Người vận hành có thể dừng phiên bản bằng `CHANGES_REQUESTED`. Để chạy với worker vận hành hoặc đánh giá skill trước và sau khi sửa, xem [hướng dẫn AutoCheck](AUTOCHECK.md).

Một video được chuẩn bị cho ba đích vẫn là một video và một đợt phân phối. Đối chiếu riêng trạng thái công khai và ID bài của Facebook, YouTube hoặc TikTok khi báo đã lên sóng.

### Kiểm một bản THC trước khi gửi sang nền tảng

`route-check` đối chiếu tên trong brief với cấu hình tài khoản của lịch. Thêm `--slot` để dùng đúng danh sách đích đã lưu trong suất quay.

```powershell
.\AutoMarketing.cmd --workspace $state route-check --campaign $campaign --calendar $calendar --slot $slot
```

`CASE_MISMATCH` ghi tên trong lịch khi chỉ khác chữ hoa hoặc chữ thường. `ACCOUNT_MISSING` cho biết cần kiểm kết nối hoặc xác định đúng tài khoản. `CONFIGURED` mô tả trạng thái lưu trong lịch. Quyền dùng tài khoản để gửi một bản cụ thể vẫn được kiểm ở `pilot-check`.

Lấy mã phiên bản từ sổ chiến dịch và dùng đúng `destination` đã khớp trong `route-check`. Kiểm dòng lịch đã có giờ đăng.

```powershell
.\AutoMarketing.cmd --workspace $state pilot-check --campaign $campaign --version $version --destination $destination --companion $companion
```

- `ACTION_REQUIRED` trả mã thoát 2. Mở mục có `ok: false` để xử lý theo phiên bản. `checks.account` cho biết tài khoản có khớp tên, đã bật và có phiên được xác minh trong lịch hay chưa. Nếu dòng lịch đang ở `SUBMITTING` hoặc đã báo hẹn hay đăng, làm bước đối chiếu trạng thái trước khi gửi lại.
- `checks.handoff_identity` chỉ rõ trường lệch với bản đã qua AutoCheck, ví dụ `VIDEO_SHA256`, `COVER_SHA256` hoặc `CAPTION`. Dòng đã hẹn vẫn hiện trạng thái lịch bên cạnh kết quả này. Với mã bản ghi AutoPost có sẵn từ trước khi gắn sổ AMOS, dùng `calendar-thc-preflight` với mã dòng cụ thể bên dưới.
- `STALE_HANDOFF` trong báo cáo chiến dịch có thể đi kèm “đã thay bản quay” hoặc “phiên bản cần sửa”. Báo cáo đánh dấu phiếu của dòng đang chờ và giữ lịch để đối chiếu. Với lượt đã gửi, xem biên nhận của đúng phiên bản đã gửi trước khi xử lý bản dựng mới.
- `LOCAL_GATE_PASSED` trả mã thoát 0. Báo cáo ghi mã dòng lịch, giờ đăng, mã gói đã duyệt và mã quyền gửi. Cùng bước chuẩn bị gửi của AutoPost đã kiểm nội dung trùng, khung giờ, hạn và file bàn giao trên bản đọc của lịch. AutoPost kiểm lại khi gửi và xác nhận tài khoản trên trình duyệt. Bài chỉ được báo đã công khai khi có biên nhận từ nền tảng.

Lệnh đọc sổ chiến dịch và lịch hiện có. Dùng báo cáo để kiểm từng đích mà không sửa lịch, tạo phiếu duyệt hay ghi nhận lượt gửi.

### Đối chiếu đúng MP4 trước khi đăng

`calendar-thc-preflight` đối chiếu các dòng video đang chờ hoặc đã hẹn với SHA-256 của phiên bản THC dự định bàn giao. Với bài có phối nhạc, lệnh kiểm riêng file trước phối và MP4 đang theo lịch. Dùng SHA của bản THC trước phối cho `--expected-source-sha256`.

```powershell
.\AutoMarketing.cmd --workspace $evidenceDir calendar-thc-preflight --calendar $calendar `
  --key 'QTC-THC-11/fanpage' --key 'QTC-TT-11/tiktok' `
  --thc-workspace $cutroomWorkspace --expected-source-sha256 $intendedThcSha `
  --expected-payload-sha256 $deliveryMp4Sha --companion $companion
```

`--expected-payload-sha256` nhận SHA của đúng MP4 dùng để đăng. Nếu giữ nguyên file THC để đăng, truyền cùng SHA cho hai cờ. Phối lại nhạc tạo SHA bàn giao mới. `DIFFERENT_THC_VERSION` báo lệch bản THC, còn `DIFFERENT_DELIVERY_MP4` báo lệch file đăng, kể cả khi hai file phối có chung nguồn.

`--companion` dùng bộ kiểm phiếu gốc của AutoPost. `CURRENT` nghĩa là phiếu khớp với video và nội dung đang ghi trong **dòng lịch được kiểm**. Khi dòng lịch trỏ sang bản cũ, phiếu hiện hành chỉ áp dụng cho bản cũ đó. Đổi caption hoặc bìa có thể làm phiếu hết hiệu lực dù SHA của MP4 giữ nguyên. Kết quả `MATCH` với cả hai cờ xác nhận danh tính tệp cục bộ và phiếu AutoPost trên snapshot đã đọc.

Với `SCHEDULED`, xác nhận bài đã hẹn trên nền tảng trước khi chuẩn bị lượt gửi tiếp. Quyền gửi và điều kiện lịch của AMOS được kiểm riêng theo từng đích. Lệnh này chỉ đọc lịch và lưu báo cáo đối chiếu. [Ca tập 11](../../output/qtc-episode11-rehearsal/REVIEW.md)

### Đối chiếu bài đã đăng từ lịch AutoPost

`calendar-evidence` dùng key của từng đích để lưu bằng chứng cho các bài đã có nhật ký đăng. Lệnh kiểm SHA của tệp cục bộ, bản trước phối nhạc và ảnh bìa nếu có. Dùng `--thc-workspace` để đối chiếu thêm registry THC. Biên nhận ghi loại `SOURCE_ASSET` hoặc `EXPORT` theo mục tìm được và kiểm lại bytes trong workspace.

```powershell
.\AutoMarketing.cmd --workspace $evidenceDir calendar-evidence --calendar $calendar `
  --key 'QTC-THC-04/fanpage' --key 'QTC-TT-04/tiktok' `
  --thc-workspace $cutroomWorkspace --observations $browserObservation
```

Tệp tùy chọn `--observations` là mảng gồm `key`, `account`, `url`, `observed_at`, `caption`, `caption_scope` và `visibility`. Dùng `caption_scope: body` khi chỉ đối chiếu phần chữ chính hoặc `full` khi có cả hashtag. Dùng `visibility: public` khi trang hiển thị nhãn công khai và `unknown` khi trang chưa cho thấy tín hiệu đó. Biên nhận ghi quan sát từ trình duyệt và mã băm của nội dung đã đối chiếu. Mỗi báo cáo dùng SHA snapshot của lịch và có tên theo nội dung. Chức năng này lưu bằng chứng ngoài sổ quyền gửi. [Ca thật tập 04](../testing/TEST_RESULTS.md#quantechcap--đối-chiếu-tập-04-trên-facebook-và-tiktok)

**Diễn tập độc lập.** Trong một workspace thử riêng, `demo --brief … --companion …` đi hết nhánh mô phỏng có biên nhận, kể cả khi chưa có người duyệt. `week --campaign qtc-time-split --start 2026-11-30` lập kế hoạch tuần. `report --campaign qtc-time-split` tạo lại dashboard từ sổ. Brief mẫu lưu nguyên quy ước tại lúc tiếp nhận. Lệnh community-target ghi quyết định mới của chủ chiến dịch vào sổ.

Để nhập một đoạn talking head đã dựng, dùng `adopt-thc --help` với export ID, hash đầy đủ và tệp nội dung theo kênh. Chạy lại cùng đầu vào sẽ nhận cùng version. Khi QTC chạy trên máy khác, đổi đường dẫn companion thành checkout tại máy đó.

#### Dùng kết quả một bài để chuẩn bị thử CTA trong THC

Từ checkout có `calendar-learning`, cung cấp hồ sơ `calendar-evidence`, báo cáo `calendar-metrics` và key của bài tham chiếu. Tệp thiết kế gồm `hypothesis`, `control_cta`, `challenger_cta`, `window_hours` và `min_views`. Đặt `min_views` là `null` nếu ngưỡng chưa chốt.

```powershell
.\AutoMarketing.cmd --workspace $evidenceDir calendar-learning --evidence $publicationEvidence --counters $counterReport --key 'QTC-TT-04/tiktok' --design $ctaDesign
```

Lệnh đối chiếu SHA của báo cáo, mã bài, MP4 theo lịch và bản liên kết trong THC. Đọc `thc_request` để lên hai phương án CTA của tập tiếp theo, cùng phần thân, mở đầu, style và bản phối. Các bài trỏ tới cùng MP4 được liệt kê riêng. `BASELINE_ONLY` ghi số đo theo lần quan sát và để kết quả tham gia cộng đồng ở `null`. Khi chốt tập, ưu đãi thật, lời CTA, tài khoản, kỳ đo và ngưỡng lượt xem, dùng các thông tin đó để chuẩn bị hai bản thử. Hồ sơ lịch sử nằm ngoài sổ đo A/B hiện hành.

Nếu đường dẫn bản phối trong lịch đã mất, thêm `--archived-mp4 $archivedMix` với file đã lưu trong Bản bàn giao. SHA-256 phải khớp bản phối ghi trong hồ sơ. Đề xuất ghi đường dẫn bản lưu và trạng thái đường dẫn cũ, đồng thời giữ liên kết đến file trước phối trong THC. Cùng đầu vào cho cùng mã đề xuất. Số liệu giữ nguyên mốc quan sát ban đầu.

Sau khi dựng A và B, dùng `calendar-cta-check` trên MP4 dọc 1080 × 1920, H.264 30 fps và AAC 48 kHz. Tạo JSON gồm `proposal_id`, `cta_start_frame` (khung đầu tiên của CTA, đếm từ 0 trong MP4) và `arms` với hai mục `A`, `B`. Mỗi mục ghi `mp4`, `mp4_sha256`, `srt`, `srt_sha256` và `cta_line`. Đường dẫn tương đối tính từ thư mục chứa JSON. Nếu có bìa hoặc hook ở đầu, tính cả phần đó vào mốc MP4. Cắt cue SRT tại ranh giới CTA nếu nó đi qua mốc.

```powershell
.\AutoMarketing.cmd --workspace $evidenceDir calendar-cta-check --proposal $ctaProposal --pair $renderedPair
```

Lệnh kiểm tra nhịp phát, so sánh khung hình, mẫu âm thanh sau giải mã và cue SRT trước CTA, rồi ghi báo cáo theo SHA của từng bản. Nếu hai bản khác ở phần thân, đối chiếu mục `checks` và dùng chung đoạn thân đã dựng trước khi xuất lại. Mã thoát 2 báo cần sửa hoặc đầu vào không hợp lệ. Hai bản đạt kiểm tra trả `NEEDS_REVIEW`. Nghe lại lời CTA và kiểm phụ đề hiển thị trên đúng MP4 ở 1× trước khi dùng.

Để tạo cặp từ cùng một MP4, dùng `calendar-cta-render`. JSON đầu vào chứa `proposal_id`, `cta_start_frame`, `body` và `endings`. `body` ghi bốn trường MP4, SRT và SHA như trên. `endings.A` và `endings.B` ghi bốn trường đó cùng `cta_line`. Chọn điểm cắt giữa hai câu và cung cấp hai clip CTA cùng thời lượng, có SRT bắt đầu theo đồng hồ của từng clip. Cả ba MP4 dùng định dạng dọc như bước kiểm cặp.

```powershell
.\AutoMarketing.cmd --workspace $evidenceDir calendar-cta-render --proposal $ctaProposal --inputs $clipInputs
```

Lệnh ghép cùng phần thân vào hai bản, giữ khung đầu clip kết trong bốn frame với một khoảng lặng tại mối nối, rồi dịch phụ đề của CTA theo đúng mốc. Kết quả gồm hai MP4, hai SRT, `pair.json` để chạy kiểm lại và `render.json` có SHA của từng bản. Các bản chờ xem và nghe được lưu cùng nhau sau khi cả hai qua bước kỹ thuật. Gửi lại JSON và tệp nguồn cũ sẽ dùng lại cặp đã lưu qua đối chiếu SHA. Dùng clip kết đã có chữ và bản phối theo ý đồ dựng. SRT được bàn giao thành tệp riêng.

Khi đã chọn chiến dịch, nhóm đo và tài khoản nằm trong brief, đăng ký hai bản bằng `experiment-thc`. Chốt ngưỡng lượt xem mỗi bản trước khi đăng. Lệnh giữ kỳ đo của đề xuất và lưu tài khoản lịch sử để tham khảo. Cả hai bản của phép thử mới dùng tài khoản chỉ định trong lệnh.

```powershell
.\AutoMarketing.cmd --workspace $campaignDir experiment-thc --campaign $campaign --proposal $ctaProposal --pair $renderedPair --destination $account --cohort $cohort --min-views $minViews
```

Mở báo cáo thử nghiệm để lấy `arms.A` hoặc `arms.B`. Mỗi nhánh ghi `release`, `mp4`, `sha256` và `manifest_sha`. Xem và nghe đúng bản ở 1× rồi dùng `review` với mã phiên bản và hai SHA của nhánh đó. Chọn `CHANGES_REQUESTED` nếu còn lỗi và ghi mốc trong `--note`. Duyệt một nhánh chỉ cập nhật nhánh đó. AutoCheck và cổng AutoPost kiểm phiếu hiện hành, gói nội dung và quyền của từng bản. Cập nhật cổng trong checkout AutoPost dùng cho thử nghiệm trước khi bàn giao.

### Ghi quyền sử dụng sau khi có MP4

Sau khi AutoVideo hoặc THC trả mã phiên bản và SHA-256, ghi chứng từ của hình, âm thanh và các tài sản trong đúng MP4. Ví dụ file `rights.json`:

```json
{
  "sha256": "<64 ký tự SHA-256 từ bản xuất>",
  "basis": "licensed",
  "destinations": ["youtube:QuanTechCap"],
  "operator": "<người đối chiếu quyền>",
  "evidence": "<mã và nơi lưu hồ sơ cấp quyền>",
  "until": "2027-02-23"
}
```

```powershell
.\AutoMarketing.cmd --workspace $state rights-import --campaign $campaign --version $version --file rights.json
.\AutoMarketing.cmd --workspace $state workflow --campaign $campaign --version $version --companion $companion
```

Dùng `owned` cho nội dung có quyền sở hữu. Có thể bỏ `until` khi hồ sơ không giới hạn ngày. Lệnh ghi chứng từ rồi chạy lại AutoCheck. Mỗi kênh vẫn cần đạt kiểm nội dung, kỹ thuật và điều kiện bàn giao. Phiếu quyền dùng chung cho các bản trong cùng chiến dịch có cùng SHA, kể cả khi tạo phiên bản sửa riêng caption. Khi sửa hồ sơ, dùng thêm `--replaces <mã receipt hiện hành>`. Khi thu hồi, đặt `basis` thành `revoked`, để `destinations` là danh sách rỗng và bỏ `until`. Lịch đã cài AutoCheck v3 sẽ đối chiếu quyền hiện hành trước khi đăng.

### Ghi quyền gửi bài lên nền tảng

`bind-autopost` có thể liên kết lịch mới sau khi chiến dịch đã có bản nháp cục bộ. Xem trước bằng cách chạy lệnh với `--calendar` và chưa thêm `--apply`. `draft_versions_to_recheck` trả các phiên bản cần chạy lại `workflow` sau khi liên kết. AMOS giữ lịch nháp để đối chiếu. Handoff mới dùng lại đúng mã bản dựng và tài khoản, qua AutoCheck trước khi ghi vào lịch vận hành. Nếu phát hiện bản đã hẹn, có lịch sử gửi hoặc hồ sơ không khớp, bước liên kết yêu cầu đối chiếu trước.

Gate v7 dùng hai phiếu trên cùng gói và cùng kết quả AutoCheck. Chuẩn bị bản và chạy AutoCheck trước, rồi đóng băng riêng cho tài khoản và giờ dự kiến.

```powershell
$review = .\AutoMarketing.cmd --workspace $state publication-freeze --campaign $campaign --version $version --destination 'facebook_page:QuanTechCap' --when $publishAt | ConvertFrom-Json
# Giao request_path cho phiên AutoTest độc lập. Lưu JSON quan sát của phiên đó rồi nhập.
.\AutoMarketing.cmd --workspace $state autotest-review --campaign $campaign --file observations.json
```

Phiên AutoTest đọc `snapshot`, `review_instructions` và `required_coverage`. Sao y `payload_hash` và `technical_fingerprint` của request vào JSON phản hồi, kèm `reviewer_type` bằng `agent`, `reviewer`, `run_id`, `model`, `rubric_version`, `prompt_sha256`, `observations` và `findings`. Mỗi mục quan sát gồm `result`, `evidence` và `sha256` của artifact yêu cầu. Mục video và audio thêm `intervals` là danh sách cặp giây trên MP4. Finding lưu `area`, `severity`, `location`, `evidence` và `fix`. Video thiếu phạm vi audio hoặc hình đủ dài giữ `INCONCLUSIVE`. Phiếu agent ghi riêng với review người dùng.

Nếu bằng chứng AutoCheck đổi, chạy lại `publication-freeze` rồi giao `request_path` mới cho AutoTest. Mỗi cặp payload và lần kiểm có đường dẫn riêng. Cùng caption, MP4 và giờ đăng có thể giữ nguyên payload hash. Phiếu duyệt vẫn cần đúng fingerprint của lần kiểm và phải được ghi sau lần đóng băng hiện hành. Khi nâng từ gate cũ, phiếu thiếu fingerprint vẫn đọc được trong lịch sử. Để gửi bài mới, dùng phiếu mới và cấp quyền theo phiếu đó.

Sau khi chủ chiến dịch cấp quyền, dùng `publish-grant` trên workspace đã liên kết lịch và checkout AutoPost đã lên gate v7. Gắn payload hash từ `publication-freeze` vào đúng tài khoản.

```json
{
  "id": "approved-week",
  "action": "organic_publish",
  "spend_vnd": 0,
  "from": "2026-11-30T08:00:00+07:00",
  "until": "2026-12-07T08:00:00+07:00",
  "operator": "<người có quyền duyệt đăng>",
  "evidence": "<tham chiếu quyết định>",
  "releases": {"<mã phiên bản>": ["facebook_page:QuanTechCap"]},
  "packages": {"<mã phiên bản>": {"facebook_page:QuanTechCap": "<payload_hash>"}}
}
```

```powershell
.\AutoMarketing.cmd --workspace $state publish-grant --campaign $campaign --file grant.json --companion $companion
.\AutoMarketing.cmd --workspace $state publish-revoke --campaign $campaign --id approved-week
```

AutoPost v5 kiểm quyền ở bước chuyển sang gửi lên nền tảng. Mốc gửi phải trong khung được cấp. Giờ lên bài phải khớp chính xác snapshot. Thay caption, media, tài khoản hay giờ tạo gói mới. Thay phiếu kỹ thuật, có finding nghiêm trọng mới hoặc đổi mã bộ duyệt cũng chặn quyền cũ. Thu hồi chặn lượt gửi tiếp. Bài đã được nền tảng tiếp nhận phải đối chiếu riêng trên lịch và nền tảng.

Triển khai v5 trên bản sao trước. Sao lưu SQLite bằng API backup của SQLite, lịch JSON và bản cài bridge trước khi đổi. Dùng trình cài đi kèm và chạy `doctor`. Nháp lịch cũ vẫn đọc được. Khi chuyển lịch vận hành, bảo đảm không còn publisher v4 giữ quyền gửi cho cùng lịch, rồi cấp lại quyền cho các gói đã qua hai phiếu. Khi rollback trong sự cố, ngừng worker gửi và đối chiếu các đích đang xử lý trước khi khôi phục bản cài; giữ lịch sử báo cáo và thu hồi quyền ngoài nếu có.

### Cập nhật cầu nối AutoPost

Chạy từ thư mục cài cuối cùng. `companion-rollout` tính cả SHA-256 của cấu hình chỉ đến bộ kiểm trong bản cài này. Thử trên bản sao trước. Trước khi cập nhật checkout vận hành, dừng worker gửi, đối chiếu các đích đang xử lý và sao lưu lịch cùng sổ bằng API backup SQLite.

```powershell
$plan = .\AutoMarketing.cmd --workspace $state companion-rollout --companion $companion | ConvertFrom-Json
$plan.changes
.\AutoMarketing.cmd --workspace $state companion-rollout --companion $companion --apply-plan $plan.plan_sha256
.\AutoMarketing.cmd --workspace $state doctor --companion $companion
```

Trước lượt ghi đầu tiên, lệnh lưu bản gốc và bản cần cài theo đúng mã kế hoạch trong `companion-rollouts` của workspace. Nếu bị ngắt, chạy lại `--apply-plan` với cùng mã. Lượt chạy tiếp chỉ ghi những tệp còn ở bản gốc. Khi cần khôi phục, dùng lệnh sau với đúng workspace và checkout đã cài.

```powershell
.\AutoMarketing.cmd --workspace $state companion-rollout --companion $companion --restore-plan $plan.plan_sha256
```

Lệnh khôi phục dừng nếu có tệp được sửa ngoài kế hoạch. Lịch, sổ chiến dịch và trạng thái worker được quản lý riêng. Chạy lại `pilot-check` trên đúng gói và tài khoản trước khi bật luồng gửi. Nếu đảo bản cài trong sự cố, đối chiếu lại các lượt đã gửi và thu hồi quyền đang cấp khi cần.

## Đồng bộ workspace video

### Kiểm đầu vào của suất quay

Từ checkout có `presenter-preflight`, dùng mã suất để xem bước đang chờ ngay cả khi chưa có bản xuất. Lệnh đọc kịch bản, preset đã ghim, bản quay đã nhận và biên nhận THC. Có thể chỉ định lịch để đối chiếu tài khoản theo đúng tên đã đăng ký.

```powershell
.\AutoMarketing.cmd --workspace $state presenter-preflight --campaign $campaign --slot $slot --calendar $calendar
```

`read_aloud` trỏ tới lời đọc đã đối chiếu với SHA-256 của kịch bản. Nếu phiếu quay thiếu hoặc sai, chạy `presenter-brief` để tạo lại. Sau khi duyệt lời, nhận bản quay bằng `presenter-receive`. Tệp đã nhận được đối chiếu theo SHA-256 trước khi báo sẵn sàng dựng. Khi có bản sửa cục bộ, dùng `draft` để mở đúng MP4. Khi đã có `master`, dùng mã phiên bản cho bước AutoCheck hoặc `pilot-check` theo đích. Trường `saved_autocheck` là lần kiểm đã lưu, còn `pilot-check` kiểm lại bản hiện hành trước khi gửi.

Trong `routes`, `assigned` là đích đã ghim với suất, `allocated` đánh dấu tài khoản TikTok trong kế hoạch và `status` phản ánh cấu hình đọc từ lịch. Tài khoản được liệt kê ở đây để đối chiếu. Chọn đích và cấp quyền gửi là hai thao tác riêng.

### Xem hình trước khi nhận recording

Với suất đã giao cho người quay, có thể mở bản xem thử có nhãn “CHỜ BẢN QUAY” để kiểm nhịp và hình minh họa. Nó được gắn với đúng SHA của kịch bản và xuất dưới dạng MP4 dọc.

Trong trang từ `report --week`, tìm suất ở **Kịch bản cho người quay** và bấm **Xem video nháp**. Mở **Chờ duyệt kịch bản** để lấy mã suất và SHA-256 khớp với **Lời đọc (.txt)**. Sau khi duyệt, tạo lại trang tuần để thấy bước nộp recording.

```powershell
.\AutoMarketing.cmd --workspace $state presenter-preview --campaign $campaign --slot $slot --visual-plan $visual
```

`--visual-plan` là tệp JSON tùy chọn, dùng ID của cảnh làm khóa. Mỗi cảnh có 1–8 `labels` và số `roles` tương ứng. Các vai trò là `train`, `gap`, `test` và `other`. Suất quay vẫn theo trình tự duyệt kịch bản, nhận recording và nhập bản xuất THC. Chỉ bản dựng từ recording đi vào bước bàn giao của suất quay.

Để chuẩn bị thẻ minh họa dùng trong bản dựng từ recording, giữ các mục timeline, sơ đồ hoặc biểu đồ trong tệp kế hoạch. Lệnh dựng PNG dọc và trả `catalog` với SHA của từng ảnh, mã suất, SHA kịch bản và ID cảnh.

```powershell
.\AutoMarketing.cmd --workspace $state presenter-visual-pack --campaign $campaign --slot $slot --script-sha256 $scriptSha --visual-plan $chartScenes --bind
.\AutoMarketing.cmd --workspace $state presenter-edit --campaign $campaign --slot $slot --srt $captions
```

Lệnh thứ hai dùng preset và bộ thẻ đã gắn cho phiên bản kịch bản của suất. Dùng `--preset` nếu suất chưa có preset. Tạo catalog mà chưa chọn làm mặc định bằng cách bỏ `--bind`. Khi truyền `--components`, THC dùng đúng catalog được chỉ định. Trang tuần và phiếu quay mở catalog đang được chọn, còn `presenter-preflight` trả trạng thái nếu ảnh hoặc catalog đã thay đổi.

Nếu đã nhận bản quay và preflight trả `EDIT_INPUTS_NEED_ATTENTION`, mở `edit_input_issues` để lấy đường dẫn và SHA-256 dự kiến. Khi mất bản sao preset, chạy lại `presenter-preset` với cùng style ID, phiên bản và SHA. Khi mất PNG và catalog vẫn đúng, chạy lại `presenter-visual-pack` với cùng kế hoạch và `--bind`. AMOS chỉ đưa ảnh dựng lại vào pack khi SHA khớp. Nếu catalog hoặc tệp đang có bị đổi, khôi phục từ bản sao khớp SHA hoặc chỉ định đầu vào thay thế bằng `--preset` hay `--components`.

THC chèn thẻ tối đa bốn giây ở đầu câu đúng mốc SRT, giữ giọng nói và phụ đề. Cảnh mở đầu và cảnh cần clip chứng minh có luồng riêng. Khi sửa kịch bản, chuẩn bị và gắn catalog theo SHA mới. Khi thêm đầu vào bằng `week-bind-thc-inputs --slot ...`, batch ghi lại catalog đã chọn cùng SHA các thành phần. Chạy tiếp batch dùng đúng đầu vào đã ghi. Với manifest nhiều suất, chỉ định đường dẫn catalog ở trường `components` của từng suất cần dùng.

### Gửi recording của suất quay sang THC

Mở đúng tuần của suất quay ngay cả khi tổng quan đang hiển thị tuần mới hơn.

```powershell
.\AutoMarketing.cmd --workspace $state report --campaign $campaign --week $week
.\AutoMarketing.cmd --workspace $state presenter-brief --campaign $campaign --slot $slot
```

Mở tệp `dashboard` từ lệnh đầu. Liên kết **Lời đọc (.txt)** và trường `read_aloud` từ lệnh thứ hai trỏ đến cùng lời đã sắp xếp theo thứ tự THC dùng để căn phụ đề. Phiếu `presenter_sheet` hiển thị SHA-256 của kịch bản và hướng dẫn quay demo bên cạnh lời. Chỉ đọc nội dung trong tệp TXT khi quay.

Trước khi THC nhận bản quay, có thể sửa lời trong cùng suất. Tạo tệp JSON với `opening` để sửa câu mở đầu, `scenes` để sửa lời theo ID cảnh hoặc dùng cả hai.

```json
{
  "opening": "Tại sao phần luyện dừng lại trước khi đến lượt kiểm?",
  "scenes": {"first": "Phần luyện kết thúc trước khi chuyển sang phần kiểm."}
}
```

```powershell
.\AutoMarketing.cmd --workspace $state presenter-revise-script --campaign $campaign --slot $slot --script-sha256 $oldScriptSha --changes $changesJson --operator $reviewer --reason 'Rút gọn lời đọc'
```

Mở TXT mới, duyệt theo SHA-256 mới rồi tiếp tục cùng mã batch. Lịch sử giữ quyết định cũ và bản xem thử cũ. Trang tuần chỉ gắn preview đã dựng cho đúng SHA kịch bản. Chạy `presenter-preview` lại khi cần xem thiết kế hình theo lời mới. Nếu đã nhận recording và cần đổi lời trong kịch bản, tạo suất mới để lưu lịch sử bản quay hiện có.

Nếu style đã lưu trong Library của THC, chuẩn bị đúng phiên bản cho suất trước khi quay. Dùng ID, số phiên bản và SHA của bản đã lưu.

```powershell
.\AutoMarketing.cmd --workspace $state presenter-preset --campaign $campaign --slot $slot --style-workspace $thcLibrary --style-id $styleId --style-version $styleVersion --style-sha256 $styleSha
```

Lệnh sao chép thiết lập dựng và các trường đã khóa, rồi trả đường dẫn `preset` cùng `preset_sha256`. Trang tuần và `presenter-brief` hiển thị bản đã chuẩn bị. Tham chiếu media, lịch sử duyệt và quyền xuất vẫn ở hồ sơ gốc. Dùng đường dẫn `preset` cho trường cùng tên trong manifest của batch.

Sau khi duyệt kịch bản và nhận recording, so một tệp SRT theo thời gian của recording gốc với lời đã duyệt. Mỗi cue phải nằm trong một phân cảnh của kịch bản. Chuẩn bị đúng tệp preset đã chọn cho người dẫn.

```powershell
$argsEdit = @('--workspace', $state, 'presenter-edit', '--campaign', $campaign, '--slot', $slot, '--srt', $srt, '--preset', $preset)
.\AutoMarketing.cmd @argsEdit --prepare-only
.\AutoMarketing.cmd @argsEdit
```

`--prepare-only` kiểm nguồn và lưu kế hoạch. Lệnh thứ hai dựng qua THC và trả đường dẫn `mp4`, `qc` và `workspace`. Workspace THC riêng nằm trong `edits/<job_id>/thc` dưới workspace chiến dịch. Trong lệnh `presenter-edit`, có thể bỏ cặp `--preset $preset` để dùng tệp đã chuẩn bị cho suất. Nếu suất quay có tài khoản nhận bản bàn giao, AMOS nhập nguyên byte MP4 để tạo bản nháp trong sổ chiến dịch. Thiếu tài khoản thì vẫn nhận bản xem trước và giữ trạng thái `REVIEWABLE_NO_DESTINATION`.

Khi bản xuất THC đã hoàn tất và bàn giao bị ngắt, gửi lại cùng lệnh để tiếp tục với cùng job, cùng export và cùng SHA. Dùng workspace có đường dẫn ngắn trên Windows. Route này dùng các nguồn được khai báo cho job. Phụ đề đúng với kịch bản chỉ xác nhận phần chữ. Cần kiểm đúng MP4 ở 1× để xác nhận người dẫn đọc khớp, demo đủ bằng chứng và âm thanh đạt. Trạng thái `NEEDS_REVIEW` và AutoCheck giữ nguyên quyền duyệt của từng bước.

#### Căn phụ đề từ bản quay bằng Whisper

Sau khi duyệt kịch bản và nhận bản quay, chọn workspace đã cài Whisper cục bộ. Dùng `--asr-workspace` trong `presenter-edit` để chạy nhận dạng rồi dựng. Dùng `presenter-transcribe` khi chỉ cần kiểm lời và lấy SRT.

```powershell
.\AutoMarketing.cmd --workspace $state presenter-transcribe --campaign $campaign --slot $slot --asr-workspace $asrWorkspace
.\AutoMarketing.cmd --workspace $state presenter-edit --campaign $campaign --slot $slot --asr-workspace $asrWorkspace --preset $preset
```

`TRANSCRIPT_READY` trả đường dẫn `captions` và biên nhận gắn với SHA của kịch bản, bản quay và SRT. Nếu nhận dạng lệch lời hoặc thời gian giữa các cảnh chưa rõ, lệnh trả `NEEDS_TRANSCRIPT_REVIEW`. Mở `review_page` và bấm một mốc để đưa bản quay đang duyệt đến đúng giây. Xem câu dự kiến và câu Whisper nhận bên cạnh player. Tải một bản sao SRT nháp để sửa và tách cue theo từng cảnh. Tệp gốc tại `review_srt` thuộc biên nhận. Sau khi kiểm lại, dùng SRT đã sửa với `--srt`. Nếu lời thực tế thay đổi ý, cập nhật qua bước duyệt kịch bản.

Chạy lệnh dưới đây để mở lại trang từ biên nhận hiện có. Dùng thêm --evidence-sha256 cùng mã đầy đủ để mở một lượt kiểm cũ của cùng bản quay và kịch bản. Lệnh kiểm SHA của bản quay, kịch bản, biên nhận và SRT nháp khi tạo trang.

    .\AutoMarketing.cmd --workspace $state presenter-transcript-review --campaign $campaign --slot $slot

Nộp bản sao SRT đã sửa cùng mã `evidence_sha256` của trang nghe để nối lần sửa với job dựng.

```powershell
.\AutoMarketing.cmd --workspace $state presenter-edit --campaign $campaign --slot $slot --srt $correctedSrt --from-transcript-review $evidenceSha --preset $preset
```

THC kiểm chữ và mốc theo kịch bản đã duyệt rồi ghi SHA của SRT sửa cùng mã job vào sổ chiến dịch. Dùng cùng SRT, take và preset sẽ dùng lại job và MP4 đã có. Khi đổi take, nghe và căn lại SRT trên bản quay mới rồi lấy biên nhận tương ứng. MP4 mới nhận trạng thái `NEEDS_REVIEW`.

Khi bản quay và bộ nhận dạng giữ nguyên, lần chạy lại có thể dùng cache. Duyệt hình và nghe trên đúng MP4 sau dựng vẫn là bước riêng. Bản xuất mới ở `NEEDS_REVIEW`.

#### Thay bản quay của một suất

Khi người dẫn quay lại cùng kịch bản, lấy `recording.sha256` hiện hành bằng `presenter-brief`. Ghi lý do thay take và tham chiếu quyền biên tập bản quay mới.

```powershell
.\AutoMarketing.cmd --workspace $state presenter-receive --campaign $campaign --slot $slot --script-sha256 $scriptSha --recording $newRecording --rights-ref $editPermission --replace-sha256 $currentRecordingSha --reason 'Quay lại đoạn đọc nhầm'
```

Chạy lại `presenter-edit` với SRT đã căn theo take mới. Job cũ hiện `SUPERSEDED`. MP4 và lịch sử duyệt cũ vẫn tra được theo phiên bản. Khi duyệt tiếp, chọn SHA của MP4 mới và kiểm lại hình, lời, phụ đề và các chứng từ cần cho đích đăng. Nếu bản cũ đã được nhận ở nền tảng, mở chính dòng lịch đó để đối chiếu trạng thái.

#### Bổ sung clip demo và B-roll vào suất quay

Thêm `--components $catalog` vào lệnh `presenter-edit`. Catalog JSON dùng đường dẫn tương đối theo vị trí file catalog. Mỗi mục có `id`, `role`, `file`, `source_sha256`, `rights.output` và `permission_evidence` nếu được dùng trong bản dựng. Các vai trò là `screen_recording`, `broll`, `image`, `logo` và `music`. Thẻ `tags` giúp THC chọn cảnh minh họa theo lời nói.

Với `screen_recording`, ghi `episodes: ["<mã suất quay>"]`, hành động trong `demonstrates` và các mốc `anchors.target`, `anchors.contact`, `anchors.result` tính theo giây của clip demo. Ghi thêm `target_roi`, `result_roi` và `contact_point` theo pixel của clip, cùng `offset` nếu cần bỏ đoạn đầu. Ví dụ, khi lời dẫn nói “bấm Lưu thay đổi”, dùng `demonstrates: "save"` và chừa đủ thời gian đọc kết quả trong cùng cảnh.

THC ghi các nguồn thực dùng vào `selected_components` và cảnh còn thiếu vào `pickups`. Bản dựng giữ `NEEDS_REVIEW`. Khi bổ sung nguồn hoặc sửa mốc demo, lệnh tạo job mới theo catalog mới. Gửi lại cùng nội dung catalog và cùng media trả lại đúng job đã có.

#### Sửa đúng một cảnh đang chờ demo

Mở đúng phiên bản AMOS có lỗi. Lệnh sau trả về yêu cầu quay bổ sung của team AutoVideo theo từng cảnh.

```powershell
.\AutoMarketing.cmd --workspace $state feedback --campaign $campaign --version $previousVersion --team AutoVideo
```

Trong mục `scene.pickup`, `master_ranges` là các khoảng cần xem trên MP4 đã xuất. Một cảnh đi qua đoạn cắt có thể có nhiều khoảng. `thc_repair` chứa revision và mẫu JSON `patch` gắn với mã cảnh, mã export và SHA của bản đó. Lưu mẫu JSON thành `$demoPatch` sau khi thêm `demo.component` theo cấu trúc `screen_recording` ở trên. Dùng đường dẫn tuyệt đối và đúng mã suất trong `episodes`. Lấy `run_id` của tập từ kết quả `presenter-edit` hoặc trạng thái job. Với bản cũ thiếu `thc_repair`, dùng `thc status --json` để lấy revision, export, SHA và mã `beat` trong `episodes[].decisions` rồi tạo JSON dạng `{"demo":{"export":"…","sha256":"…","beat":"…","component":{…}}}`.

```powershell
thc revise --workspace $thcWorkspace --run $run --episode $slot --revision $revision --patch $demoPatch --request-id $requestId --json
thc resume --workspace $thcWorkspace --run $run --json
.\AutoMarketing.cmd --workspace $state adopt-thc --campaign $campaign --slot $slot --thc-workspace $thcWorkspace --export $newExport --sha256 $newSha
.\AutoMarketing.cmd --workspace $state autocheck --campaign $campaign --version $newVersion
```

`revise` dựng bản xem thử của đúng cảnh và lưu `prepared_round` cùng `reused_rounds`. `resume` lắp lại MP4 cả tập, chạy QC và giữ phiên bản cũ trong lịch sử. Dùng cùng `request-id` khi gửi lại chính yêu cầu đó. Khi dữ liệu sửa thay đổi, dùng mã yêu cầu mới và ghim đúng bản trước khi sửa. Lấy `newExport` và `newSha` từ kết quả `resume`, lấy `newVersion` từ `adopt-thc`. AutoCheck chấm đúng phiên bản mới sau khi bàn giao.

Hộp việc AutoVideo giữ phiếu quay bổ sung cho tới khi AutoCheck đã kiểm bản sửa và cảnh đó hết yêu cầu quay lại. Để tra phiếu gốc, chạy `feedback --version $previousVersion`. Mục đã xử lý hiển thị `RESOLVED` và `resolved_by`. Kiểm bằng chứng thao tác, phụ đề, âm thanh, quyền sử dụng và các điều kiện đăng tiếp tục tính theo từng bản xuất.

#### Kiểm hình của một cảnh demo

```powershell
.\AutoMarketing.cmd --workspace $state presenter-demo-check --campaign $campaign --version $newVersion --scene $scene --thc-workspace $thcWorkspace
.\AutoMarketing.cmd --workspace $state presenter-demo-check --campaign $campaign --version $newVersion --scene $scene --review $reviewJson
```

Lệnh đầu trả đường dẫn clip nguồn, MP4, mốc trên hai video và hồ sơ có bốn cặp ảnh. Mở cả hai video ở 1× để đối chiếu mục tiêu, thao tác, kết quả và khoảng giữ kết quả. Lưu `request_sha256`, `reviewer`, `reviewer_kind` và `observations` vào JSON cho lệnh thứ hai. `observations` có ba mục `control`, `action` và `result`. Mỗi mục có `result` là `VISIBLE` hoặc `FAILED` và `note` mô tả điều quan sát. Mục `result` cần ghi khả năng đọc trong đoạn giữ. Với clip thật dùng `reviewer_kind` là `human` hoặc `agent`. Hồ sơ có nhãn `fixture` chỉ dành cho chiến dịch thử.

Lệnh thứ hai lưu quan sát, ghim với cảnh và SHA của bản đang kiểm, rồi chạy AutoCheck. Kết quả `PASS` trong `demo_review` áp dụng cho hình của cảnh này. `autocheck.decision` cho biết kết quả cả bản. Tạo hồ sơ mới khi MP4 thay đổi.

Các cảnh cần demo được xác định từ kịch bản đã duyệt. Một câu như “Lưu thay đổi rồi xem kết quả” vẫn cần đối chiếu nếu kịch bản đánh dấu demo. AutoCheck ghi mã cảnh và mốc phụ đề của cảnh đó trên MP4. Khi phụ đề gộp lời của hai cảnh vào một cue và AutoCheck báo `UNMAPPED`, tách cue theo cảnh trước khi nộp hồ sơ. Hai cảnh có cùng lời thoại dùng hai hồ sơ riêng.

Trong báo cáo chiến dịch, mở **Bản dựng** rồi chọn mốc trên phiếu để đưa trình phát của bản đó đến đầu đoạn. MP4 dừng tại mốc để bạn xem lại. Khi đã có hồ sơ kiểm hình, mở hàng của cảnh để xem ảnh nguồn và ảnh trên MP4 theo từng mốc. Báo cáo đọc từ sổ chiến dịch và biên nhận của phiên bản.

#### Chạy dựng THC ở nền và tiếp tục sau gián đoạn

```powershell
$submitted = .\AutoMarketing.cmd @argsEdit --background | ConvertFrom-Json
.\AutoMarketing.cmd --workspace $state presenter-status --campaign $campaign --job $submitted.job_id
```

Khi lệnh trả `QUEUED` hoặc `RUNNING`, worker tiếp tục xử lý trong tiến trình riêng. Mở terminal khác để xem trạng thái bằng đúng mã job. Nếu kết quả là `COMPLETED`, mở `result.mp4` và `result.qc`. Mục `result.status` cho biết bản dựng còn cần xem lại.

Gửi lại cùng lệnh nền để nối job `INTERRUPTED` hoặc thử lại job `FAILED` sau khi xử lý nguyên nhân. Khi đã chốt cảnh, THC lưu revision, các lựa chọn cảnh và mã lần xuất. Nếu ngắt khi đang encode, thử lại từ đầu bước encode của revision đó. Nếu MP4 đã được ghi nhận và chỉ thiếu bản sao hoặc biên nhận, THC kiểm hash rồi dùng lại MP4. Thay recording, SRT hoặc preset làm thay đổi yêu cầu. Nếu job chưa được nhận sau khung khởi động, trạng thái vẫn là `QUEUED` kèm `dispatch_overdue`.

Nếu đã đóng terminal và chưa nhớ mã job, dùng `presenter-preflight` với mã suất. `edit_jobs` chỉ hiện job còn việc của đúng kịch bản và bản quay. Khi chỉ có một job đang chạy hoặc chờ worker, `next_job_id` chỉ rõ job cần theo dõi bằng `presenter-status`. Khi job dừng giữa chừng, dùng mã đó để tiếp tục bằng snapshot đã lưu trong job.

```powershell
.\AutoMarketing.cmd --workspace $state presenter-preflight --campaign $campaign --slot $slot
.\AutoMarketing.cmd --workspace $state presenter-resume --campaign $campaign --job $jobId
```

`presenter-resume` dùng SRT, preset và kế hoạch đã lưu trong job. Bản quay và tư liệu tham chiếu vẫn cần khớp SHA của lượt dựng. Nếu đã nhận take mới, dùng `presenter-edit` cho take mới. Khi thấy `FAILED`, mở lỗi bằng `presenter-status` và xử lý nguyên nhân trước khi tiếp tục.

#### Kiểm lời nói, phụ đề và mỗi đích đăng

Sau khi THC bàn giao bản dựng, dùng `week-produce` để ghim nội dung theo kênh. Dùng `presenter-audio-check` để kiểm âm thanh của bản xuất bằng model Whisper đã cài.

```powershell
.\AutoMarketing.cmd --workspace $state week-produce --campaign $campaign --slot $slot --companion $companion
.\AutoMarketing.cmd --workspace $state presenter-audio-check --campaign $campaign --version $version --asr-workspace $cutroomWorkspace
```

AutoCheck so dãy chữ trong SRT xuất với kịch bản đã duyệt, kể cả khi một câu được chia thành nhiều cue. Kiểm Whisper lấy tiếng từ MP4 cuối, không có gợi ý kịch bản. Biên nhận lưu SHA của MP4, SRT, kịch bản và kết quả nhận dạng. Nếu cùng MP4 được dùng với bản chữ đăng mới, cùng kịch bản và SRT vẫn dùng được bằng chứng này. Khi một trong ba thay đổi, cần kiểm lại.

`MATCH` xác nhận phần chữ được nhận dạng khớp thứ tự đã duyệt. THC so các dạng tỷ lệ tương đương như `4%` và ‘bốn phần trăm’, giữ dấu, giá trị, đơn vị và các từ xung quanh. Cụm tỷ lệ có thể trải qua nhiều cue liền nhau. Nếu Whisper trả `REWORK` và có mốc khác biệt, dùng phiếu nghe của đúng bản MP4. Với `INCONCLUSIVE`, kiểm nguồn audio và chạy lại nhận dạng trước.

```powershell
.\AutoMarketing.cmd --workspace $state presenter-listen --campaign $campaign --version $version
.\AutoMarketing.cmd --workspace $state presenter-listen --campaign $campaign --version $version --review $completedForm
```

Lệnh đầu trả `master`, kịch bản, từng nhóm lệch và mẫu `form`. Người trực tiếp nghe ở 1× điền tên, các khoảng đã nghe tính theo giây và kết luận từng mốc. Dùng `MATCHES_SCRIPT` khi nghe khớp, `DIFFERS_FROM_SCRIPT` khi xác nhận lời khác và `UNSURE` khi còn nghi ngờ. Điền nhận xét đi cùng kết luận. Để đạt kiểm lời, cần nghe toàn bộ bản xuất và xác nhận cả những mốc Whisper báo lệch. Một đoạn đã xác nhận sai đủ để đưa mốc và nhận xét về đội THC.

Nộp lại cùng phiếu trả cùng biên nhận. Một lần kiểm Whisper mới, một lượt nghe mới hoặc một bản xuất mới cần lấy mẫu hiện hành. Phiếu nghe gắn với bước kiểm lời. AutoTest vẫn kiểm toàn bộ hình và tiếng của gói đăng. AutoPost còn kiểm quyền sử dụng cho đích và quyền đăng theo chiến dịch.

Nếu kết quả có `listening_review`, phản hồi CLI cho biết số cụm lệch và khoảng đầu tiên cần nghe. Mở file ở trường `artifact` để xem tất cả khoảng nghe, phần chữ đối chiếu và cảnh trong kịch bản. Khi ASR bỏ sót chữ, khoảng nghe được ước lượng từ các từ lân cận. Đối chiếu với MP4 và kịch bản trước khi quyết định sửa bản dựng hay xem lại kết quả nhận dạng.

#### Gửi phiếu thu lại lời

Khi phiếu nghe hiện hành xác nhận lời sai, `presenter-pickup` trả các mốc theo thời gian của MP4, đoạn kịch bản cần đối chiếu và nhận xét người nghe. Phiếu dùng cho trường hợp thay cả take tại suất đã duyệt. Cảnh và mốc giúp người dẫn kiểm lại câu vướng trước khi quay. Lấy đường dẫn `request_path` để nhận bản quay mới.

```powershell
.\AutoMarketing.cmd --workspace $state presenter-pickup --campaign $campaign --version $version
.\AutoMarketing.cmd --workspace $state presenter-receive --campaign $campaign --slot $slot --script-sha256 $scriptSha --recording $newRecording --rights-ref $rightsRef --voice-pickup $pickupJson
```

THC kiểm tra lại phiếu trước khi nhận take và lưu mã phiếu trong biên nhận. Nếu bản quay cũ đã được thay hoặc kết quả nghe đã đổi, lấy phiếu hiện hành trước khi tiếp tục. Sau khi nhận take, căn SRT theo take mới, dựng và kiểm lời trên MP4 mới. Phiếu cũ vẫn tra được trong lịch sử của phiên bản gốc.

### Dựng video AMOS rồi đóng terminal

Từ thư mục kit, chọn workspace chiến dịch và lấy mã phiên bản từ kết quả chuẩn bị.

```powershell
$state = '.\output\qtc-local'
$plan = .\AutoMarketing.cmd --workspace $state prepare --brief .\examples\automarketing\qtc-brief.json | ConvertFrom-Json
$version = $plan.version
.\AutoMarketing.cmd --workspace $state render-submit --campaign qtc-time-split --version $version
```

Khi nhận `QUEUED` hoặc `RUNNING`, có thể đóng terminal. Để xem kết quả ở terminal khác, chạy từ cùng thư mục kit với đúng workspace và mã phiên bản đã nhận.

```powershell
.\AutoMarketing.cmd --workspace .\output\qtc-local render-status --campaign qtc-time-split --version v-005a1abf53aa3837
```

`COMPLETED` trả đường dẫn MP4 và SHA-256. Nếu worker báo `INTERRUPTED`, chạy lại `render-submit` với cùng hai mã để dùng tiếp các cảnh đã hoàn tất. Với `FAILED`, đọc trường `error` trước khi thử lại. Luồng này tạo bản dựng cục bộ cho video đồ họa AMOS. Lệnh `workflow` thực hiện bước AutoCheck và bàn giao tiếp theo.

### Đo số thành viên Facebook và Zalo

Trong workspace chiến dịch, chạy hai lệnh sau. Lệnh đầu trả đường dẫn đến mẫu riêng cho từng cộng đồng. Điền mã nhóm, giờ đo có múi giờ, tổng số thành viên và nguồn đối chiếu vào bản sao của mẫu. Dùng số thành viên của nhóm Facebook thay vì số người theo dõi Fanpage. Chỉ lưu số tổng.

```powershell
.\AutoMarketing.cmd --workspace $state community-forms --campaign $campaign
.\AutoMarketing.cmd --workspace $state community-import --campaign $campaign --file $snapshot
```

Dùng thêm `--baseline` khi nguồn ghi nhận số tổng vào ngày đầu kỳ theo giờ của chiến dịch. Có thể bổ sung số này sau. Nếu chỉ có số hôm nay, dashboard vẫn tính được tỷ lệ đạt mục tiêu tổng. Mức tăng ròng chỉ có khi biết cả số đầu kỳ và số gần nhất. Số tổng của nhóm không cho biết bài đăng nào mang về thành viên.

Nhập lại cùng tệp trả cùng mã. Nếu phát hiện sai số ở đúng lần đo, dùng `--replaces ID` với mã lần đo cũ, giữ đúng nhóm, thời điểm và cờ đầu kỳ nếu có. AMOS lưu lịch sử sửa. Trong chiến dịch thử, đặt `kind` thành `fixture` để diễn tập mà không làm thay đổi tiến độ thực.

### Nhập số đo cho hai bản thử nghiệm

Dùng `rehearse` trong workspace thử để diễn tập một bản đã có phiếu AutoCheck. Lệnh chọn các tài khoản đạt cho lần đầu. Thêm `--destination` để chọn một tài khoản cụ thể trong số đó.

```powershell
.\AutoMarketing.cmd --workspace $testState rehearse --campaign $campaign --version $version --batch thc-facebook-test --destination facebook_page:QuanTechCap
```

Dùng lại đúng batch để tiếp tục cùng phiên bản, suất và đích. `PUBLISHED_TEST` là trạng thái của bộ mô phỏng. Số đo do lệnh tạo có nhãn thử và số thành viên chưa biết để trống.

#### Xác nhận bài TikTok và đọc bộ đếm

Với bài đã được AutoPost gửi theo phiếu AMOS, dùng `verify-tiktok` trên đúng mã bản, tài khoản trong chiến dịch và ID video từ đường dẫn bài trong lịch. Cần token Display API trong biến môi trường `AMOS_TIKTOK_READ_TOKEN` với quyền `user.info.basic`, `user.info.profile` và `video.list`. AMOS kiểm tên người dùng của token, phiên gửi đã lưu, link video và caption đầy đủ. Với tài khoản dùng tên hiển thị trong lịch, URL tài khoản cần chỉ tới hồ sơ `/@handle` tương ứng. [TikTok User Info](https://developers.tiktok.com/docs/en/tiktok-api-v2-get-user-info/) · [TikTok Query Videos](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-query/) · [Quyền API](https://developers.tiktok.com/docs/en/tiktok-api-scopes/)

```powershell
.\AutoMarketing.cmd --workspace $state verify-tiktok --campaign $campaign --version $version --destination $account --post-id $postId
```

Biên nhận ghi thời điểm quan sát, ID bài, SHA của MP4 trong lần gửi và những bộ đếm TikTok trả về. Âm thanh và hình của video trên nền tảng cần xem riêng. `latest_platform_counters` trong báo cáo A/B ghi tổng tại lúc đọc. Ô lượt xem trong kỳ thử vẫn để trống đến khi có nguồn tổng hợp đúng kỳ. AMOS giữ một liên kết duy nhất cho ID bài để hai nhánh A/B cần có hai bài riêng.

Dùng mã do `experiment` hoặc `experiment-thc` trả về. Với từng bản A và B, lệnh sau trả mẫu trong trường `form` khi đã đối chiếu được bài đăng và kỳ đo đã kết thúc.

Với thử nghiệm THC chỉ thay CTA, dùng `cta-playback` cho từng nhánh sau khi nhà cung cấp xác nhận bài. Lệnh trả link công khai đã ghim, đường dẫn MP4 THC, lời CTA dự kiến và mốc cần xem. Người hoặc tác nhân được phân công mở đúng link ở 1×, xem hết đoạn cuối, ghi lại lời thực nghe và kết quả đối chiếu hình trong `form`. Mỗi phiếu gắn với lần gửi, bài đăng và bản THC cụ thể.

```powershell
$playback = .\AutoMarketing.cmd --workspace $state cta-playback --campaign $campaign --id $trial --arm A | ConvertFrom-Json
$playback.playback.form | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 .\playback-a.json
.\AutoMarketing.cmd --workspace $state cta-playback --campaign $campaign --id $trial --arm A --review .\playback-a.json
```

Điền `watched_seconds` bằng mốc bắt đầu và kết thúc đã xem. Điền `picture` bằng `MATCH`, `DIFFERS` hoặc `UNSURE`. Khi hình và lời khớp, báo cáo chuyển nhánh sang bước chờ đủ kỳ hoặc nhận số đo. Nếu nghe lời của nhánh kia hoặc hình khác, báo cáo giữ `PUBLIC_MEDIA_MISMATCH` để đối chiếu.

```powershell
$packet = .\AutoMarketing.cmd --workspace $state experiment-metrics --campaign $campaign --id $trial --arm A | ConvertFrom-Json
if (-not $packet.form) { throw $packet.status }
$packet.form | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 .\arm-a.json
.\AutoMarketing.cmd --workspace $state experiment-metrics --campaign $campaign --id $trial --arm A --file .\arm-a.json
```

Trước khi chạy lệnh cuối, điền số đếm và tham chiếu đến báo cáo nguồn tương ứng trong `arm-a.json`. Dùng số lượt xem của đúng bài và số lượt vào cộng đồng có bằng chứng quy về bài đó trong cùng kỳ. Để cả hai trường của chỉ số chưa có dữ liệu là `null`. Dùng `0` khi nguồn ghi nhận đúng số 0. Giữ nguyên phần thông tin bài đăng do AMOS điền.

Nhập lại cùng số và nguồn trả lại các mã cũ. Khi cần sửa, điền `supersedes` bằng mã lần đo cần thay. Nếu tệp có mục sai, AMOS hủy toàn bộ lần nhập đó. Lệnh này nhận dữ liệu tổng hợp đã đối chiếu. Hiện việc lấy số liệu vẫn thực hiện ở nguồn phân tích hoặc hệ thống đo của đội.

Khi dữ liệu đủ để đề xuất thử tiếp, dashboard và `next-experiment.json` ghi một yếu tố cần thử, các điều kiện giữ cố định, bài và kỳ đo của từng bản, cùng mã số liệu dùng để đề xuất. Chọn nhóm đo mới trước khi đăng ký phép thử tiếp theo.

### Mở kết quả từ THC

Dùng `thc workspace show` để xem workspace mặc định. Với những video đã có trong THC, chạy `thc sync-outputs --workspace <workspace-THC> --manifest <biên-bản.csv> --series <tên-series>` để đối chiếu danh sách với SHA-256 của từng asset.

Với MP4 đã hoàn tất ở ngoài THC, kiểm tra đúng file trước khi đưa vào Outputs.

```powershell
thc sync-outputs --workspace $workspace --video $mp4 --sha256 $expectedSha --series "QuanTechCap" --episode 04 --title "Tập 04"
```

Lấy `$expectedSha` từ biên nhận của bản cần bàn giao. Thêm `--apply` để lưu một bản sao nguyên byte và hiện trong **Outputs → Bản bàn giao** với trạng thái **Chờ xem lại**. Chạy lại cùng series, tập và SHA-256 trả về `ALREADY_INDEXED`. Mục **Bản bàn giao** tự làm mới khi tab Outputs ở tiền cảnh. THC lưu bản bàn giao ngoài timeline dựng và giữ nguồn quay riêng.

Để nghe đúng bản AutoPost đã dùng, chọn **Sao chép SHA-256** cạnh **Xem MP4** và so đủ 64 ký tự với mã file trong dòng lịch AutoPost. Sau khi khớp, mở MP4 ở chính dòng bàn giao đó. URL bài đăng xác định bài trên từng nền tảng.

Để chuyển máy, sao lưu cả workspace media và sổ campaign khi tiến trình đã đóng hoặc bằng API backup của SQLite. Biên bản tham chiếu nguồn chỉ hợp lệ khi file tương ứng vẫn truy cập được. [Xử lý lỗi](INCIDENT_RUNBOOK.md)
