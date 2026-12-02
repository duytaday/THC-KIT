(()=>{'use strict';let state={},library={};const $=id=>document.getElementById(id),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(url,data){const r=await fetch(url,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Cutroom-Key':state.key},body:JSON.stringify(data)});const d=await r.json();if(!r.ok)throw Error(d.error||'Request failed');return d;}
const packDescriptions = {
  'Finance Style 1': {
    use: 'Giúp người xem tự tính',
    detail: 'Bảng tính là hình chính. Cho người xem thấy số đầu vào, từng bước và kết quả. Người nói ở góc khung hình.',
    example: 'Đặt giá ban đầu vào bảng, thêm mức tăng theo năm rồi hiện giá sau 10 năm. Chọn cách này khi kịch bản có đủ dữ liệu để tính.',
  },
  'Finance Style 2': {
    use: 'Theo lời giảng hoặc thao tác thật',
    detail: 'Người nói là hình chính. Thẻ số liệu xuất hiện khi con số được nhắc đến.',
    example: 'Giữ người nói trong khung. Khi đọc kết quả, hiện một thẻ có giá ban đầu, mức tăng mỗi năm, số năm và giá cuối để người xem tự tính lại.',
  },
  'Finance Style 3 · Người Cầm Tiền': {
    use: 'Kể chuyện tiền bạc qua đời sống',
    detail: 'Mở bằng một tình huống cụ thể như đi chợ hoặc gửi tiền. Dùng biểu đồ khi cần giải thích điều vừa xảy ra.',
    example: 'Bắt đầu bằng cảnh chọn hàng ở siêu thị. Khi lời kể nhắc đến sức mua, đặt hai thanh cạnh nhau để người xem thấy cùng số tiền mua được bao nhiêu.',
  },
};

function displayStyleName(styleId, fallback) {
  const pack = library.style_packs?.find(item => item.style === styleId);
  return pack?.name === 'Finance Style 3 · Người Cầm Tiền' ? 'Style Pack 3 · Người Cầm Tiền' : fallback;
}

function packCard(pack) {
  const name = esc(displayStyleName(pack.style, pack.name));
  const canUse = pack.runtime_ready;
  const selected = canUse && library.selected_preset?.style === pack.style && library.selected_preset.version === pack.version;
  const preview = pack.preview ? `<button type="button" class="pack-preview" aria-label="Xem thử ${name}" aria-pressed="false">
      <video muted playsinline loop preload="none" poster="${esc(pack.preview)}.jpg" data-src="${esc(pack.preview)}.mp4" aria-hidden="true"></video>
      <img class="pack-poster" src="${esc(pack.preview)}.jpg" alt="">
      <span class="pack-play" aria-hidden="true"></span></button>`
    : '<div class="pack-preview-empty">Chưa có video mẫu cho phiên bản này.</div>';
  const description = packDescriptions[pack.name];
  return `<article class="pack-card">
    ${preview}<div class="pack-info"><h3>${name}</h3>
    ${description ? `<strong>${esc(description.use)}</strong><p>${esc(description.detail)}</p>` : ''}
    <button type="button" class="soft pack-choose" data-style="${esc(pack.style)}" data-version="${esc(pack.version)}"
      ${selected ? 'disabled aria-current="true"' : canUse ? '' : 'disabled'}>${selected ? 'Đang dùng' : canUse ? 'Dùng mẫu' : 'Cần trình dựng'}</button></div></article>`;
}

function bindPreviews() {
  let current = null;
  const hover = matchMedia('(any-hover: hover)');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  for (const trigger of document.querySelectorAll('.pack-preview')) {
    const card = trigger.closest('.pack-card');
    const video = trigger.querySelector('video');
    const idleLabel = trigger.getAttribute('aria-label');
    let requested = false;
    let hoverStarted = false;
    function stop() {
      requested = false;
      hoverStarted = false;
      video.pause();
      if (video.readyState) video.currentTime = 0;
      trigger.setAttribute('aria-pressed', 'false');
      trigger.setAttribute('aria-label', idleLabel);
      if (current === stop) current = null;
    }
    function start(fromHover) {
      if (requested) return;
      if (current) current();
      current = stop;
      requested = true;
      hoverStarted = fromHover;
      if (!video.hasAttribute('src')) video.src = video.dataset.src;
      trigger.setAttribute('aria-pressed', 'true');
      trigger.setAttribute('aria-label', idleLabel.replace('Xem thử', 'Dừng xem thử'));
      video.play().catch(() => { if (requested && video.paused) stop(); });
    }
    card.addEventListener('pointerenter', event => {
      if (event.pointerType !== 'touch' && hover.matches && !reduced.matches) start(true);
    });
    card.addEventListener('pointerleave', () => { if (hoverStarted) stop(); });
    trigger.addEventListener('click', () => { if (requested) stop(); else start(false); });
    trigger.addEventListener('blur', stop);
    video.addEventListener('error', () => {
      stop();
      $('libraryStatus').textContent = 'Không mở được video mẫu. Bạn vẫn có thể chọn style.';
    });
  }
  return () => { if (current) current(); };
}
let stopPreview = () => {};
document.addEventListener('visibilitychange', () => { if (document.hidden) stopPreview(); });
async function reload() {
  state = await api('/api/state');
  library = await api('/api/library');
  stopPreview();
  const packs = library.style_packs || [];
  const cards = packs.map(packCard).join('');
  const comparable = packs.filter(pack => packDescriptions[pack.name]?.example);
  const compareOpen = $('packComparison')?.open;
  const comparison = comparable.length < 2 ? '' : `<details class="pack-comparison" id="packComparison" ${compareOpen ? 'open' : ''}>
    <summary>So cách dựng trên cùng một câu thoại</summary>
    <p>“Cùng một số tiền, sau 10 năm mình còn mua được gì?”</p>
    <dl>${comparable.map(pack => `<div><dt>${esc(displayStyleName(pack.style, pack.name))}</dt>
      <dd>${esc(packDescriptions[pack.name].example)}</dd></div>`).join('')}</dl>
  </details>`;
  $('libraryItems').innerHTML = `<section class="pack-gallery"><h2>Style pack${packs.length ? ` (${packs.length})` : ''}</h2>
    <div class="pack-list">${cards || '<p>Thêm một preset JSON để bắt đầu.</p>'}</div>${comparison}</section>`;
  stopPreview = bindPreviews();
  const advanced = $('libraryAdvanced');
  advanced.querySelector('#navyDevelopmentStyle')?.remove();
  if (library.development_style) {
    const navy = document.createElement('details');
    navy.id = 'navyDevelopmentStyle';
    const summary = document.createElement('summary');
    summary.textContent = 'QTC Navy Editorial · bản thử nghiệm CLI';
    const description = document.createElement('p');
    const style = library.development_style;
    description.textContent = 'Bản gốc ' + style.id.split('@').pop() + (style.candidate ? ' · Đang thử ' + style.candidate.split('@').pop() : '') + ' · ' + style.canvas.join(' × ');
    if (style.chosen) description.textContent += ' · Đã chọn ' + style.chosen.split('@').pop();
    const command = document.createElement('code');
    command.textContent = 'thc navy ingest tap-moi --style ' + (style.chosen || style.candidate || style.id) + ' --recording recording.mp4 --srt loi-thoai.srt --episode tap-moi';
    const select = document.createElement('select');
    select.setAttribute('aria-label','Chọn template cho CLI');
    for (const id of [...style.versions,...(style.templates || [])]) select.add(new Option(id,id));
    select.value = style.chosen || style.candidate || style.id;
    select.addEventListener('change', () => {
      command.textContent = 'thc navy ingest tap-moi --style ' + select.value + ' --recording recording.mp4 --srt loi-thoai.srt --episode tap-moi';
    });
    navy.append(summary,description,select,command);
    advanced.append(navy);
  }
  const extraOpen = $('libraryExtra')?.open;
  advanced.querySelector('#libraryExtra')?.remove();
  const packIds = new Set(packs.map(pack => pack.style));
  const aliases = { 'Người Cầm Tiền': 'Finance Style 3 · Người Cầm Tiền', 'Finance Style 2 · Demo Safe': 'Finance Style 2' };
  const other = Object.values(library.presets || {}).filter(style => !packIds.has(style.id) &&
    !(style.series === 'QuanTechCap Finance' && style.creator === 'quantechcap' &&
      packs.some(pack => pack.name === aliases[style.name])));
  if (other.length) {
    const extra = document.createElement('details');
    extra.id = 'libraryExtra';
    extra.open = !!extraOpen;
    extra.innerHTML = '<summary>Preset bổ sung</summary>' + other.map(style => {
      const v = [...style.versions].sort((a, b) => b.version - a.version)[0];
      if (!v) return '';
      const canUse = v.runtime_ready ?? !v.workflow;
      const selected = canUse && library.selected_preset?.style === style.id && library.selected_preset.version === v.version;
      return `<div class="library-choice"><span>${esc(style.name)}</span><button class="soft pack-choose"
        data-style="${esc(style.id)}" data-version="${esc(v.version)}" ${selected || !canUse ? 'disabled' : ''}>${selected ? 'Đang dùng' : canUse ? 'Dùng mẫu' : 'Cần trình dựng'}</button></div>`;
    }).join('');
    advanced.append(extra);
  }
  advanced.querySelector('#libraryRuntime')?.remove();
  const runtime = document.createElement('section');
  runtime.id = 'libraryRuntime';
  runtime.innerHTML = `<h2>Trình dựng và kết nối</h2>${(library.components?.providers || []).map(p =>
    `<p>${esc(p.name || p.id)} · ${esc(p.runtime.status)} · ${esc(p.runtime.available ? 'Có runtime; mỗi scene vẫn cần render và review' : p.runtime.reason || p.runtime.missing?.join(', ') || 'Chưa cấu hình renderer')}</p>`).join('')}`;
  advanced.append(runtime);
  document.querySelectorAll('[data-style]').forEach(button => {
    button.onclick = async () => {
      try {
        const result = await api('/api/library/choose', {style: button.dataset.style, version: Number(button.dataset.version)});
        await reload();
        $('libraryStatus').textContent = 'Đã chọn ' + displayStyleName(result.style, result.name) + ' v' + result.version + '. CLI và UI đọc cùng workspace.';
      } catch (error) { $('libraryStatus').textContent = error.message; }
    };
  });

}
$('addLibrary').onclick=()=>$('libraryFile').click();$('libraryFile').onchange=async()=>{try{const f=$('libraryFile').files[0];if(!f)return;const d=JSON.parse(await f.text());const kind=d.format?.includes('component')?'component':d.format?.includes('template')?'template':'preset';const r=await api('/api/library/import',{document:d,kind});await reload();$('libraryStatus').textContent='Đã nhập '+r.name+' v'+r.version+'. Không tự bắt đầu train hoặc duyệt master.';}catch(e){$('libraryStatus').textContent=e.message;}};
async function components(){const old=document.getElementById('personalComponents');if(old)old.remove();const section=document.createElement('section');section.id='personalComponents';section.innerHTML=`<h2>Component của bạn</h2>${Object.values(library.personal_components||{}).map(c=>`<p>${esc(c.name)} · ${esc(c.role)} <button class="soft" data-component="${c.id}">${library.selected_components.includes(c.id)?'Đã ưu tiên':'Ưu tiên nguồn này'}</button></p>`).join('')||'<p>Chưa có thành phần.</p>'}`;$('libraryItems').append(section);const form=document.createElement('details');form.innerHTML=`<summary>Thêm thành phần từ Dự án</summary><form id="addComponentForm"><label>Nguồn đã thêm<select id="libraryAsset" required>${Object.values(state.assets||{}).filter(a=>['reference','graphic','music'].includes(a.kind)).map(a=>`<option value="${a.id}">${esc(a.name)} · ${esc(a.kind)}</option>`).join('')}</select></label><label>Tên component<input id="libraryName" required maxlength="140"></label><label>Vai trò<select id="libraryRole"><option value="broll">B-roll minh họa</option><option value="image">Ảnh minh họa</option><option value="logo">Logo</option><option value="music">Nhạc</option></select></label><label>Từ khóa nội dung, ngăn bằng dấu phẩy<input id="libraryTags"></label><label><input id="libraryPermission" type="checkbox" required> Tôi có quyền dùng nguồn trong video xuất</label><label>Căn cứ quyền sử dụng<input id="libraryEvidence" required maxlength="1000"></label><button type="submit" class="soft">Lưu component</button><p>Demo thao tác cần target, contact và result trong công cụ nâng cao. Minh họa không thay bằng chứng thao tác.</p></form>`;section.append(form);$('addComponentForm').onsubmit=async e=>{e.preventDefault();try{const r=await api('/api/library/import',{kind:'component',document:{asset:$('libraryAsset').value,name:$('libraryName').value,role:$('libraryRole').value,tags:$('libraryTags').value.split(',').map(t=>t.trim()).filter(Boolean),output_permission:$('libraryPermission').checked,permission_evidence:$('libraryEvidence').value}});await reload();$('libraryStatus').textContent='Đã lưu '+r.name+'. CLI và UI cùng sử dụng nguồn này khi phù hợp scene.';}catch(error){$('libraryStatus').textContent=error.message;}};section.querySelectorAll('[data-component]').forEach(b=>b.onclick=async()=>{try{await api('/api/library/choose',{component:b.dataset.component});library=await api('/api/library');await components();$('libraryStatus').textContent='Đã ưu tiên nguồn phù hợp. Runtime, quyền và nội dung vẫn được kiểm tra trước khi dựng.';}catch(e){$('libraryStatus').textContent=e.message;}});}
const originalReload=reload;reload=async()=>{await originalReload();await components();};reload().catch(e=>$('libraryStatus').textContent=e.message);
})();
import('/feature-help.js');
