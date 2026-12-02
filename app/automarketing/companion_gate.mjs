// AutoMarketing receipts are read from the workspace owning this calendar.
import {execFile} from 'node:child_process';
import {createHash} from 'node:crypto';
import {createReadStream} from 'node:fs';
import {readFile} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

function denied(reason) { throw new Error('AutoCheck: ' + reason); }
async function hashFile(file) {
  const hash = createHash('sha256');
  for await (const chunk of createReadStream(file)) hash.update(chunk);
  return hash.digest('hex');
}
const safe = /^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$/;
const members = new Set(['package.json','autocontent.json','storyboard.json','post-copy.json','video.mp4',
                         'thumbnail.jpg','qa.json','captions.srt','post.txt','design.jpg','design.png']);
export const autoCheckVersion = 1;

async function verifyNativeNews(post, file, target, submitting) {
  const root = fileURLToPath(new URL('../', import.meta.url));
  if (path.relative(path.join(root, 'state', 'posting-calendar.json'), file) !== '') return;
  if (!/^QTC-AC-[a-f0-9]{16}$/.test(post.id) && !post.marketNews && !post.targets?.some(t => t.marketNews)) return;
  const config = JSON.parse(await readFile(new URL('./automarketing-grader.json', import.meta.url), 'utf8'));
  const args = ['-X','utf8','-B','-m','automarketing.news_audit',root];
  const result = await new Promise((resolve, reject) => {
    const child = execFile(config.pythonExecutable, args, {cwd: path.dirname(config.graderDirectory),
      windowsHide: true, timeout: 60_000, maxBuffer: 512 * 1024}, (error, stdout) => {
      if (error) reject(new Error('AutoCheck: bộ kiểm bản tin không chạy được. Kiểm lại cấu hình cục bộ.'));
      else resolve(stdout);
    });
    child.stdin.on('error', reject);
    child.stdin.end(JSON.stringify({post, target_id: target?.id, submitting}));
  });
  const verdict = JSON.parse(result);
  if (!['PASS','NOT_APPLICABLE'].includes(verdict.decision)) {
    const issue = verdict.feedback?.[0];
    denied(issue ? issue.team + ' · ' + issue.rule + ' · ' + issue.fix : 'Bản tin cần sửa.');
  }
}

