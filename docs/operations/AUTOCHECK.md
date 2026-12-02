# AutoCheck trong AutoMarketing OS

AutoCheck quyết định phiên bản nào có thể giao cho AutoPost ở từng tài khoản. Một video có thể đi tiếp trên hai kênh trong khi caption của kênh thứ ba đang được sửa. Lỗi trong MP4 dùng chung giữ lại tất cả các kênh dùng MP4 đó.

## Prompt vận hành

> Với mỗi nội dung trong brief, chạy hook kiểm tra của team và lưu sản phẩm cùng kết quả trước khi bàn giao. AutoCheck duyệt phiên bản cuối theo từng tài khoản. Giao cho AutoPost các đích đã đạt. Với phần bị trả, ghi team, cảnh hoặc kênh, nội dung sai, bằng chứng và điều kiện đạt. Cho team tự sửa một số liệu khi xác định được một đáp án từ nguồn gắn với chính câu đó, rồi chấm lại. Lỗi thiếu demo, thiếu quyền hoặc mâu thuẫn nguồn phải có bằng chứng mới. Dùng lại phần đã đạt khi chạy tiếp. Trước khi gửi, AutoPost đối chiếu lại phiếu với tệp, caption, lịch và tài khoản. Đo lỗi lặp lại trên bộ eval, đề xuất thay đổi một skill rồi thử trên các ca giữ riêng. Báo riêng số nội dung đã duyệt, số đích đã vào lịch và số bài nền tảng đã xác nhận.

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
