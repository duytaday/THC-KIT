(() => {
  'use strict';
  let snapshot = '';
  let resuming = false;
  const canResume = new Set(['RUNNING', 'PENDING', 'INTERRUPTED', 'COMPLETED_WITH_ISSUES']);
  const labels = {
    RUNNING: ['Đang dựng', 'Rendering'], RENDERING: ['Đang xuất', 'Encoding'],
    COMPLETED: ['Đã dựng xong', 'Rendered'], COMPLETED_WITH_ISSUES: ['Cần xử lý', 'Needs attention'],
    PENDING: ['Đang chờ', 'Queued'], INTERRUPTED: ['Đã gián đoạn', 'Interrupted'],
    ERROR: ['Có lỗi', 'Error'], BLOCKED: ['Cần xử lý', 'Blocked'], REVISE: ['Cần sửa', 'Revise'],
    READY: ['Đã duyệt', 'Approved'], NEEDS_REVIEW: ['Chờ duyệt', 'Needs review'],
    NEEDS_PICKUP: ['Cần bổ sung cảnh', 'Needs footage'], NEEDS_INPUT: ['Thiếu nguồn', 'Needs input'],
    DRAFT: ['Bản nháp', 'Draft'], REUSED_COMPLETED: ['Đã có bản xuất', 'Export available']
  };
  const english = () => localStorage.getItem('cutroom-language') === 'en';
  const t = (vi, en) => english() ? en : vi;
  const badge = status => {
    const tone = ['ERROR', 'BLOCKED'].includes(status) ? 'error' :
      ['RUNNING', 'RENDERING', 'PENDING'].includes(status) ? 'live' :
      ['READY', 'COMPLETED', 'REUSED_COMPLETED'].includes(status) ? 'good' : 'wait';
    const label = labels[status] || ['Xem chi tiết', 'See details'];
    return '<span class="thc-state thc-' + tone + '" title="' + esc(status) + '">' + label[Number(english())] + '</span>';
  };

  function episodeRow(episode, visibleExports) {
    const source = episode.job && state.assets?.[episode.job];
    const filename = source?.name || (episode.source_path || episode.recording || '').split(/[\\/]/).at(-1) || episode.episode_id;
    const outputs = episode.outputs || (episode.export_id ? { [episode.output_profile || '9:16']: episode } : {});
    const links = Object.entries(outputs).filter(([, out]) => visibleExports.has(out.export_id)).map(([profile, out]) =>
      '<button type="button" class="soft" data-review="' + esc(out.export_id) + '">' +
      t('Duyệt', 'Review') + ' ' + esc(profile) + '</button>'
    ).join('');
    const previews = (episode.preview_paths || []).filter(p => p.round).map(p =>
      '<a class="soft" href="/series.html?round=' + encodeURIComponent(p.round) +
      '" target="_blank" rel="noopener">A/B/C · ' + esc(p.role) + '</a>'
    ).join('');
    const pickups = (episode.pickups || []).map(note => '<li>' + esc(note) + '</li>').join('');
    const note = episode.error || episode.next_action || episode.issues?.join(' · ');
    const choices = (episode.decisions || []).map(d => '<li>' + esc(d.quote || d.role) +
      ' · ' + esc(d.component || d.fallback || d.role) + ' · ' + esc(d.why?.join(' ')) + '</li>').join('');
    return '<article class="thc-run-episode"><div class="thc-run-summary"><strong>' + esc(filename) +
      '</strong>' + badge(episode.status) + '</div>' +
      (pickups ? '<ul class="thc-pickups">' + pickups + '</ul>' : '') +
      ((links || previews) ? '<div class="thc-button-row">' + links + previews + '</div>' : '') +
      ((note || choices) ? '<details class="thc-run-notes"><summary>' + t('Chi tiết', 'Details') + '</summary>' +
      (note ? '<p>' + esc(note) + '</p>' : '') + (choices ? '<ul>' + choices + '</ul>' : '') + '</details>' : '') +
      '</article>';
  }

  function draw() {
    const page = document.getElementById('out');
    if (!page || typeof state === 'undefined') return;
    const runs = Object.values(state.auto_runs || {}).reverse();
    const running = resuming || state.auto_run_active === true;
    const visibleExports = new Set(distinctOutputVersions(state.exports || []).map(entry => entry.id));
    const signature = JSON.stringify([running, state.auto_run_active, english(), runs, [...visibleExports]]);
    if (signature === snapshot) return;
    snapshot = signature;
    let history = document.getElementById('headlessOutputs');
    let activity = document.getElementById('cutroomActivity');
    if (!history) {
      history = document.createElement('details');
      history.id = 'headlessOutputs';
      history.className = 'thc-run-history';
      page.append(history);
    }
    if (!activity) {
      activity = document.createElement('div');
      activity.id = 'cutroomActivity';
      activity.className = 'thc-activity';
      activity.setAttribute('role', 'status');
      page.querySelector('.sectionhead').after(activity);
    }
    history.hidden = !runs.length;
    activity.hidden = !running;
    activity.innerHTML = running ? '<span class="thc-activity-dot"></span><strong>' +
      t('Đang dựng video', 'Rendering video') + '</strong>' : '';
    const opened = new Set([...history.querySelectorAll('[data-run-id][open]')].map(item => item.dataset.runId));
    history.innerHTML = '<summary><span>' + t('Lịch sử dựng', 'Render history') +
      '</span><span class="thc-count">' + runs.length + '</span></summary><div class="thc-run-list">' +
      runs.map((run, index) => {
        const episodes = run.episodes || [];
        const resumable = typeof state.auto_run_active === 'boolean' &&
          (canResume.has(run.status) || episodes.some(e => e.draft || e.status === 'DRAFT'));
        return '<details class="thc-run" data-run-id="' + esc(run.id) + '"' +
          (opened.has(run.id) ? ' open' : '') + '><summary><span>' +
          (index ? t('Lượt ', 'Run ') + esc(run.id.slice(0, 8)) : t('Lượt mới nhất', 'Latest run')) +
          '</span>' + badge(run.status) + '</summary><div class="thc-run-content">' +
          (resumable ? '<button type="button" class="soft" data-resume-auto="' + esc(run.id) +
          '"' + (running ? ' disabled' : '') + '>' + t('Tiếp tục dựng', 'Resume render') + '</button>' : '') +
          episodes.map(episode => episodeRow(episode, visibleExports)).join('') + '</div></details>';
      }).join('') + '</div>';
  }

  document.addEventListener('click', async event => {
    const resume = event.target.closest('[data-resume-auto]');
    if (resume && !resuming) {
      resuming = true;
      draw();
      try {
        const result = await req('/api/headless', { action: 'resume', request: { run: resume.dataset.resumeAuto } });
        await refresh();
        notify(result.status === 'COMPLETED_WITH_ISSUES'
          ? t('Có tập cần xử lý. Xem lịch sử dựng.', 'Some episodes need attention. See render history.')
          : t('Đã tiếp tục lượt dựng.', 'Render resumed.'));
      } catch (error) {
        notify(error.message);
      } finally {
        resuming = false;
        draw();
      }
      return;
    }
  });

  setInterval(draw, 1000);
  document.addEventListener('DOMContentLoaded', () => {
    if (new URLSearchParams(location.search).get('tab') === 'exports') {
      document.querySelector('[data-tab="exports"]')?.click();
    }
    draw();
  });
})();