export async function verifyAutoCheck(post, file, target, submitting = false) {
  const filePath = path.resolve(file);
  const isolated = path.basename(filePath) === 'autopost-drafts.json' && path.basename(path.dirname(path.dirname(filePath))) === 'companion';
  let policy;
  try { policy = JSON.parse(await readFile(filePath+'.autocheck.json','utf8')); }
  catch (err) { if (err.code !== 'ENOENT') throw err; }
  if (policy && (policy.schema !== 1 || !policy.campaigns || typeof policy.campaigns !== 'object')) denied('Cấu hình lịch không hợp lệ.');
  if (!post.autoCheck && !post.id.startsWith('AC-')) {
    const targets = target ? [target] : post.targets || [];
    const managed = Object.values(policy?.campaigns || {}).some(link => targets.some(t => link.destinations.includes(t.platform+':'+t.account)));
    if (managed || isolated) denied('Đích AutoMarketing cần phiếu AutoCheck.');
    await verifyNativeNews(post, filePath, target, submitting);
    return;
  }
  const {campaign,version,fingerprint} = post.autoCheck || {};
  if (!safe.test(campaign || '') || !safe.test(version || '') || !/^[a-f0-9]{64}$/.test(fingerprint || ''))
    denied('Thiếu phiếu của AutoMarketing.');
  const entry = policy?.campaigns[campaign];
  const root = entry ? path.resolve(entry.workspace) : path.resolve(path.dirname(file),'../..');
  if (entry) {
    const bound = JSON.parse(await readFile(path.join(root,'campaigns',campaign,'autopost-binding.json'),'utf8'));
    if (entry.calendar !== filePath || entry.campaign !== campaign || bound.calendar !== filePath || bound.workspace !== root ||
        (post.targets || []).some(t => !entry.destinations.includes(t.platform+':'+t.account))) denied('Lịch không được gắn với đích này.');
  } else if (filePath !== path.join(root,'companion',campaign,'autopost-drafts.json')) denied('Lịch và chiến dịch khác workspace.');
  const {DatabaseSync} = await import('node:sqlite');
  const db = new DatabaseSync(path.join(root,'marketing.sqlite'),{readOnly:true});
  let report;
  let spec;
  let brief;
  try {
    const row = db.prepare('SELECT r.state,r.sha,r.manifest_sha,r.spec,c.brief,a.report,a.fingerprint FROM release r JOIN campaign c ON c.id=r.campaign JOIN autocheck_run a ON a.campaign=r.campaign AND a.release=r.id WHERE r.campaign=? AND r.id=? ORDER BY a.id DESC LIMIT 1').get(campaign,version);
    if (!row || row.fingerprint !== fingerprint || row.state === 'CHANGES_REQUESTED') denied('Phiếu đã hết hiệu lực.');
    report = JSON.parse(row.report);
    spec = JSON.parse(row.spec);
    brief = JSON.parse(row.brief);
    const hold = db.prepare(`WITH RECURSIVE lineage(id) AS (
      VALUES(?) UNION SELECT json_extract(e.payload,'$.parent') FROM event e JOIN lineage l
        ON json_extract(e.payload,'$.version')=l.id WHERE e.campaign=? AND e.kind='team.auto_repaired')
      SELECT r.id FROM release r JOIN lineage l ON r.id=l.id
        WHERE r.campaign=? AND r.state='CHANGES_REQUESTED' LIMIT 1`).get(version,campaign,campaign);
    if (hold) denied('Bản dựng đang được yêu cầu chỉnh sửa.');
    if (report.ruleset !== 'amos-autocheck/1.2' || report.asset_sha256 !== row.sha || report.manifest_sha !== row.manifest_sha)
      denied('Phiếu và sản phẩm khác phiên bản.');
    if (submitting && (brief.kind !== 'CAMPAIGN_BRIEF' || report.scope !== 'campaign')) denied('Bộ thử chỉ dùng trong lịch cục bộ.');
    if (submitting && !entry) denied('Bàn giao vào lịch đã gắn trước khi đăng.');
    const config = JSON.parse(await readFile(new URL('./automarketing-grader.json',import.meta.url),'utf8'));
    const hashes = await Promise.all(['autocheck.py','autocheck_rules.py'].map(name => hashFile(path.join(config.graderDirectory,name))));
    const installed = createHash('sha256').update(JSON.stringify(hashes)).digest('hex');
    if (report.grader_sha256 !== installed) denied('Luật kiểm đã đổi. Chạy lại AutoCheck.');
    if (submitting && !target?.publishAt) denied('Chưa có giờ đăng cho tài khoản này.');
  } finally { db.close(); }
  const dir = path.join(root,'campaigns',campaign,'versions',version);
  const requested = post.targets || [];
  if (!requested.length || target && !requested.includes(target)) denied('Thiếu đích trong phiếu.');
  for (const t of requested) {
    const dest = t.platform+':'+t.account;
    const auth = report.destinations[dest];
    const expectedId = 'AC-'+createHash('sha256').update(JSON.stringify([campaign,version,dest])).digest('hex').slice(0,28);
    if (post.id !== expectedId || !auth || auth.decision !== 'PASS' || t.caption !== auth.caption ||
        (t.title ?? null) !== auth.title || t.group || t.shareTopics?.length) denied('Nội dung hoặc tài khoản khác phiếu đạt.');
  }
  if (post.label !== spec.angle.hook) denied('Tiêu đề đã đổi.');
  const news = report.market_news;
  if (news) {
    const expiry = Date.parse(news.expires_at);
    if (!Number.isFinite(expiry) || post.marketNews?.date !== news.date || Date.parse(post.marketNews?.expiresAt) !== expiry ||
        requested.some(t => t.marketNews !== true || !['facebook_page', 'tiktok'].includes(t.platform)))
      denied('Thông tin tin thị trường khác phiếu duyệt.');
    if (Date.now() >= expiry || requested.some(t => t.publishAt != null &&
        (!Number.isFinite(Date.parse(t.publishAt)) || Date.parse(t.publishAt) >= expiry)))
      denied('Tin thị trường hết hiệu lực trước giờ đăng.');
  } else if (post.marketNews != null || requested.some(t => t.marketNews)) denied('Phiếu này không dành cho tin thị trường.');
  const expectedVideo = report.format === 'video' ? path.join(dir,'video.mp4') : null;
  const expectedImage = report.format === 'video' ? 'thumbnail.jpg' : spec.image_name;
  if ((post.videoPath ?? null) !== expectedVideo || (post.thumbnailPath ?? null) !== (expectedImage ? path.join(dir,expectedImage) : null))
    denied('Đường dẫn media khác phiên bản đã duyệt.');
  for (const [name,expected] of Object.entries(report.files)) {
    if (!members.has(name) || await hashFile(path.join(dir,name)) !== expected) denied('Tệp bàn giao đã đổi: '+name);
  }
  const dueDay = new Date(Math.max(Date.now(), ...requested.map(t => Date.parse(t.publishAt) || 0))).toISOString().slice(0,10);
  const sources = new Set(spec.source_ids ?? spec.scenes.flatMap(s => s.sources || []));
  if (brief.sources.some(s => sources.has(s.id) && s.valid_until && s.valid_until < dueDay))
    denied('Nguồn nội dung hết hiệu lực trước ngày đăng.');
  if (spec.rights_id) {
    const rights = (brief.media_rights || []).find(r => r.id === spec.rights_id && r.sha256 === report.asset_sha256);
    const due = Math.max(Date.now(), ...requested.map(t => Date.parse(t.publishAt) || 0));
    if (!rights || requested.some(t => !rights.destinations?.includes(t.platform+':'+t.account)) ||
        rights.until && rights.until < new Date(due).toISOString().slice(0,10)) denied('Quyền asset không bao phủ tài khoản hoặc ngày đăng.');
  }
}
