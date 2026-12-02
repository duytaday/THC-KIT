# AutoCheck trong AutoMarketing OS

AutoCheck quyết định phiên bản nào có thể giao cho AutoPost ở từng tài khoản. Một video có thể đi tiếp trên hai kênh trong khi caption của kênh thứ ba đang được sửa. Lỗi trong MP4 dùng chung giữ lại tất cả các kênh dùng MP4 đó.

## Kiểm tra bản cài trên Windows

Trên Windows, giải nén bộ THC rồi chạy lệnh sau từ thư mục có `AutoMarketing.cmd`. Dùng `$state` cho thư mục chiến dịch và `$companion` cho checkout AutoContent/AutoPost.

```powershell
.\AutoMarketing.cmd --workspace $state doctor --companion $companion
```

`doctor` chỉ đọc cấu hình và thử mở SQLite trong bộ nhớ bằng Node. Kết quả gồm phiên bản FFmpeg, FFprobe, đường dẫn Python, bộ chấm đang dùng và các tệp tích hợp cần cập nhật. Mã thoát 0 cho biết các mục đã kiểm đều đạt. Mã 2 kèm nguyên nhân hoặc danh sách tệp cần xử lý. Quyền đăng và số liệu tài khoản được kiểm trong workflow riêng.

Khi thử nâng cấp, dùng bản sao AutoPost riêng và trỏ `$companion` đến bản sao đó. Chạy hai lệnh dưới đây để cài bộ kiểm từ đúng bản ZIP và đối chiếu lại. Lịch gần nhất đang vận hành có thể còn các phiếu do bộ kiểm cũ cấp.

```powershell
.\runtime\python.exe -B -X utf8 app/automarketing/install_companion.py $companion
.\AutoMarketing.cmd --workspace $state doctor --companion $companion
```

## Prompt vận hành

> Với mỗi nội dung trong brief, chạy hook kiểm tra của team và lưu sản phẩm cùng kết quả trước khi bàn giao. AutoCheck duyệt phiên bản cuối theo từng tài khoản. Giao cho AutoPost các đích đã đạt. Với phần bị trả, ghi team, cảnh hoặc kênh, nội dung sai, bằng chứng và điều kiện đạt. Cho team tự sửa một số liệu khi xác định được một đáp án từ nguồn gắn với chính câu đó, rồi chấm lại. Lỗi thiếu demo, thiếu quyền hoặc mâu thuẫn nguồn phải có bằng chứng mới. Dùng lại phần đã đạt khi chạy tiếp. Trước khi gửi, AutoPost đối chiếu lại phiếu với tệp, caption, lịch và tài khoản. Đo lỗi lặp lại trên bộ eval, đề xuất thay đổi một skill rồi thử trên các ca giữ riêng. Báo riêng số nội dung đã duyệt, số đích đã vào lịch và số bài nền tảng đã xác nhận.

## Chọn nội dung tuần rồi đưa qua AutoCheck

`week` chia mục tiêu tháng thành các ngày sản xuất. Mỗi video thuộc một tài khoản TikTok trong chỉ tiêu. Một bài viết có thể có bản chữ riêng cho Facebook và Zalo. Mỗi chủ đề được gắn với nguồn, các cách mở bài, lý do phù hợp với mục tiêu hoặc người xem và danh sách tài khoản đã khai báo. Có thể chạy lại cùng tuần hoặc thêm hồ sơ bằng nhiều tham số `--knowledge`. Những mục đã chọn giữ nguyên hồ sơ nguồn khi team sửa cảnh hoặc đổi lời mở đầu để thử A/B.

Ví dụ dưới đây dùng brief diễn tập đi kèm kit. Chạy từ thư mục có `AutoMarketing.cmd`. Đặt `$state` là thư mục lưu chiến dịch và `$companion` là đường dẫn đến AutoContent/AutoPost đã cài hook.

```powershell
.\AutoMarketing.cmd --workspace $state prepare --brief examples/automarketing/qtc-brief.json
$week = .\AutoMarketing.cmd --workspace $state week --campaign qtc-time-split --start 2026-11-30 --knowledge examples/automarketing/qtc-preprocessing.json | ConvertFrom-Json
$week.slots | Where-Object status -eq 'PLANNED' | Format-Table day,format,title,slot
$slot = $week.slots | Where-Object { $_.pack -eq 'qtc-preprocessing' -and $_.format -eq 'video' } | Select-Object -First 1
$cut = .\AutoMarketing.cmd --workspace $state week-produce --campaign qtc-time-split --slot $slot.slot --companion $companion | ConvertFrom-Json
.\AutoMarketing.cmd --workspace $state workflow --campaign qtc-time-split --version $cut.version --companion $companion
.\AutoMarketing.cmd --workspace $state feedback --campaign qtc-time-split --team AutoPost
```

`week-produce` tạo MP4 hoặc bài chữ và chạy các hook trên chính phiên bản đó. `workflow` chuyển các đích đạt vào lịch tương ứng. Giờ phát do lịch AutoPost quản lý. Dashboard liên kết hồ sơ tuần với sản phẩm. `feedback` trả cả lỗi của sản phẩm và việc tồn của tuần đang xem. Nếu chưa khai báo Zalo, team vẫn có thể chuẩn bị bản chữ Zalo và xuất bản chữ Facebook qua tuyến đã kết nối. Nếu video thiếu recording của thao tác và kết quả, AutoDownload nhận yêu cầu bổ sung. Bài chữ độc lập cùng chủ đề có thể tiếp tục.

Trên nhánh phát triển có thể chọn nhiều mục bằng `week-run`. Ví dụ sau sản xuất một video và một bài chữ đã chọn từ lịch trên.

```powershell
$pair = @($week.slots | Where-Object pack -eq 'qtc-preprocessing')
.\AutoMarketing.cmd --workspace $state week-run --campaign qtc-time-split --start 2026-11-30 --slot $pair[0].slot --slot $pair[1].slot --companion $companion
```

