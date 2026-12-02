
(() => {
  'use strict';
  const button = document.getElementById('thcPilot');
  if (!button) return;
  const quote = value => "'" + String(value).replaceAll("'", "''") + "'";
  function render() {
    const license = state.thc_license;
    button.hidden = license?.mode !== 'sandbox';
    if (!button.hidden) button.textContent = 'Kết nối Codex · ' + (license.plan ? license.plan + ' · ' + license.status : license.status);
  }
  button.addEventListener('click', () => {
    const license = state.thc_license;
    const ids = selectedIds();
    const escaped = [state.thc_python, '-X', 'utf8', state.thc_cli, 'mcp', 'serve',
      '--workspace', state.data_folder, ...ids.flatMap(id => ['--recording', id])].map(quote);
    const command = ids.length ? 'codex mcp add thc -- ' + escaped.join(' ') : '';
    dialog('Kết nối Codex', `<p>License THC · ${esc(license.plan ? license.plan + ' · ' + license.status : license.status)}
      ${license.expires_at ? ' · Hết hạn ' + esc(new Date(license.expires_at * 1000).toLocaleString()) : ''}</p>
      <label>File kích hoạt sandbox<input type="file" id="thcActivationFile" accept=".json"></label>
      <button type="button" class="soft" id="thcActivate">Kích hoạt</button>
      ${command ? `<label>Lệnh đăng ký trong PowerShell<textarea readonly rows="4">${esc(command)}</textarea></label>
      <p>Chạy lệnh sau khi xác nhận các recording đang được chọn. Cấu hình không chứa khóa license.</p>`
      : '<p>Chọn các recording được phép trong Project để xem lệnh đăng ký.</p>'}`);
    document.getElementById('thcActivate').onclick = async () => {
      const file = document.getElementById('thcActivationFile').files[0];
      if (!file || file.size > 16384) return notify('Chọn file kích hoạt JSON hợp lệ.');
      try {
        await req('/api/mvp', {action:'activate', request:JSON.parse(await file.text())});
        el('modal').close();
        await refresh();
        render();
        notify('Đã kích hoạt license sandbox.');
      } catch (error) {
        notify(error.message);
      }
    };
  });
  setInterval(render, 500);
})();

