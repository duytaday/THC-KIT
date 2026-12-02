// Explain the action in context for pointer and keyboard users, including dynamically drawn cards.
(() => {
  const labels = [
    ['[data-tab="workspace"], a[href="/"]', 'Mở dự án, chọn bản quay hoặc thêm tư liệu.', 'Open projects to select a recording or add media.'],
    ['a[href="/library.html"]', 'Xem thử phong cách rồi chọn mẫu cho lần dựng tiếp theo.', 'Preview a style and choose it for the next edit.'],
    ['[data-tab="exports"], a[href*="?tab=exports"]', 'Xem các bản dựng đã xuất và mở đúng phiên bản cần duyệt.', 'Find rendered videos and open the version you want to review.'],
    ['#topImport, .importAction, #emptyDrop', 'Thêm video gốc vào dự án đang chọn.', 'Add a source recording to the selected project.'],
    ['#sourceSearch', 'Nhập một phần tên file để tìm bản quay.', 'Type part of the filename to find a recording.'],
    ['#sourceCollection, #exportProject', 'Chỉ hiện dữ liệu thuộc dự án này.', 'Show items belonging to this project.'],
    ['#sourceVisibility', 'Chọn bản quay đang dùng hoặc đã lưu trữ.', 'Choose active or archived recordings.'],
    ['#exportSource', 'Chỉ hiện các bản xuất gắn với bản quay đã chọn.', 'Show exports for the selected recording.'],
    ['#exportProfile', 'Lọc theo tỷ lệ dọc hoặc ngang.', 'Filter by portrait or landscape format.'],
    ['#exportHistory', 'Chuyển giữa bản mới nhất và lịch sử chỉnh sửa.', 'Switch between the latest cut and version history.'],
    ['[data-manage-source], #sourceProject', 'Quản lý bản quay và dự án chứa nó.', 'Manage a recording and its project.'],
    ['.pack-preview', 'Rê chuột hoặc chạm ảnh để xem thử video của mẫu.', 'Hover or tap the picture to preview this style.'],
    ['[data-style], [data-version]', 'Đặt phong cách này cho lần dựng kế tiếp.', 'Choose this edit style for the next render.'],
    ['#importLibrary, #libraryImport', 'Nhập mẫu dựng từ file của bạn.', 'Import an edit template from your file.'],
    ['[data-review]', 'Mở video này để xem, nghe và ghi nhận xét.', 'Watch this version and leave a review.'],
    ['[data-compare-exports]', 'So các bản cùng tập tại mốc đang xem.', 'Compare cuts from the same episode at the current playhead.'],
    ['#openPlayheadCut', 'Dừng ở cảnh muốn sửa rồi mô tả thay đổi tại mốc đó.', 'Pause on the scene and describe the change at that timestamp.'],
    ['[data-posting]', 'Mở video, ảnh bìa và nội dung đăng của phiên bản này.', 'Open this version’s video, thumbnail and post copy.'],
    ['#deliveredOutputs a', 'Mở MP4 đã đối chiếu với biên bản bàn giao.', 'Open the MP4 verified against its handoff receipt.'],
    ['[data-copy-delivery-sha]', 'Sao chép đủ 64 ký tự để đối chiếu với mã MP4 trong AutoPost.', 'Copy all 64 characters to compare with the MP4 hash in AutoPost.'],
    ['#batchDownload', 'Tải các bản xuất THC mới nhất khớp với bộ lọc hiện tại.', 'Download the latest native THC exports matching your filters.']
  ];
  let owner, tip;
  function close() {
    if (!owner) return;
    const ids = (owner.getAttribute('aria-describedby') || '').split(' ').filter(id => id && id !== 'thc-action-tip');
    if (ids.length) owner.setAttribute('aria-describedby', ids.join(' '));
    else owner.removeAttribute('aria-describedby');
    tip.remove();
    owner = null;
  }
  function show(event) {
    if (!(event.target instanceof Element) || event.pointerType === 'touch') return;
    const hit = labels.find(([selector]) => event.target.closest(selector));
    if (!hit) { close(); return; }
    const target = event.target.closest(hit[0]);
    if (owner === target) return;
    close();
    owner = target;
    tip = document.createElement('div');
    tip.id = 'thc-action-tip';
    tip.setAttribute('role','tooltip');
    tip.textContent = hit[document.documentElement.lang.startsWith('en') ? 2 : 1];
    tip.style.cssText = 'position:fixed;z-index:99999;pointer-events:none;max-width:min(280px,85vw);box-sizing:border-box;padding:8px 12px;border:1px solid #626175;border-radius:8px;background:#232431;color:#fff;font:14px/1.45 system-ui;box-shadow:0 4px 16px #0005';
    (target.closest('dialog') || document.body).append(tip);
    target.setAttribute('aria-describedby',[target.getAttribute('aria-describedby'),tip.id].filter(Boolean).join(' '));
    place();
  }
  function place() {
    if (!owner) return;
    const rect = owner.getBoundingClientRect();
    if (!owner.isConnected || rect.bottom < 0 || rect.top > innerHeight) { close(); return; }
    const size = tip.getBoundingClientRect();
    tip.style.left = Math.max(6,Math.min(rect.left,innerWidth-size.width-6)) + 'px';
    tip.style.top = (rect.bottom+size.height+12 < innerHeight ? rect.bottom+6 : Math.max(6,rect.top-size.height-6)) + 'px';
  }
  document.addEventListener('pointerover',show);
  document.addEventListener('focusin',show);
  for (const type of ['pointerout','focusout']) document.addEventListener(type,e => {
    if (owner && (!(e.relatedTarget instanceof Node) || !owner.contains(e.relatedTarget))) close();
  });
  document.addEventListener('keydown',e => { if (e.key === 'Escape') close(); });
  document.addEventListener('scroll',place,true);
  window.addEventListener('resize',place);
})();