Lệnh trả đường dẫn sản phẩm, quyết định theo từng tài khoản, mã lần chạy và đường dẫn báo cáo. Thêm `--stage-drafts` vào cuối lệnh để đưa các đích đạt AutoCheck vào lịch nháp cục bộ. AMOS từ chối chế độ này khi workspace đã gắn lịch vận hành hoặc lịch nháp có cấu hình tự gán giờ. Lịch vận hành và quyền gửi bài tiếp tục dùng luồng AutoPost theo phiên bản.

Nếu bị ngắt, lấy tên tệp JSON mới nhất của **lần chạy bạn muốn tiếp tục** trong `campaigns/<campaign>/weeks/runs`. Phần trước đuôi `.json` là mã lần chạy. Dùng cùng tuần và checkout companion.

```powershell
.\AutoMarketing.cmd --workspace $state week-run --campaign qtc-time-split --start 2026-11-30 --resume $runId --companion $companion
```

#### Dựng các suất talking head trong batch tuần

Thêm `--thc-inputs $inputsJson` khi bắt đầu `week-run`. Mỗi khóa trong `slots` là một suất quay được chọn. Lấy hai mã SHA-256 từ biên nhận nhận bản quay. Chọn `srt` hoặc `asr_workspace` cho mỗi suất, kèm preset. Có thể thêm `components` để chỉ định catalog demo, B-roll và branding. Đường dẫn tương đối tính từ thư mục của manifest.

```json
{
  "schema": 1,
  "slots": {
    "<mã suất quay>": {
      "script_sha256": "<SHA-256 kịch bản đã duyệt>",
      "recording_sha256": "<SHA-256 take đã nhận>",
      "preset": "finance-preset.json",
      "srt": "captions.srt",
      "components": "components.json"
    }
  }
}
```

Batch dùng bản dựng đã nhận của take hiện hành nếu có. Nếu cần dựng, báo cáo từng suất ghi trạng thái, đường dẫn MP4 hoặc trang nghe lại khi Whisper báo lệch. Một suất đang chờ vẫn cho các suất sau chạy tiếp. Khi AutoContent gặp lỗi sau khi dựng, `THC_NEEDS_EDITORIAL` giữ đường dẫn MP4 để tiếp tục sau khi xử lý. `--resume` lấy cấu hình từ lần chạy đã lưu. Khi đổi take hoặc preset, bắt đầu batch mới với đầu vào đã cập nhật. `--stage-drafts` chỉ ghi các đích đạt AutoCheck vào lịch nháp cục bộ.

#### Bổ sung bản quay cho batch đang chờ

Nếu mở batch trước khi có bản quay, duyệt kịch bản và nhận bản quay bằng `presenter-approve` và `presenter-receive`. Với một suất đã có preset trong hồ sơ, chọn suất và tệp phụ đề.

```powershell
.\AutoMarketing.cmd --workspace $state week-bind-thc-inputs --campaign $campaign --start $week --run $runId --slot $slot --srt $srt
.\AutoMarketing.cmd --workspace $state week-run --campaign $campaign --start $week --resume $runId --companion $companion
```

Dùng `--asr-workspace $asrWorkspace` thay cho `--srt` để THC chạy Whisper trên bản quay đã nhận. Có thể chỉ định tệp thiết lập bằng `--preset $preset` hoặc bổ sung danh mục cảnh bằng `--components $catalog`. Khi dùng SRT, lệnh đối chiếu lời và mốc với suất đã duyệt, sau đó lưu một bản sao theo SHA-256. Nếu sửa file SRT bên ngoài hoặc chọn style mới trong Library, lần chạy tiếp vẫn dùng bản đã gắn.

Để gắn nhiều suất trong một lần, dùng `--thc-inputs $inputsJson` theo mẫu trên. Đối chiếu SHA của kịch bản và bản quay từ biên nhận từng suất. Nếu một suất trỏ sai take hoặc kịch bản, cả lần gắn bị từ chối.

`THC_INPUTS_BOUND` xác nhận đầu vào đã được gắn. Gửi lại cùng yêu cầu trả `ALREADY_BOUND`. Dùng `--resume` để dựng suất vừa bổ sung và dùng lại những bản xuất còn hợp lệ.

Khi batch đã có MP4, mở báo cáo đúng tuần và chọn **Xem bản dựng THC**. Trang tuần mở bản đã ghi cho kịch bản và bản quay hiện hành, kèm mã export, SHA-256 và báo cáo kỹ thuật. Suất thiếu đích bàn giao vẫn phát được MP4 ở trạng thái chờ xem. Khi tệp đổi hoặc thiếu, trang tuần yêu cầu đối chiếu lại và chỉ mở bản dựng sau khi xác minh được tệp.

#### Ghi nhận quyết định cho bản dựng cục bộ

Mở MP4 từ trang tuần và lấy mã export cùng toàn bộ SHA-256. Với bản đang chờ xem hoặc cần sửa kỹ thuật trước khi bàn giao, lệnh dưới đây trả mẫu hồ sơ. Người đã xem điền tên và quyết định vào tệp JSON rồi nộp lại cùng cặp mã đó.

```powershell
$reviewArgs = @('--workspace', $state, 'presenter-draft-review', '--campaign', $campaign, '--slot', $slot, '--export', $exportId, '--sha256', $mp4Sha)
.\AutoMarketing.cmd @reviewArgs
.\AutoMarketing.cmd @reviewArgs --review $reviewJson
```

Ví dụ mẫu yêu cầu sửa sau khi xem một cảnh.

```json
{
  "verdict": "REVISE",
  "reviewer": "Tên người xem",
  "note": "00:12 · Đưa caption lên để thấy tên nút."
}
```

Duyệt `READY` dùng cùng các kiểm tra hình, lời, phụ đề và âm thanh của THC, kèm xác nhận xem và nghe toàn bộ đúng bản ở 1×. Quyết định hiển thị lại trên trang tuần và được lưu trong hồ sơ export. Gửi lại cùng nội dung dùng lại quyết định đã lưu. Khi đổi bản quay, suất hiện hành chờ bản dựng và quyết định mới. Lịch sử quyết định vẫn tra được ở bản xuất cũ. Quyền gửi và lịch AutoPost được kiểm qua bước bàn giao.