(() => {
  'use strict';
  let prior = '';
  let showArchived = false;
  let selectedTag = '';
  let activeProject = null;
  let mediaRole = 'broll';
  const labels = {
    finance: ['Tài chính', 'Finance'],
    'real-estate': ['Bất động sản', 'Real estate'],
    'ai-courses': ['Khóa học AI', 'AI courses'],
    insurance: ['Bảo hiểm', 'Insurance'],
    logistics: ['Logistics', 'Logistics'],
    knowledge: ['Chia sẻ kiến thức', 'Knowledge sharing'],
    'self-development': ['Phát triển bản thân', 'Personal development'],
  };
  const roleLabels = {
    broll: ['B-roll', 'B-roll'], logo: ['Logo', 'Logo'], poster: ['Poster', 'Poster'],
    'logo-animation': ['Logo động', 'Logo animation'],
  };
  const tagName = key => t(...labels[key]);
  const tagsFor = name => (state.project_tags?.[name] || []).filter(key => key in labels);
  const scopedAssets = name => Object.values(state.assets || {}).filter(a => a.project_collection === name);
  const tagField = (chosen = []) =>
    '<details class="thc-tag-picker"><summary>' + t('Tag dựng (tùy chọn)', 'Editing tags (optional)') +
    '</summary><fieldset class="thc-tag-field" aria-label="' + t('Tag dựng', 'Editing tags') + '">' +
    Object.keys(labels).map(key => '<label><input type="checkbox" name="editingTag" value="' + key + '"' +
      (chosen.includes(key) ? ' checked' : '') + '> ' + tagName(key) + '</label>').join('') +
    '</fieldset></details>';
  const nameOf = job => job.label || state.assets[job.id]?.name || job.id;
  const en = () => localStorage.getItem('cutroom-language') === 'en';
  const t = (vi, english) => en() ? english : vi;
  function projectName(name) {
    return name || t('Chưa xếp dự án', 'Unassigned');
  }

  function projectTags(name) {
    const tags = tagsFor(name);
    return tags.length ? '<span class="thc-tag-list">' +
      tags.map(key => '<span>' + tagName(key) + '</span>').join('') + '</span>' : '';
  }

  function projectLibrary(name) {
    const assets = scopedAssets(name).filter(asset => asset.project_role === mediaRole);
    const jobs = Object.values(state.jobs).filter(job => job.collection === name && !job.archived);
    const isImage = ['logo', 'poster'].includes(mediaRole);
    const canApply = assets.length && jobs.length && ['logo','logo-animation'].includes(mediaRole);
    const accept = isImage ? '.png,.jpg,.jpeg' : '.mp4,.mov,.m4v,.mkv,.webm';
    dialog(t('Thư viện', 'Library') + ' · ' + name,
      '<div id="projectLibrary" data-project="' + esc(name) + '">' +
      '<div class="thc-media-nav" role="group" aria-label="' + t('Loại tư liệu', 'Media type') + '">' +
      Object.entries(roleLabels).map(([key, label]) => '<button class="soft" type="button" aria-pressed="' +
        (key === mediaRole) + '" data-thc-media-role="' + key + '">' + t(...label) + '</button>').join('') +
      '</div><form id="thcProjectMediaForm" class="thc-project-form">' +
      '<input type="hidden" name="role" value="' + mediaRole + '">' +
      '<label>' + t('Chọn tệp', 'Choose files') +
      '<input name="files" type="file" multiple required accept="' + accept + '"></label>' +
      '<button class="primary" type="submit">' + t('Thêm vào thư viện', 'Add to library') + '</button></form>' +
      (canApply ? '<label>' + t('Bản quay dùng branding', 'Recording for branding') +
        '<select id="thcBrandTarget">' + jobs.map(job =>
          '<option value="' + esc(job.id) + '">' + esc(nameOf(job)) + '</option>').join('') + '</select></label>' : '') +
      '<p id="thcProjectLibraryStatus" role="status" class="thc-library-status"></p>' +
      (assets.length ? '<ul class="thc-project-media-list">' + assets.map(asset =>
        '<li class="thc-project-media">' + thumb(asset) + '<span>' + esc(asset.name) + '</span>' +
        '<button class="textbtn" type="button" data-project-preview="' + esc(asset.id) + '">' +
        t('Xem', 'Preview') + '</button>' +
        (canApply ? '<button class="soft" type="button" data-project-brand="' + esc(asset.id) + '">' +
          t('Sử dụng', 'Use') + '</button>' : '') + '</li>').join('') + '</ul>' :
        '<p class="project-empty">' + t('Chưa có tư liệu loại này.', 'No media of this type yet.') + '</p>') + '</div>');
  }

  function showProjectDetail(jobs, archived) {
    const name = activeProject;
    const scope = esc(name);
    const showingArchivedSources = el('sourceVisibility').value === 'archived';
    const hasArchivedSources = jobs.some(job => (job.collection || '') === name && job.archived);
    const canAssign = name && !archived.has(name) && jobs.some(job => job.collection !== name && !job.archived);
    const scopedJobs = jobs.filter(job => (job.collection || '') === name
      && Boolean(job.archived) === showingArchivedSources);
    const canImport = !showingArchivedSources && !archived.has(name);
    const menu = [
      name && '<button class="textbtn" type="button" data-thc-project-library="' + scope + '">' +
        t('Tư liệu dự án', 'Project media') + '</button>',
      canAssign && '<button class="textbtn" type="button" data-thc-assign>' +
        t('Chuyển video vào đây', 'Move videos here') + '</button>',
      name && '<button class="textbtn" type="button" data-thc-project-manage="' + scope + '">' +
        (archived.has(name) ? t('Đổi tên hoặc khôi phục', 'Rename or restore') :
                              t('Đổi tên hoặc lưu trữ', 'Rename or archive')) + '</button>',
      hasArchivedSources && '<button class="textbtn" type="button" data-thc-toggle-source-archive>' +
        (showingArchivedSources ? t('Video đang dùng', 'Active videos') :
                                  t('Video đã lưu trữ', 'Archived videos')) + '</button>',
    ].filter(Boolean);
    return '<button class="textbtn thc-project-back" type="button" data-thc-project-back>← ' +
      t('Dự án', 'Projects') + '</button><div class="thc-project-head thc-project-detail">' +
      '<div><h1 id="projectTitle" tabindex="-1">' + esc(projectName(name)) + '</h1>' +
      '<small class="thc-project-count">' + scopedJobs.length + ' ' +
      (showingArchivedSources ? t('video đã lưu trữ', 'archived videos') : t('video', 'videos')) + '</small>' +
      projectTags(name) + '</div><div class="thc-project-actions">' +
      (canImport ? '<button class="primary importAction" type="button">＋ ' + t('Thêm video', 'Add videos') + '</button>' : '') +
      '<button class="soft" type="button" data-thc-project-outputs="' + scope + '">' +
        t('Bản xuất', 'Outputs') + '</button>' +
      (menu.length ? '<details class="thc-project-more"><summary>' +
        t('Tùy chọn', 'Options') + '</summary><div>' + menu.join('') + '</div></details>' : '') +
      '</div></div>';
  }

  function projects() {
    const panel = el('thcProjects');
    if (!panel || !state.jobs) return;
    const jobs = Object.values(state.jobs);
    const archived = new Set(state.archived_projects || []);
    const groups = new Map((state.projects || []).map(name => [name, []]));
    for (const job of jobs) {
      const key = job.collection || '';
      if (!groups.has(key)) groups.set(key, []);
      if (!job.archived) groups.get(key).push(job);
    }
    if (activeProject !== null && !groups.has(activeProject)) activeProject = null;
    el('projectWorkspace').classList.toggle('hidden', activeProject === null);
    const signature = JSON.stringify([en(), activeProject, el('sourceVisibility').value, showArchived, selectedTag,
      state.projects, state.project_tags, state.archived_projects,
      jobs.map(j => [j.id, j.label, j.collection, j.archived]), state.exports?.length,
      Object.values(state.assets || {}).filter(a=>a.project_role === 'poster').map(a=>[a.id,a.project_collection])]);
    if (signature === prior) return;
    prior = signature;
    if (activeProject !== null) {
      const expandedOptions = Boolean(panel.querySelector('.thc-project-more[open]'));
      panel.innerHTML = showProjectDetail(jobs, archived);
      if (expandedOptions) panel.querySelector('.thc-project-more')?.setAttribute('open', '');
      return;
    }

    const cards = [...groups].filter(([name]) => name && archived.has(name) === showArchived &&
      (!selectedTag || tagsFor(name).includes(selectedTag)))
      .sort(([a], [b]) => a.localeCompare(b, 'vi')).map(([name, recordings]) => {
        const ids = new Set(recordings.map(job => job.id));
        const exports = latestOutputs((state.exports || []).filter(item => ids.has(item.job)));
        const cover = scopedAssets(name).filter(a=>a.project_role === 'poster').at(-1) ||
          state.assets[exports.at(-1)?.job || recordings[0]?.id];
        return '<article class="thc-project-card"><button type="button" class="soft thc-project" data-thc-project="' +
          esc(name) + '">' + (cover ? thumb(cover) : '') + '<span class="thc-project-text"><strong>' + esc(name) +
          '</strong><small>' + recordings.length + ' ' + t('video', 'videos') +
          (exports.length ? ' · ' + exports.length + ' ' + t('bản xuất', 'exports') : '') +
          '</small>' + projectTags(name) +
          '</span><span class="thc-project-arrow" aria-hidden="true">›</span></button></article>';
      }).join('');
    const filtersOpen = Boolean(panel.querySelector('.thc-project-filters[open]'));
    const hasTags = [...groups.keys()].some(name => tagsFor(name).length);
    const unassigned = groups.get('') || [];
    panel.innerHTML = '<div class="thc-project-head"><h1 id="projectTitle" tabindex="-1">' +
      t('Dự án', 'Projects') + '</h1><button type="button" class="primary" data-thc-new-project>＋ ' +
      t('Tạo dự án', 'New project') + '</button></div>' +
      (hasTags || archived.size ? '<details class="thc-project-filters"' + (filtersOpen ? ' open' : '') +
        '><summary>' + t('Bộ lọc', 'Filters') + (selectedTag ? ' · ' + tagName(selectedTag) : '') +
        (showArchived ? ' · ' + t('Đã lưu trữ', 'Archived') : '') + '</summary><div>' +
        (hasTags ? '<label>' + t('Tag dựng', 'Editing tag') + '<select id="thcTagFilter">' +
          '<option value="">' + t('Tất cả', 'All') + '</option>' + Object.keys(labels).map(key =>
          '<option value="' + key + '"' + (selectedTag === key ? ' selected' : '') + '>' + tagName(key) +
          '</option>').join('') + '</select></label>' : '') +
        (archived.size ? '<button type="button" class="soft" aria-pressed="' + showArchived +
          '" data-thc-project-archive-view>' + (showArchived ? t('Xem dự án đang dùng', 'View active projects') :
            t('Xem dự án đã lưu trữ', 'View archived projects')) + '</button>' : '') + '</div></details>' : '') +
      (cards ? '<div class="thc-project-grid">' + cards + '</div>' :
        '<p class="project-empty">' + t('Chưa có dự án trong mục này.', 'No projects in this view.') + '</p>') +
      (!showArchived && !selectedTag && groups.has('') ? '<button type="button" class="soft thc-unassigned" data-thc-project="">' +
        t('Bản quay chưa xếp dự án', 'Unassigned recordings') + ' <small>' + unassigned.length +
        '</small><span aria-hidden="true">›</span></button>' : '');
  }

  function filterProject(project, {record = null, visibility = 'active'} = {}) {
    if (!allowChange()) return;
    touched.clear();
    activeProject = project;
    el('sourceSearch').value = '';
    el('sourceStatus').value = '';
    selectCollection(el('sourceCollection'), project);
    el('sourceVisibility').value = visibility;
    Object.assign(libraryValues, {sourceSearch:'', sourceStatus:'', sourceCollection:el('sourceCollection').value, sourceVisibility:visibility});
    tab('workspace');
    changeSelection(record ? [record] : []);
    projects();
    el('projectTitle')?.focus();
  }

  document.addEventListener('thc:locate-source', event => {
    const {id} = event.detail;
    const job = state.jobs[id];
    if (job) filterProject(job.collection || '', {record:id, visibility:job.archived ? 'archived' : 'active'});
  });

  document.addEventListener('change', event => {
    const input = event.target;
    if (input.id === 'thcTagFilter') {
      selectedTag = input.value;
      projects();
      el('thcTagFilter')?.focus();
    }
  });

  document.addEventListener('click', async event => {
    const library = event.target.closest('[data-thc-project-library]');
    if (library) {
      mediaRole = library.dataset.mediaRole || 'broll';
      projectLibrary(library.dataset.thcProjectLibrary);
      return;
    }
    const category = event.target.closest('[data-thc-media-role]');
    if (category) {
      mediaRole = category.dataset.thcMediaRole;
      projectLibrary(el('projectLibrary').dataset.project);
      el('projectLibrary').querySelector('[aria-pressed=true]')?.focus();
      return;
    }
    const mediaButton = event.target.closest('[data-project-preview],[data-project-brand]');
    if (mediaButton) {
      const name = el('projectLibrary').dataset.project;
      const asset = state.assets[mediaButton.dataset.projectPreview || mediaButton.dataset.projectBrand];
      if (!asset || asset.project_collection !== name) return;
      if (mediaButton.dataset.projectPreview) {
        const path = '/assets/' + encodeURIComponent(asset.id) + '/media';
        dialog(asset.name, (asset.kind === 'graphic' ? '<img class="thc-project-preview" alt="' + esc(asset.name) +
          '" src="' + path + '">' : '<video controls playsinline src="' + path + '"></video>') +
          '<button type="button" class="soft" data-thc-project-library="' + esc(name) +
          '" data-media-role="' + mediaRole + '">' +
          t('Về thư viện', 'Back to library') + '</button>');
        return;
      }
      const id = el('thcBrandTarget')?.value;
      const job = state.jobs[id];
      if (!job || job.collection !== name) return;
      const field = asset.project_role === 'logo' ? 'brand_logo' : 'brand_clip';
      const message = el('thcProjectLibraryStatus');
      mediaButton.disabled = true;
      try {
        await req('/api/update', {ids:[id], changes:{[field]:asset.id}, revisions:{[id]:job.revision}});
        await refresh();
        message.textContent = t('Đã gán cho lượt dựng tiếp theo.', 'Assigned for the next render.');
      } catch (error) { message.textContent = error.message; }
      finally { mediaButton.disabled = false; }
      return;
    }
    const filter = event.target.closest('[data-thc-project],[data-thc-project-back]');
    if (filter) { filterProject(filter.hasAttribute('data-thc-project-back') ? null : filter.dataset.thcProject); return; }
    if (event.target.closest('[data-thc-toggle-source-archive]')) {
      filterProject(activeProject, {visibility:el('sourceVisibility').value === 'archived' ? 'active' : 'archived'});
      return;
    }
    if (event.target.closest('[data-thc-project-archive-view]')) {
      showArchived = !showArchived;
      projects();
      return;
    }
    const projectOutputs = event.target.closest('[data-thc-project-outputs]');
    if (projectOutputs) {
      if (!allowChange()) return;
      selectCollection(el('exportProject'), projectOutputs.dataset.thcProjectOutputs);
      el('exportSource').value = '';
      el('exportHistory').value = 'latest';
      tab('exports');
      drawExports();
      return;
    }
    const manage = event.target.closest('[data-thc-project-manage]');
    if (manage) {
      const name = manage.dataset.thcProjectManage;
      const archived = (state.archived_projects || []).includes(name);
      dialog(t('Quản lý dự án', 'Manage project'),
        '<form id="thcManageProjectForm" data-project="' + esc(name) + '">' +
        '<label for="thcRenameProject">' + t('Tên dự án', 'Project name') + '</label>' +
        '<input id="thcRenameProject" name="project" maxlength="80" required value="' + esc(name) + '">' + tagField(tagsFor(name)) +
        '<p role="status"></p><div class="dialogactions"><button class="primary" type="submit" value="rename">' +
        t('Lưu thay đổi', 'Save changes') + '</button><button class="soft" type="submit" value="' +
        (archived ? 'restore' : 'archive') + '">' + (archived ? t('Khôi phục', 'Restore') : t('Lưu trữ', 'Archive')) +
        '</button></div></form>');
      return;
    }
    if (event.target.closest('[data-thc-new-project]')) {
      dialog(t('Tạo dự án', 'New project'),
        '<form id="thcNewProjectForm"><label for="thcNewProjectName">' + t('Tên dự án', 'Project name') +
        '</label><input id="thcNewProjectName" name="project" maxlength="80" required autofocus>' +
        '<details class="thc-project-type"><summary>' + t('Thể loại dựng', 'Editing category') +
        '</summary>' + tagField() + '</details>' +
        '<p role="status"></p><button type="submit" class="primary">' +
        t('Tạo dự án', 'Create project') + '</button></form>');
      return;
    }
    if (!event.target.closest('[data-thc-assign]')) return;
    const jobs = Object.values(state.jobs || {}).filter(job => !job.archived && job.collection !== activeProject);
    const checks = jobs.map(job => '<label class="thc-project-check"><input type="checkbox" name="recording" value="' +
      esc(job.id) + '"><span>' + esc(nameOf(job)) +
      (job.collection ? ' · ' + esc(job.collection) : '') + '</span></label>').join('');
    dialog(t('Gán bản quay', 'Assign recordings') + ' · ' + activeProject,
      '<form id="thcProjectForm"><input type="hidden" name="project" value="' + esc(activeProject) + '">' +
      '<fieldset><legend>' + t('Chọn bản quay', 'Choose recordings') + '</legend><div class="thc-project-checks">' +
      checks + '</div></fieldset><p role="status" id="thcProjectFormStatus"></p><button type="submit" class="primary">' +
      t('Gán vào dự án', 'Assign to project') + '</button></form>');
  });

  document.addEventListener('submit', async event => {
    const form = event.target;
    if (form.id === 'thcProjectMediaForm') {
      event.preventDefault();
      const name = el('projectLibrary').dataset.project;
      const role = form.elements.role.value;
      const kind = ['logo','poster'].includes(role) ? 'graphic' : 'reference';
      const button = form.querySelector('button[type=submit]');
      button.disabled = true;
      const errors = [];
      try {
        for (const file of form.elements.files.files) {
          const query = new URLSearchParams({kind, name:file.name, collection:name, project_role:role});
          try {
            const result = await req('/api/import?' + query, file, true);
            if (result.duplicate) errors.push(t('Bỏ qua video trùng: ', 'Skipped identical video: ') + result.name);
            else if (result.name && result.name !== file.name) errors.push(
              t('Đã đổi tên thành ', 'Renamed to ') + result.name);
          }
          catch (error) { errors.push(file.name + ': ' + error.message); }
        }
        await refresh();
        projects();
        projectLibrary(name);
        el('thcProjectLibraryStatus').textContent = errors.join(' · ') || t('Đã thêm tư liệu.', 'Media added.');
      } catch (error) { el('thcProjectLibraryStatus').textContent = error.message; }
      finally { button.disabled = false; }
      return;
    }
    if (form.id === 'thcManageProjectForm') {
      event.preventDefault();
      const button = event.submitter || form.querySelector('button');
      const project = form.dataset.project;
      const action = button.value;
      const change = action === 'rename'
        ? {name: new FormData(form).get('project').trim(), tags: new FormData(form).getAll('editingTag')}
        : {archived: action === 'archive'};
      button.disabled = true;
      try {
        const result = await req('/api/projects/update', {project, ...change});
        document.getElementById('modal').close();
        await refresh();
        showArchived = result.archived;
        filterProject(result.archived ? null : result.name);
      } catch (error) {
        form.querySelector('[role=status]').textContent = error.message;
      } finally { button.disabled = false; }
      return;
    }
    if (form.id === 'thcNewProjectForm') {
      event.preventDefault();
      const name = new FormData(form).get('project').trim();
      const button = form.querySelector('button[type=submit]');
      const message = form.querySelector('[role=status]');
      if (!name) { message.textContent = t('Nhập tên dự án.', 'Enter a project name.'); return; }
      button.disabled = true;
      try {
        const project = await req('/api/projects', {name, tags: new FormData(form).getAll('editingTag')});
        await refresh();
        showArchived = false;
        selectedTag = '';
        document.getElementById('modal').close();
        filterProject(project.name);
        notify(t('Đã tạo dự án.', 'Project created.'));
      } catch (error) {
        message.textContent = error.message;
      } finally { button.disabled = false; }
      return;
    }
    if (form.id !== 'thcProjectForm') return;
    event.preventDefault();
    const data = new FormData(form);
    const collection = data.get('project').trim();
    const ids = data.getAll('recording');
    const info = form.querySelector('[role=status]');
    if (!collection || !ids.length) {
      info.textContent = t('Nhập tên dự án và chọn ít nhất một bản quay.', 'Enter a name and select at least one recording.');
      return;
    }
    const button = form.querySelector('button[type=submit]');
    button.disabled = true;
    const failures = [];
    for (const id of ids) {
      try { await req('/api/source-organize', {id, collection}); }
      catch (error) { failures.push(nameOf(state.jobs[id]) + ': ' + error.message); }
    }
    try {
      await refresh();
      if (failures.length) info.textContent = failures.join(' · ');
      else {
        document.getElementById('modal').close();
        filterProject(collection);
        notify(t('Đã lưu dự án.', 'Project saved.'));
      }
    } catch (error) {
      info.textContent = error.message;
    } finally { button.disabled = false; }
  });

  setInterval(projects, 1000);
  document.addEventListener('DOMContentLoaded', projects);
})();
