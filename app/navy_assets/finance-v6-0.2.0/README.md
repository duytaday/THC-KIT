# THC QTC Finance V6 — template workflow pack 0.2.0

Gói component Canvas được tách từ style V6 đã chọn, để Codex nối vào pipeline THC hiện có. Đây là template library chạy được ở cấp scene; không phải app auto-edit hoặc installer đã tích hợp vào THC.

## Workflow tài chính đã đóng gói

`brand_intro → chart/demo + ảnh → explain → CTA`, với B-roll xen theo nội dung, reframe/zoom và cue SFX. Xem WORKFLOW.md để đọc quy tắc dựng; workflow.json là contract cho THC adapter. `IMPLEMENT_IN_THC.md` là prompt triển khai đầy đủ cho Codex. Workflow contract cần được nối vào lifecycle THC, không tự chạy vì file đã tồn tại.

## Đã có

- Brand intro mặc định Dương QuantechCap / CEO Quỹ QuantechCap / Đầu tư, Quant Trading, Quant Finance; thông tin nhận diện do user cung cấp.
- Chart đường có dữ liệu nhập, nguồn/nhãn giả định và slot ảnh có chuyển động nhẹ; explanation ba bước.
- Camera helper crop/zoom từ ảnh nguồn thật, giới hạn 1.00–1.15×.
- Intro có thể đổi tên, vai trò, con số, mốc thời gian, câu hỏi và headline.
- Cash, demo lạm phát và purchasing-power dùng scenario có tham số; công thức, nhãn, chart và kết quả cập nhật đồng bộ.
- Demo real-return giữ chuyển động máy tính → hóa đơn → điều chỉnh lạm phát → sức mua của V6.
- Fact card nhận dữ liệu từng tập, không mang CPI2024 theo mặc định.
- B-roll slot, CTA và presenter crop nhận frame ảnh/video do THC cung cấp.
- Panel/focus transition giữ geometry V6; 8 file SFX gốc, event slots theo cùng time map.
- Font có giấy phép kèm theo, palette, preview giả lập và kiểm thử development.

## Chạy

Cần Node20+ và dependency `@napi-rs/canvas`0.1.100. Trong thư mục này:

```bash
npm install
npm test
npm run preview
```

`npm install` cần mạng khi chưa có dependency. Không kèm node_modules. Máy phát triển đã chạy test bằng dependency có sẵn; chưa xác nhận cài sạch trên laptop khác.

`preview/finance-workflow-contact.png` là preview workflow; `npm run preview:components` tạo thêm `preview/template-contact.png` cho các component V6. Các ảnh này được dựng bằng presenter/tài sản giả lập để kiểm thiết kế, không phải một video thật hoặc bằng chứng tài chính. Không dùng synthetic fixture làm master.

## API tích hợp

```javascript
const template = require('./templates/qtc-navy-v6');
template.registerFonts();
const scene = {
  id: 'demo-1',
  component: 'inflation',
  headline: ['CÂU HOOK CỦA TẬP MỚI', 'DÒNG NHẤN MẠNH'],
  durationFrames: 600,
  presenter: true,
  props: {
    scenario: {principal: 80, rate: 0.06, years: 7},
    presenterCrop: [0, 210, 440, 440]
  }
};
// canvas context720×1280; localFrame trong[0,durationFrames).
// assets.goods/presenter là Canvas hoặc Image đã decode/load, không phải pathstring.
template.drawScene(ctx, scene, localFrame, {goods, presenter});
const cues = template.eventsFor(scene);
// THC đặt cue lên output bằng sceneStartFrame + cue.localFrame.
// Final gain/ducking do mixer THC thực hiện, không dùng mức file mẫu như final mix.
```

Canvas chuẩn720×1280@30fps. Host chịu trách nhiệm probe recording, giải source→output map, decode frame đúng thời điểm, giữ giọng và mux. Template không nhận raw MP4 để tự transcript/cắt footage. Header cố định; khi dùng drawTransition trên hai scene canvas, gọi drawHeader sau transition để giữ lớp header. Kiểm cùngheadline ở scene transition.

`timeMap` tùy chọn là các cặp `[localFrame, referencePhaseSeconds]` tăng dần, phải bắt đầu/kết thúc đúngrange trongcatalog. Reference phase chỉ là tọa độ chuyển động bên trong template, không phải timestamp của recording mới. Nếu bỏtimeMap, motion được giãn tuyến tính: hợp cho preview nhưng chưa chứng minh khớp lời nói. THC phải đặt các điểm map theo transcript thực, rồi dùng chínhmap đó cho SFX.

Ví dụ real_return muốn bướcinspection rơi đúng localFrame300:
`[[0,43.46666666666667],[300,45.48],[600,48.2]]` với durationFrames600.

## Giới hạn được giữ rõ

- Đây là palette/layout V6 và các template thuộc nội dung tài chính cụ thể, không có khả năng diễn đạt mọi chủ đề. Không dùng demo lạm phát cho drawdown hoặc forecast không liên quan.
- Modeldemo dùng đơn vị triệuVND, principal>0, rate>0 và≤30%, years nguyên2–30; không hỗ trợ negative rate/đổi tiền trong v0.2. Nhãn đều là giả định, không phải dự báo.
- Fact card đòi evidenceId/source/period/comparator. Kiểm đúng nội dung nguồn vẫn thuộc THC; một field tồn tại không chứng minh fact đúng.
- Real-return demo được port trực tiếp từ Canvas source dùng cho HyperFramesV6. Gói này vẽ bằngCanvas, không tuyên bố đã rerender quaHyperFrames hoặc MP4bit-identical.
- Không có auto face tracking hoặc auto subtitle. Crop do host cung cấp; dài chữ/safe-area vẫn cần QC trên export. Các texthelper kế thừa cơ chếfit củaV6, chưa có guarantee cho mọi chuỗi dài.
- SFX là file nguồn chuẩn hóa−18dBFS peak, không phải master đã cân theo voice. Chưa nghe fullmix của episode mới.
- Giữ source video riêng trongproject củauser. Gói này không chứa recording, giọng, nhạc hoặc ảnh stock củauser.
- Cần code adapter vàoTHC; chưa sửa/commit repoTHC trong lượt tạo gói này. Đọc IMPLEMENT_IN_THC.md.

## Kết quả kiểm tra và phạm vi

11 development tests đã pass trước khi đóng gói; 8 SFX source đã kiểm tra decode/peak. Xem tests/results.txt và tests/audio-source-check.json. Có 11 component trong catalog. Preview dùng presenter và ảnh giả lập, không phải full video master. Chưa chạy adapter THC, chưa kiểm cài sạch trên máy khác, chưa có human full listening cho episode mới. B-roll thật và dữ liệu thật từng tập phải được cấp khi dùng.