#### Dựng lại một cảnh demo trước khi bàn giao

Sau khi ghi `REVISE`, lấy `job_id`, mã export và SHA-256 từ bản đang xem. Lấy mã cảnh đang chờ demo từ kế hoạch của cùng job. Chuẩn bị một clip màn hình quay rõ mục tiêu, cú bấm và kết quả. Tệp JSON của component dùng schema `screen_recording` đã có của THC, gồm đường dẫn tuyệt đối, SHA-256 của clip, suất quay, thao tác, các mốc và bằng chứng về quyền dùng clip.

```powershell
.\AutoMarketing.cmd --workspace $state presenter-draft-repair --campaign $campaign --slot $slot --job $jobId --export $exportId --sha256 $mp4Sha --scene $scene --component $componentJson
```

Trang tuần cập nhật sau khi THC ghi biên nhận bản mới. Mở `mp4` trong kết quả hoặc **Xem bản dựng THC** rồi xem và nghe bản mới ở 1×. Quyết định `REVISE` trước đó vẫn tra được trong lịch sử export gốc. Nếu lệnh bị ngắt, gửi lại cùng yêu cầu để hoàn tất bước còn thiếu. Khi bản sửa đã có, phản hồi trả cùng mã export với `replayed: true`. Biên nhận ghi mã cảnh và các lượt dựng đã dùng lại. Quy trình này kết thúc ở bản dựng cục bộ.

#### Bàn giao MP4 cục bộ khi suất chưa có tài khoản

Chọn tài khoản đã có trong brief và có nội dung đăng phù hợp. Kiểm tên đầy đủ trong lịch AutoPost, gồm cả chữ hoa, chữ thường. Nếu tài khoản TikTok được phân bổ chưa có, có thể chọn một tài khoản video bổ sung đã nằm trong brief. Cảnh báo về tài khoản TikTok gốc vẫn hiện trên suất.

```powershell
.\AutoMarketing.cmd --workspace $state presenter-draft-handoff --campaign $campaign --slot $slot --export $exportId --sha256 $mp4Sha --destination $account --calendar $calendar --operator $operator --reason $reason
.\AutoMarketing.cmd --workspace $state week-produce --campaign $campaign --slot $slot --companion $companion
```

Lệnh đầu lấy MP4 hiện hành theo export ID và SHA-256, lưu tài khoản đã chọn cho suất rồi đưa nguyên tệp vào hàng kiểm. Gửi lại cùng yêu cầu dùng lại phiên bản AMOS. Nếu thao tác dừng sau khi lưu tài khoản, dùng cùng lệnh để nối bước nhận MP4. Lệnh thứ hai chuẩn bị nội dung theo kênh và chạy AutoCheck. Bằng chứng hình, tiếng và quyền sử dụng tiếp tục tính theo MP4 này. Quyền đăng và lịch thật được xác nhận ở bước riêng.

#### Ghim SRT đã sửa rồi tiếp tục cùng batch

Khi một suất báo NEEDS_TRANSCRIPT_REVIEW, mở edit.review_page, nghe bản quay và lưu SRT đã sửa thành file riêng. Lấy SHA-256 của biên nhận từ edit.evidence_sha256 trong mục của suất đó.

```powershell
.\AutoMarketing.cmd --workspace $state week-bind-transcript --campaign $campaign --start $week --run $runId --slot $slot --srt $correctedSrt --from-transcript-review $evidenceSha
.\AutoMarketing.cmd --workspace $state week-run --campaign $campaign --start $week --resume $runId --companion $companion
```

TRANSCRIPT_BOUND xác nhận lần chạy đã lưu bản sao SRT cùng SHA-256. Nếu kịch bản hoặc bản quay đã đổi, tạo lượt chạy gắn đúng đầu vào mới. Khi tiếp tục, THC đọc SRT đã ghim, dùng lại các bản xuất và mã dòng nháp đã có, rồi trả trạng thái kiểm cho suất vừa dựng. MP4 mới cần kiểm lời trên chính file xuất.

#### Chạy batch khi đóng terminal

Thêm `--background` để nhận `run_id` và giao việc cho worker nền. Gửi lại cùng danh sách suất, cấu hình THC, tuần và bản tích hợp AutoPost trả về cùng mã run. Trạng thái worker và tiến độ từng suất có thể đọc từ một terminal khác.

```powershell
.\AutoMarketing.cmd --workspace $state week-run --campaign $campaign --start $week --slot $slot --companion $companion --thc-inputs $inputsJson --background
.\AutoMarketing.cmd --workspace $state week-status --campaign $campaign --run $runId
.\AutoMarketing.cmd --workspace $state week-pause --campaign $campaign --run $runId
.\AutoMarketing.cmd --workspace $state week-run --campaign $campaign --start $week --resume $runId --companion $companion
```

`state` cho biết worker đang chờ, đang chạy, tạm dừng hay đã hoàn tất. Khi worker trả `COMPLETED`, xem `result_status` và `progress.items` để biết suất nào còn cần duyệt. `week-pause` ghi yêu cầu dừng cho lượt hiện tại. Suất đang chạy hoàn tất và ghi checkpoint, sau đó worker chuyển sang `PAUSED` trước khi bắt đầu suất kế tiếp. `progress.paused_before_slot` chỉ ra suất đó. Với run đang chờ, yêu cầu có thể chuyển sang `PAUSED` trước suất đầu.

Dùng `--resume` khi muốn tiếp tục run đã dừng hoặc gián đoạn. Worker mới dùng các đầu vào đã lưu, đối chiếu và dùng lại bản xuất hợp lệ rồi tiếp tục các suất còn lại.