// First-cut guide shared by Projects, Library and Outputs.
(() => {
  const guide = document.getElementById('huong-dan');
  if (!guide) return;
  const copy = {
    vi: {
      title: 'Hướng dẫn dựng video đầu tiên', route: 'Dự án → Chọn mẫu → Dựng với Codex → Bản xuất',
      steps: [
        ['Chuẩn bị bản quay', 'Trong <a href="/">Dự án</a>, chọn <b>Tạo dự án</b> hoặc mở dự án có sẵn. Chọn <b>Thêm video</b>, rồi <b>Thêm kịch bản</b> ở dòng bản quay. Nếu có B-roll hoặc logo, mở <b>Tùy chọn → Tư liệu dự án</b>.'],
        ['Chọn cách kể', 'Trong <a href="/library.html">Library</a>, rê chuột lên ảnh hoặc chạm để xem thử. Chọn <b>Dùng mẫu</b> khi tìm được phong cách phù hợp. Style 1 giải thích phép tính, Style 2 hướng dẫn thao tác, Style Pack 3 kể chuyện qua tình huống đời thường.'],
        ['Yêu cầu Codex dựng bản đầu', 'Mở Codex trong thư mục THC-KIT. Dán yêu cầu bên dưới vào chat, thay tên tệp và đường dẫn nguồn bằng của bạn rồi gửi. Chọn <b>9:16</b> cho video dọc, <b>16:9</b> cho video ngang, hoặc yêu cầu cả hai.'],
        ['Xem, sửa và lấy bộ đăng bài', 'Trong <a href="/?tab=exports">Outputs</a>, bấm <b>Xem lại</b> ở bản mới nhất. Dừng đúng khung hình, bấm <b>Sửa đoạn này</b> hoặc <b>Chọn vùng</b>, rồi nhập yêu cầu. Ví dụ “Sửa phụ đề ở đây thành 4%”. Xem đề xuất, bấm <b>Áp dụng và dựng lại</b>. Khi đã xem và nghe bản mới ở 1×, bạn có thể duyệt và mở <b>Bộ đăng bài</b> để chọn caption, thumbnail và tải ZIP cùng MP4.']
      ],
      example: 'Yêu cầu mẫu cho Codex', button: 'Sao chép yêu cầu', copied: 'Đã sao chép. Dán vào chat Codex để dựng.',
      manual: 'Đã chọn nội dung. Dùng lệnh sao chép trên máy của bạn.',
      missing: 'Chưa đọc được workspace hoặc mẫu. Điền phần trong ngoặc vuông trước khi gửi.',
      prompt: (folder, preset) => 'Dùng THC CLI trong workspace ' + (folder || '[đường dẫn workspace THC]') + '. Dựng riêng vid1.mp4 với kịch bản vid1.srt trong [thư mục nguồn] theo preset ' + (preset || '[tên mẫu đã chọn]') + ', tỷ lệ 9:16. Nếu thiếu demo, giữ hình người nói và báo câu cần quay thêm. Khi xong, cho tôi xem MP4 mới trong Outputs.'
    },
    en: {
      title: 'How to make your first video', route: 'Project → Choose a style → Render with Codex → Outputs',
      steps: [
        ['Prepare the recording', 'In <a href="/">Project</a>, select <b>New project</b> or open an existing one. Choose <b>Add videos</b>, then <b>Add script</b> beside the recording. Add optional B-roll or logos under <b>Options → Project media</b>.'],
        ['Choose a style', 'In <a href="/library.html">Library</a>, hover over a preview or tap to play. Choose <b>Dùng mẫu</b> to select it. Style 1 explains calculations, Style 2 walks through a demo, and Style Pack 3 tells a story through everyday scenes.'],
        ['Ask Codex for the first cut', 'Open Codex in the THC-KIT folder. Paste the request below into chat, replace the filenames and source folder with yours, then send. Choose <b>9:16</b> for portrait, <b>16:9</b> for landscape, or ask for both.'],
        ['Review, revise and download', 'In <a href="/?tab=exports">Outputs</a>, choose <b>Review</b> on the latest cut. Pause on the frame, choose <b>Edit this moment</b> or mark a region, and describe the edit. Try “Change this caption to 4%.” Preview the change and select <b>Apply and render</b>. Watch and listen at 1× before approving. Open <b>Bộ đăng bài</b> to choose the caption and thumbnail and download the ZIP with the MP4.']
      ],
      example: 'Example request for Codex', button: 'Copy request', copied: 'Copied. Paste into Codex chat to start.',
      manual: 'Text selected. Use your device’s copy command.',
      missing: 'The workspace or preset is unavailable. Fill in the brackets before sending.',
      prompt: (folder, preset) => 'Use the THC CLI in workspace ' + (folder || '[THC workspace path]') + '. Edit only vid1.mp4 with script vid1.srt in [source folder], using preset ' + (preset || '[selected preset name]') + ' in 9:16. If demo footage is missing, keep the presenter and flag the line to record. Show the new MP4 in Outputs when done.'
    }
  };
  const current = () => copy[document.documentElement.lang] || copy.vi;
  const summary = guide.querySelector('summary');
  const content = guide.querySelector('.workflow-content');
  async function loadExample() {
    const field = content.querySelector('textarea');
    if (!field) return;
    const words = current();
    const button = content.querySelector('button');
    const status = content.querySelector('[role="status"]');
    const read = async path => {
      const response = await fetch(path);
      if (!response.ok) throw Error();
      return response.json();
    };
    button.disabled = true;
    status.textContent = '';
    const [workspace, library] = await Promise.allSettled([read('/api/state'), read('/api/library')]);
    if (!field.isConnected) return;
    const folder = workspace.value?.data_folder;
    const chosen = library.value?.selected_preset;
    const preset = chosen?.name && chosen.version ? chosen.name + '@' + chosen.version : '';
    field.value = words.prompt(folder, preset);
    if (!folder || !preset) status.textContent = words.missing;
    button.disabled = false;
  }
  function render() {
    const words = current();
    summary.innerHTML = '<strong>' + words.title + '</strong><span>' + words.route + '</span>';
    const example = '<div class="workflow-example"><label for="workflow-prompt">' + words.example +
      '</label><textarea id="workflow-prompt" readonly rows="4"></textarea><button type="button" class="soft">' +
      words.button + '</button><span role="status"></span></div>';
    content.innerHTML = '<ol>' + words.steps.map(([title, body], i) =>
      '<li><b>' + title + '</b><p>' + body + '</p>' + (i === 2 ? example : '') + '</li>').join('') + '</ol>';
    const field = content.querySelector('textarea');
    const status = content.querySelector('[role="status"]');
    field.value = words.prompt();
    content.querySelector('button').addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(field.value);
        status.textContent = words.copied;
      } catch {
        field.focus();
        field.select();
        status.textContent = words.manual;
      }
    });
    if (guide.open) loadExample();
  }
  render();
  guide.addEventListener('toggle', () => { if (guide.open) loadExample(); });
  window.addEventListener('thc:preset-selected', () => { if (guide.open) render(); });
  new MutationObserver(render).observe(document.documentElement, {attributes:true, attributeFilter:['lang']});
  function openLinkedGuide() {
    if (location.hash === '#huong-dan' || location.hash === '#workflow-prompt') guide.open = true;
    if (location.hash === '#workflow-prompt') content.querySelector('textarea').focus();
  }
  openLinkedGuide();
  window.addEventListener('hashchange', openLinkedGuide);
})();