`--resume` lấy lại các mục và chế độ từ báo cáo gốc. AMOS kiểm lại điều kiện hiện hành, dùng lại bản đã xuất và giữ cùng mã dòng lịch. Nếu một mục thiếu nguồn, chờ bản quay hoặc giao được một phần tài khoản, lệnh tiếp tục các mục sau rồi trả mã 2. Xem `status` để biết kết quả AutoCheck và `handoff_status` để biết kết quả ghi lịch. Ví dụ `PASS` và `PARTIAL` có thể nghĩa là bản chữ Facebook đã có trong lịch nháp còn bản chữ Zalo đang chờ tuyến đăng.

Khi AutoCheck ra quyết định, nó lưu dấu SHA-256 của phiếu kiểm từng team cùng đúng phiên bản và tài khoản. AutoPost đối chiếu dấu này ở cả bước nhận và bước gửi. Chạy lại `autocheck` sau khi team đã sửa để lấy quyết định mới. Chủ đề hết hạn trước ngày dự kiến phải được AutoResearch đối chiếu lại.

## Từ kết quả đăng tới thử nghiệm tiếp theo

Trước khi chạy A/B, đăng ký giả thuyết, phiên bản đối chứng, tài khoản, mã nhóm khán giả, số giờ đo và ngưỡng lượt xem cho mỗi bản. Chọn đổi câu mở đầu bằng một angle trong brief hoặc thay lời CTA ở cảnh cuối. Lệnh dưới dựng bản B cục bộ từ bản A đã render. B có mã riêng. Muốn đưa B vào workflow của tài khoản đã chọn, truyền rõ mã phiên bản. Khi chạy chiến dịch thông thường, hệ thống tiếp tục dùng bản sản xuất.

```powershell
.\AutoMarketing.cmd --workspace $state experiment --campaign $campaign --control $version --destination 'facebook_page:QuanTechCap' --cohort new-learners --window-hours 24 --min-views 100 --angle debug --hypothesis 'Mở bằng lỗi chia dữ liệu giúp tăng lượt vào cộng đồng trên mỗi 1.000 lượt xem.' --render
.\AutoMarketing.cmd --workspace $state experiment-result --campaign $campaign --id $experimentId
```

Lấy mã thử nghiệm và mã B trong kết quả lệnh đầu. Có thể dùng `--cta 'Lời mời mới'` thay cho `--angle debug`. Bộ dựng hiện hỗ trợ storyboard video do AutoVideo của kit dựng. Với master nhập từ THC, quản lý sửa cảnh ở THC.

Từng kỳ đo bắt đầu lúc bài của chính phiên bản đó xuất hiện trên tài khoản đã đăng ký. Với Facebook thật, cần ID bài đã xác minh. Sổ diễn tập dùng batch mô phỏng riêng. Số liệu cũ chỉ có tổng theo kênh vẫn dùng ở báo cáo cộng đồng. Khi một phép thử chưa nhận đủ hai số cho từng bản, dashboard nêu bản cần bổ sung. Mẫu hiện tại dùng số lượt vào cộng đồng và lượt xem trong cùng nhóm và cửa sổ 24 giờ.

```powershell
.\AutoMarketing.cmd --workspace $state metrics --campaign $campaign --file .\so-do.json --evidence .\tong-hop-tu-nguon.json
```

Với bài thật, file số đo cần có `id`, `release`, `provider_id`, `destination`, `cohort`, `window_start`, `as_of`, `kind: "observed"`, `metric`, `value`, `source` và `attribution`. File tổng hợp từ nguồn dùng cùng `provider_id`, `destination`, `cohort`, `window_start`, `as_of`, `source` và `attribution`, thêm đối tượng `metrics` chứa tên chỉ số và giá trị. Lượt xem dùng `platform_reported`. Lượt gia nhập đã kiểm ở cộng đồng dùng `owned_verified`. Kit đối chiếu hai file và lưu SHA-256 của JSON nguồn đã chuẩn hóa. Đội vận hành giữ bản xuất từ nền tảng hoặc cộng đồng để đối chiếu nguồn gốc.

Hai số mâu thuẫn cho cùng một bài và kỳ đo sẽ chuyển phép thử cho Analyst. Gửi số đã kiểm bằng ID mới và ghi `supersedes` bằng ID số sai. Hệ thống lưu lịch sử sửa và tính lại. Khi đủ mẫu, dashboard cho xem cả hai MP4, tỷ lệ trên 1.000 lượt xem và bước tiếp theo. Chênh lệch từ một cặp bài là số quan sát. Quyết định đưa một skill mới vào vận hành tiếp tục dùng bộ eval và các ca giữ riêng.

## Từ brief tới lịch đăng

| Team | Kiểm tại bước bàn giao | Ví dụ phản hồi |
|---|---|---|
| AutoResearch | Nguồn cho từng cảnh, ngày đối chiếu, thời hạn nguồn nếu có, số tiền, tỷ lệ và đơn vị | Cảnh đưa 14% trong khi nguồn ghi 4% |
| AutoContent | Lời, tiêu đề, caption, hashtag so với brief và trích dẫn được gắn | Sửa caption Facebook và dẫn lại nguồn cho con số |
| AutoDownload | Danh tính tệp, chứng từ quyền sử dụng, tài khoản và ngày được phép phát, recording cho cảnh demo | Bổ sung quyền YouTube cho đúng tệp |
| AutoVideo | Điểm nối giữa các cảnh, thời lượng theo brief và cảnh cần quay bổ sung | Bổ sung hình kết quả xuất hiện sau thao tác |
| THC AutoEdit | Giải mã, định dạng, độ dài hình và tiếng, tín hiệu audio, khung mẫu, nội dung và thời điểm từng cue SRT | Sửa cue bị vượt thời lượng bản xuất |
| AutoDesign | Mở ảnh, kiểm kích thước, chi tiết khung và chữ của thẻ được dựng từ nguồn. Có thể đối chiếu toàn ảnh với ảnh chuẩn đã đăng ký | Tạo lại ảnh có tiêu đề đã xác minh |
| AutoPost | Khả năng đăng định dạng của kênh, tài khoản, trùng bài, phiếu AutoCheck và điều kiện tại thời điểm gửi | Bài cùng nội dung đã nằm trong lịch của Fanpage |

Các hook đọc sản phẩm thực tế. Mỗi phiên bản ghi kết quả từng team vào `team-checks.json`. AutoCheck tính lại quyết định và lưu trong SQLite cùng `autocheck.json`. Phiếu sửa đến thư mục `campaigns/<campaign>/feedback/` của từng team. Một lần chạy hợp lệ có thể ghi `PASS`, `PARTIAL` hoặc `REWORK`. Team không tham gia một định dạng nhận `NOT_APPLICABLE`. Khi app AutoPost từ chối thêm bài, phiếu ghi lại lý do từ chính lịch.

### Chạy và xử lý phiếu sửa

Chạy từ thư mục chứa `AutoMarketing.cmd`, đặt `$companion` thành checkout AutoContent và AutoPost. Lệnh tích hợp một lần cập nhật các điểm kiểm trước khi xếp lịch và trước khi gửi. Node cần hỗ trợ `node:sqlite`.

```powershell
python app/automarketing/install_companion.py $companion
$state = '.\output\campaign-workspace'
.\AutoMarketing.cmd --workspace $state workflow --brief .\examples\automarketing\qtc-brief.json --companion $companion
.\AutoMarketing.cmd --workspace $state feedback --campaign qtc-time-split --team AutoContent
```

Ví dụ sau dùng `$version` lấy từ phiếu và `$caption` là câu đã đối chiếu nguồn. Lệnh đầu trả mã phiên bản sửa. Điền mã đó vào `$fixed`.

```powershell
.\AutoMarketing.cmd --workspace $state revise-copy --campaign qtc-time-split --version $version --destination 'facebook_page:QuanTechCap' --caption $caption
.\AutoMarketing.cmd --workspace $state workflow --campaign qtc-time-split --version $fixed --companion $companion
.\AutoMarketing.cmd --workspace $state report --campaign qtc-time-split
```

Khi số liệu trong caption Facebook sai, AutoContent sửa đúng lời đăng và giữ MP4 đã đạt. Nếu số nằm trong hình hoặc lời của cảnh, mỗi đích dùng cảnh đó chờ bản sửa. Với storyboard do AutoVideo dựng, ghi một thay đổi vào file JSON, chẳng hạn `{"scene":"hook","set":{"line":"Lời đã đối chiếu nguồn."}}`. Thay `hook` bằng ID trong phiếu. Chọn chính phiên bản bị trả để giữ các chỉnh sửa trước đó.

```powershell
.\AutoMarketing.cmd --workspace $state plan --campaign $campaign --base-version $version --patch .\sua-canh.json
.\AutoMarketing.cmd --workspace $state workflow --campaign $campaign --version $fixed --companion $companion
.\AutoMarketing.cmd --workspace $state feedback --campaign $campaign
```

Đặt `$fixed` bằng mã lệnh đầu trả về. AutoCheck đóng phiếu khi bản sửa qua bước kiểm tương ứng. Sửa cùng một lỗi rồi gửi lại trả về cùng mã phiên bản. Với master nhập từ THC, sửa cảnh trong THC, xuất bản mới và dùng `adopt-thc`. Người vận hành có thể tạm giữ phiên bản bằng `review --decision CHANGES_REQUESTED`.

### Team tự sửa và gửi lại

Lệnh `workflow` xử lý được một sai số trong một trường của một cảnh dùng mẫu video gốc và một sai số trong caption của mỗi kênh bị trả. Ví dụ, nếu câu nguồn ghi “Tỷ lệ minh họa là 4%” và caption cùng câu ghi 14%, AutoContent có thể sửa thành 4%. Nếu sai trong cảnh dùng chung, workflow sửa trước bước render. Nếu sai riêng ở caption Facebook, workflow bàn giao phiên bản caption mới cùng MP4 đã dựng. Mỗi lần sửa ghi lại câu trước/sau, vị trí, team, phiên bản cha/con và dấu kiểm của nguồn.

Hai nguồn ghi khác số cho cùng chỉ số và kỳ sẽ tạo phiếu cho AutoResearch. Khi con số đúng nhưng dùng cho một chỉ số khác, team phải gắn câu nguồn phù hợp. Quy tắc này áp dụng cho số tiền và tỷ lệ mà bộ kiểm nhận diện. Thiếu footage cho một thao tác tạo phiếu quay bổ sung cho AutoDownload. Một thay đổi thủ công đã mở được ưu tiên. Yêu cầu dừng bản gốc cũng giữ các phiên bản hệ thống tự sửa từ bản đó.

Trên dashboard, mở mục **Phiếu đã được team sửa tự động** để xem bằng chứng từng thay đổi. Kết quả CLI có quyết định, mã phiên bản và mã phiếu của từng tài khoản trong `checks_by_destination` khi có nhiều bản sửa. Chạy tiếp cùng chiến dịch sẽ dùng lại bản dựng và dòng lịch đã nhận. Khi muốn tự xử lý phiếu, thêm `--no-auto-repair` vào lệnh workflow.

### Lịch vận hành

Mặc định mỗi chiến dịch dùng lịch riêng trong workspace. Để đưa một chiến dịch sản xuất vào lịch của worker AutoPost, dùng brief loại `CAMPAIGN_BRIEF`, gắn lịch trước lần bàn giao đầu tiên và chọn tài khoản trong brief. Lệnh đầu cho biết bao nhiêu dòng sẵn có sẽ cần phiếu. Lệnh thứ hai kích hoạt quy tắc cho lịch đó.

Để thử bàn giao một bản THC vào lịch nháp riêng, chạy lệnh sau với checkout AutoPost thử đã cài cùng phiên bản cổng AutoCheck. Mỗi dòng gắn với một phiên bản và một tài khoản. Chạy lại cùng yêu cầu sẽ cập nhật hoặc dùng lại dòng đó.

```powershell
.\AutoMarketing.cmd --workspace $state handoff --campaign $campaign --version $version --companion $companion --drafts-only
```

Khi kiểm lại demo trên bản đã bàn giao, một biên nhận mới có thể làm hết hiệu lực phiếu cũ dù SHA của MP4 giữ nguyên. AutoPost đọc kết quả mới nhất theo từng cảnh khi nhận bản nháp và trước lúc gửi. Nếu demo bị trả, xử lý ở cảnh được báo rồi chạy lại AutoCheck. Tạo lại yêu cầu AutoTest với phiếu kỹ thuật mới trước khi cấp quyền gửi cho gói đó.

```powershell
.\AutoMarketing.cmd --workspace $state prepare --brief $productionBrief
.\AutoMarketing.cmd --workspace $state bind-autopost --campaign $campaign --calendar $calendar
.\AutoMarketing.cmd --workspace $state bind-autopost --campaign $campaign --calendar $calendar --apply
```

Lịch thực cần có worker, cấu hình tài khoản, quyền nền tảng và giờ đăng. Worker kiểm lại tệp, caption, tài khoản, phiên bản luật, hiệu lực nguồn và quyền trước khi gửi. Sau khi cập nhật bộ luật, chạy lại `workflow` cho revision chưa đăng để làm mới phiếu và dùng lại dòng lịch đúng nội dung. Một bài `ready` có thể đang chờ suất đăng. `TEST_BRIEF` dùng cho diễn tập.

### Bản tin thị trường có hạn đăng

Với bản tin dạng ảnh tạo qua AutoMarketing, chạy `prepare-post` bằng hồ sơ có `format: image`, các nguồn thuộc tin, nội dung theo kênh và trường `market_news`. Ví dụ dưới đây giữ tin đến đúng 23:30 giờ Việt Nam ngày 25/11. Luồng kiểm lại cả giờ thực hiện lẫn suất đăng. Ngay tại giờ hết hạn, đích bị trả về AutoPost. Chỉ chọn tài khoản và kênh nằm trong brief của chiến dịch.

```json
{"market_news":{"date":"2026-11-25","expires_at":"2026-11-25T23:30:00+07:00"}}
```

Bản tin ảnh cần nguồn gốc gắn với tin. Facebook dùng ảnh và caption. TikTok cần thêm tiêu đề trong giới hạn của adapter ảnh. Phiếu của từng đích gắn với ảnh, caption, tiêu đề, ngày và hạn. Khi hai kênh dùng chung ảnh đã bị thay sau kiểm tra, phải kiểm lại cả hai.

Với bản tin tạo trực tiếp từ AutoContent trên lịch mặc định của AutoPost, adapter đối chiếu hồ sơ nguồn, quyền ảnh, bản xem trước, logo, nội dung của tài khoản và hạn đăng lúc xếp lịch và trước khi gửi. Một caption đã đổi sau khi xếp lịch chỉ giữ tài khoản bị ảnh hưởng ở bước gửi. Phiếu nằm trong `state/autocheck-news/` ở checkout AutoPost. Worker đang chạy dài cần nạp lại mã mới để sử dụng hook. Hệ thống giữ nguyên lịch đã chuyển sang nền tảng.

Để kiểm một lịch đã có, lệnh sau chỉ đọc các bản tin và lịch. Kết quả ghi vào `news-audit.json` trong workspace báo cáo. `MATCHED` nghĩa là gói nguồn và dòng lịch khớp. Mục `expired_now` có thể đúng với một tin từng được hẹn hợp lệ.

```powershell
$calendar = Join-Path $companion 'state/posting-calendar.json'
$draft = Join-Path $companion 'state/autocontent/QTC-AC-7eb89d4f40e2f44c'
.\AutoMarketing.cmd --workspace $state audit-news --draft $draft --companion $companion --calendar $calendar --destination 'facebook_page:Quantechcap' --destination 'tiktok:@thaomixcloud88'
```

### Đối chiếu bài đã lên sóng

```powershell
.\AutoMarketing.cmd --workspace $state calendar-status --calendar $calendar --destination 'facebook_page:Quantechcap' --destination 'tiktok:@thaomixcloud88'
.\AutoMarketing.cmd --workspace $state verify-facebook --campaign $campaign --version $fixed --destination $destination --post-id $postId
.\AutoMarketing.cmd --workspace $state report --campaign $campaign
```

Lệnh đầu đọc lịch, lọc đúng tên tài khoản và ghi `calendar-status.json` vào workspace. Nó cũng đọc được bài cũ từ trước khi chiến dịch dùng AutoCheck. Một mục `SCHEDULED` chứng minh lịch đã hẹn. `REPORTED_PUBLISHED` cho biết AutoPost ghi đã đăng. Khi lịch hoặc hồ sơ bàn giao đổi, dashboard hiển thị trạng thái cần đối chiếu.

Lệnh thứ hai áp dụng cho Facebook Page đã gắn với chiến dịch, khi nhật ký có trạng thái đã đăng và permalink trực tiếp. Cung cấp Page token qua biến môi trường `AMOS_META_READ_TOKEN` và ID dạng `PAGEID_POSTID`. Lệnh chỉ đọc từ Graph, đối chiếu Page, ID, permalink, caption và quyền xem công khai rồi ghi thời điểm xác minh. Báo cáo chỉ cộng `VERIFIED_PUBLIC` cho đúng phiên bản và tài khoản. Nếu lần kiểm sau thấy bài đã ẩn hoặc caption đã đổi, bộ đếm cập nhật. Đối với kênh chưa có bước xác minh độc lập, báo cáo giữ nguyên trạng thái do lịch cung cấp. [Tài liệu Meta về bài của Page](https://developers.facebook.com/documentation/pages-api/posts)

### Phạm vi của bộ kiểm

Workflow có tuyến cho video, bài chữ và ảnh đơn. Video hỗ trợ đích TikTok, Facebook Page, YouTube và Instagram theo khả năng adapter. Bài chữ và ảnh thông thường có tuyến Facebook Page. Bản tin thị trường có hạn đăng cũng hỗ trợ ảnh cho TikTok. Kênh hoặc định dạng chưa hỗ trợ nhận phiếu về AutoPost. Bộ kiểm chữ dựa trên brief có nguồn đã chốt. Với video nhập từ THC, các câu cần demo có thể gắn `visual_evidence_id` và bằng chứng độc lập trong `brief.visual_evidence`. Mỗi cue nêu câu, mốc bắt đầu, ba vùng tham chiếu cho điều khiển, thao tác và kết quả. Mỗi vùng ghi `at`, `roi=[x,y,width,height]` theo pixel và SHA-256 của vùng được giải mã thành RGB24 72×72. AutoCheck đối chiếu trên đúng SHA của MP4. Video tự do hoặc ảnh ngoài mẫu thiếu bằng chứng tương ứng phải quay lại team. Kiểm đỉnh âm và SRT chưa đánh giá được sắc thái giọng hoặc sức hấp dẫn của nội dung.

## Harness, eval và cải tiến skill

```powershell
.\AutoMarketing.cmd --workspace $state tool-check --campaign $campaign --version $version --team 'THC AutoEdit'
.\AutoMarketing.cmd --workspace $state autocheck-eval --team AutoPost
.\AutoMarketing.cmd --workspace $state autocheck-eval
.\AutoMarketing.cmd --workspace $state autocheck-eval --team AutoContent --team-pair $suite $baseline $candidate
```

Mỗi team có thể dùng `--team-pair`. File suite độc lập ghi team, tên ca, nhãn mong đợi, luật cần bắt, đích nếu có và tập development hoặc holdout. Hai file kết quả ghi phiên bản skill và workspace, campaign, version của từng sản phẩm. Harness mở lại sản phẩm và chạy bộ chấm hiện hành. Skill ứng viên chỉ được đề xuất thử khi sửa được lỗi, mọi ca giữ riêng đạt và không làm hỏng ca cũ. Khi hòa, giữ bản đang dùng. Skill hướng dẫn cách chạy tối đa ba thử nghiệm riêng cho mỗi giả thuyết. Đổi luật chấm dùng `--candidate` với module Python tin cậy. Tập holdout do người thiết kế eval giữ riêng với quá trình soạn skill.

Để đối chiếu bản đã triển khai với bộ luật trước đó, chạy `autocheck-eval --baseline-rules <tệp_luật_cũ.py>` trên cùng corpus. Báo cáo lưu dấu kiểm hai bộ luật, các ca được sửa, các ca thoái lui và số nội dung sai đã lọt. Hai tập kết quả hòa thì giữ bản cũ.

Nghiệm thu tích hợp dùng renderer thật, AutoContent thật và một lịch AutoPost cô lập. Mỗi lần chạy tạo thư mục bằng chứng mới, gồm MP4, phiếu sửa tự động, dữ liệu trước/sau của skill và dashboard. Harness khởi động hai tiến trình CLI độc lập để kiểm việc dùng lại bản dựng, rồi thử giữ phiên bản gốc ngay trước khi phiên bản con được gửi.

```powershell
Push-Location app
python -m automarketing.acceptance --brief ../examples/automarketing/qtc-brief.json --companion $companion --output ../output/autocheck-acceptance
Pop-Location
```

## AutoCheck trước khi giao bản QTC Navy cho người xem

`thc reference-edit render episode.json` dựng QTC Navy 1.7 vào khu vực ứng viên, so hai cửa sổ demo với MP4 V6 đã khóa hash ở tốc độ gốc và đọc lại video, AAC đã mã hóa. Mốc reference dùng cảnh tính toán ở giây 18 và cảnh khay tiền ở giây 5,2. Giữ một hook cố định, vùng an toàn của khuôn mặt, phụ đề, tỷ lệ demo, mốc số liệu theo recording và chính sách cue trong style pack. Bộ chấm đo chuyển động, thời gian giữ kết quả, độ rõ của chữ số và hai chiều chuyển tiền. SFX quan trọng phải khớp mẫu âm ở frame dự kiến, đủ năng lượng dải 350–5000 Hz và có khoảng cách với giọng nói.

File reference-feedback.json ghi rule, team THC AutoEdit, timecode, quan sát, cách sửa và điều kiện đạt. Hệ thống có thể tự chỉnh nhịp máy ảnh và gain của cue rồi render lại, tối đa ba lần. Phản hồi lặp lại hoặc lỗi cần bổ sung tư liệu trở về editor. Chỉ bản PASS mới được đóng gói vào qualified. Mỗi lần đồng bộ bản giao qua sync-outputs, THC chấm lại hash và bằng chứng. Khi đổi bộ luật dùng `thc reference-edit recheck <bundle>`. Outputs có nút So nhịp với V6 cho bản đủ điều kiện. Mỗi kênh vẫn cần qua chính sách phát hành của AutoMarketing.

Workspace dùng reference-qualification.json với required_series để yêu cầu phiếu kể cả khi metadata video thiếu. Các workflow chiến dịch có thể khai reference_profile trong spec. Bộ tiêu chí hiện được hiệu chuẩn cho QTC Navy 1.7 và hai demo tài chính của quy trình này. Khi đưa style mới vào, khai mẫu, vùng hình, nhịp lời và ca trượt riêng trước khi mở duyệt.

## Vid3 ngân hàng · QTC V11

Đối với vid3, workspace áp dụng `required_episodes[series][vid3]` trước quy tắc chung của series. Mẫu cùng recording là Talking_Head_Edit_v11_Demo_Sound_Design.mp4, khóa SHA trong `src/templates/vid3-reference-study/v11-policy.json`. V6 tiếp tục là nguồn thiết kế cho các tập khác.

1. Bản thử ban đầu dùng Remotion dựng lớp intro mang tên, chức danh và Quant Trading · Finance. Đặt ba đồ họa tiền, nến định lượng và ký hiệu toán cạnh mặt. Trong cảnh giải thích chi phí, mỗi dòng bật diễn giải riêng theo mốc từ của tập. Sửa các component tại `src/templates/vid3-reference-study/v11.tsx`.
2. Cảnh lãi dùng bảng HyperFrames với cùng thang tiền trả và tiền thu. Ghép presenter từ recording thật phía dưới bảng. Kiểm đồng thời crop từ recording và tỷ lệ vùng mặt so với V11 tại nhiều mốc. Căn mốc mua và bán của cảnh ngoại hối lần lượt với điểm chuyển động và peak cue trên AAC. Ghi nguồn, đoạn trích, quyền và phạm vi hình thực sự cho thấy.
3. Riêng tập cùng recording này, dùng đoạn kết nguyên hình và âm của V11, bắt đầu phần dẫn ở frame 1561. Đặt đầu đoạn theo đồng hồ nguồn. Với tập khác phải thay presenter, câu hỏi và mốc CTA, rồi xác lập lại bộ đối chiếu.
4. Dựng qua `thc reference-edit render episode.json` vào thư mục revision mới. `thc reference-edit recheck <bundle>` chấm lại file đã có. Handoff qua `thc sync-outputs` kiểm hash, mẫu, các component trên bản mã hóa và gói so sánh có nhãn V11/THC. So khung hình chỉ có ý nghĩa với các nguồn và revision đã khóa ở trên.
5. Với bản dùng footage quầy Zagreb, đặt “Chờ cảnh trao ngoại tệ” trên tiêu đề trong Outputs. Phiếu cho phép xem nội bộ và lưu rõ hai mục còn mở là footage trao tiền và nghe xem đủ master. AutoPost trả về `reference.preview_only`. Chỉ bỏ chặn khi có bản bàn giao đáp ứng yêu cầu phát hành, quyền phù hợp và phiếu mới gắn đúng SHA.



### So intro V11 từ 00:00 và theo dõi góp ý

Với recording vid3, renderer dùng hình và tiếng V11 từ frame 0 đến hết frame 142. Chuyển âm sang phần thân qua hai frame tiếp theo. AutoCheck mở lại MP4, kiểm từng frame của tên, thương hiệu, chức danh, chuyên môn, vùng mặt và các đồ họa tài chính. Bộ kiểm âm đối chiếu cả bản phối và độ khớp của các cửa sổ 100 ms trong intro. Với recording khác phải dựng lại tên và chức danh tương ứng.

Danh mục `src/templates/vid3-reference-study/v11-feedback.json` nối góp ý với phép đo, đoạn cần xem và việc trả về editor. Phiếu theo SHA có sáu nhóm: intro, bố cục và phụ đề, demo, B-roll, âm thanh, CTA. Nếu thiếu phép đo bắt buộc, nhóm trả REWORK. Phép đo demo đếm frame theo timeline đã khóa, phép đo hình đứng đọc vùng giữa khung trên MP4. Mục còn cần đánh giá nội dung giữ trạng thái PENDING. Đọc và nghe ở tốc độ 1× để duyệt phụ đề, độ rõ lời, mức sát nghĩa của B-roll và chất lượng hình trên điện thoại. Mở clip so sánh từ đầu để thấy V11 bên trái và THC bên phải; âm thanh phát là bản THC.

### Khung mặt và intro V11 cho recording mới

Bộ kiểm YuNet chạy trên panel trong MP4 xuất ra. Lấy mẫu mỗi 10 frame của bốn cảnh flow, spread, cost, result ở vid3 và mỗi 5 frame của intro chuyển sang recording mới. Đo khoảng hở từ đỉnh hộp mặt tới mép trên (7%), từ đáy hộp tới mép dưới (5,5%) và từ khóe miệng thấp nhất tới mép dưới (16%). Thiếu mặt hoặc thiếu khoảng hở ở một mẫu trả REWORK kèm số frame. Hộp mặt là ước lượng; xem thêm tóc và tư thế ở tốc độ thật.

Component `v11-identity@1.0.0` nằm trong `app/navy_assets/v11-identity-1.0.0`. Renderer nhận recording dọc, bản dựng thân tập ở 30 fps trên cùng đồng hồ từ frame 0, hai dòng headline, tên, thương hiệu, chức danh, chuyên môn và độ dịch dọc của recording. Để dựng tập mới, dùng cấu trúc của `output/vid2-v11-identity/episode.json`, thay đường dẫn, SHA-256, chữ và crop, rồi chạy `thc reference-edit render <episode.json>` trong thư mục revision mới. So sánh với V11 dùng reference_video. Dựng và recheck không đọc hình hoặc thoại từ MP4 V11. Hai cue WAV được tách bằng cách đối chiếu V11 với bản phối V7 cùng recording, đặt theo frame của component. AutoCheck so mặt với recording, chữ với props, giọng với tiếng gốc, và đối chiếu cue trên AAC. Khi bản đạt, dùng sync-outputs với series v11-identity@1.0.0. Phiếu xem thử yêu cầu nghe lại master 1×.

### CTA V11 theo từng tập và viền avatar

Component `v11-cta@1.0.0` dùng recording và thân tập có cùng đồng hồ 30 fps. File `app/navy_assets/v11-cta-1.0.0/component.json` khóa ba cue đã tách từ bản V11 so với nền V7 và màu viền. Manifest truyền hai dòng tiêu đề, hai dòng câu hỏi, chữ và lời nhắc cho bình luận/theo dõi, cùng frame riêng của từng câu theo transcript. Vị trí và kích cỡ chân dung thuộc dữ liệu tập. Viền hai lớp đặt bên ngoài biên ảnh cũ; chỉ khai những khoảng thực sự có avatar trong `avatars`. Với tập có retime, conform recording và thoại về đồng hồ output trước khi áp dụng. Ví dụ đã chạy trong `output/vid2-v11-cta/episode.json`.

Dựng vào thư mục revision mới bằng `thc reference-edit render <episode.json>`. AutoCheck đọc lại mặt, chữ, nét viền, thoại và ba cue từ MP4. Bản so sánh trong Outputs căn riêng ba nhịp hỏi, bình luận và theo dõi với V11 ở tốc độ gốc. File tham chiếu chỉ được mở khi tạo clip đối chiếu. Bản xuất giữ trạng thái chờ người duyệt xem và nghe trọn tập ở tốc độ 1×.
