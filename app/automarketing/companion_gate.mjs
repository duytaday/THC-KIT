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
const ctaRecipe = 'thc-cta-experiment-v1';
const nativeRecipes = new Set(['thc-existing-master','moneyprinter-local-v1',ctaRecipe]);
const members = new Set(['package.json','autocontent.json','storyboard.json','post-copy.json','video.mp4',
                         'thumbnail.jpg','qa.json','captions.srt','post.txt','design.jpg','design.png']);
export const autoCheckVersion = 9;

function releaseIsHeld(db, campaign, version) {
  return db.prepare(`WITH RECURSIVE lineage(id) AS (
    VALUES(?) UNION SELECT json_extract(e.payload,'$.parent') FROM event e JOIN lineage l
      ON json_extract(e.payload,'$.version')=l.id WHERE e.campaign=? AND e.kind='team.auto_repaired')
    SELECT r.id FROM release r JOIN lineage l ON r.id=l.id
      WHERE r.campaign=? AND r.state='CHANGES_REQUESTED' LIMIT 1`).get(version,campaign,campaign);
}

function currentRights(db, campaign, sha) {
  return db.prepare("SELECT seq,payload FROM event WHERE campaign=? AND kind='asset.rights_recorded' " +
    "AND json_extract(payload,'$.sha256')=? ORDER BY seq DESC LIMIT 1").get(campaign,sha);
}

function verifyCtaReview(db, campaign, version, spec, report, brief) {
  const trial = db.prepare('SELECT control,variant,protocol FROM marketing_experiment WHERE campaign=? AND id=?')
    .get(campaign,spec.experiment_id);
  const field = {A:'control',B:'variant'}[spec.experiment_arm];
  const protocol = trial && JSON.parse(trial.protocol);
  if (!field || trial?.[field] !== version ||
      protocol.media?.[spec.experiment_arm]?.mp4_sha256 !== report.asset_sha256 ||
      spec.destinations.length !== 1 || spec.destinations[0] !== protocol.destination)
    denied('Cặp CTA chưa gắn đúng thử nghiệm hoặc tài khoản.');
  const review = db.prepare('SELECT id,decision FROM review WHERE campaign=? AND release=? AND sha=? AND manifest_sha=? ORDER BY id DESC LIMIT 1')
    .get(campaign,version,report.asset_sha256,report.manifest_sha);
  if (!review || review.id !== report.cta_review_id ||
      !(review.decision === 'APPROVED' || (review.decision === 'TEST_APPROVED' && brief.kind === 'TEST_BRIEF')))
    denied('Phiếu xem bản CTA đã đổi. Chạy lại AutoCheck.');
}

function currentPresenterAudio(db, campaign, spec, sha) {
  if (spec.recipe !== 'thc-existing-master' || !spec.weekly_slot) return null;
  const recorded = db.prepare('SELECT script_hash,receipt FROM presenter_delivery WHERE campaign=? AND slot=?')
    .get(campaign, spec.weekly_slot);
  if (!recorded?.receipt || spec.source?.script_sha256 !== recorded.script_hash ||
      spec.source?.recording_sha256 !== JSON.parse(recorded.receipt).sha256)
    denied('Suất quay hoặc kịch bản đã đổi. Chạy lại AutoCheck.');
  const row = db.prepare(`SELECT seq,payload FROM event WHERE campaign=? AND kind='presenter.audio_checked'
    AND json_extract(payload,'$.sha256')=? AND json_extract(payload,'$.script_sha256')=?
    AND json_extract(payload,'$.captions_sha256')=? ORDER BY seq DESC LIMIT 1`)
    .get(campaign, sha, recorded.script_hash, spec.source.captions);
  if (!row) denied('Thiếu biên nhận đối chiếu lời trực tiếp từ bản MP4.');
  return {...JSON.parse(row.payload), seq:row.seq};
}

function verifyPresenterAudio(db, campaign, version, audio, report) {
  if (audio.seq !== report.presenter_audio?.receipt ||
      audio.evidence_sha256 !== report.presenter_audio?.evidence_sha256 ||
      audio.normalizer !== report.presenter_audio?.normalizer || !audio.normalizer ||
      !/^[a-f0-9]{64}$/.test(audio.evidence_sha256))
    denied('Biên nhận đối chiếu lời đã đổi. Chạy lại AutoCheck.');
  const saved = audio.verdict === 'REWORK' ? db.prepare(`SELECT seq,payload FROM event WHERE campaign=?
    AND kind='presenter.listening_reviewed' AND json_extract(payload,'$.version')=?
    AND json_extract(payload,'$.manifest_sha256')=? AND json_extract(payload,'$.asr_receipt')=?
    AND json_extract(payload,'$.asr_evidence_sha256')=? ORDER BY seq DESC LIMIT 1`)
    .get(campaign, version, report.manifest_sha, audio.seq, audio.evidence_sha256) : null;
  if ((saved?.seq ?? null) !== (report.presenter_audio?.listening_receipt ?? null))
    denied('Phiếu nghe lời thoại đã đổi. Chạy lại AutoCheck.');
  if (audio.verdict === 'MATCH') return;
  const review = saved && JSON.parse(saved.payload);
  if (review?.format !== 'amos-presenter-listen/1' || review.verdict !== 'MATCH')
    denied('Đối chiếu lời từ MP4 chưa đạt.');
}

function verifyPresenterDemoReceipts(db, campaign, version, report, briefKind) {
  const latest = new Map();
  const rows = db.prepare(`SELECT seq,payload FROM event WHERE campaign=? AND kind='presenter.demo_checked'
    AND json_extract(payload,'$.version')=? AND json_extract(payload,'$.sha256')=?
    AND json_extract(payload,'$.manifest_sha256')=? ORDER BY seq DESC`)
    .all(campaign, version, report.asset_sha256, report.manifest_sha);
  for (const row of rows) {
    const receipt = JSON.parse(row.payload);
    if (!latest.has(receipt.scene)) latest.set(receipt.scene, {...receipt, seq:row.seq});
  }
  const approved = report.presenter_demo_reviews ?? {};
  const stale = Object.keys(approved).length !== latest.size ||
    [...latest].some(([scene, receipt]) => !Object.hasOwn(approved, scene) ||
      approved[scene]?.receipt !== receipt.seq || approved[scene]?.request_sha256 !== receipt.request_sha256 ||
      approved[scene]?.verdict !== receipt.verdict || approved[scene]?.scope !== receipt.scope);
  if (stale) denied('Biên nhận kiểm demo đã đổi. Chạy lại AutoCheck.');
  if ([...latest.values()].some(receipt => receipt.scope !== 'capture' &&
      !(receipt.scope === 'fixture' && briefKind === 'TEST_BRIEF')))
    denied('Biên nhận kiểm demo nằm ngoài phạm vi chiến dịch.');
}

function hasReviewedPayload(db, campaign, version, fingerprint, target, authorization, planned, grader) {
  if (!authorization) return false;
  const {payload_hash: hash, editorial_event: reviewId} = authorization;
  if (!/^[a-f0-9]{64}$/.test(hash || '')) return false;
  const frozen = db.prepare(`SELECT seq,payload FROM event WHERE campaign=? AND kind='publication.frozen'
    AND json_extract(payload,'$.payload_hash')=? ORDER BY seq DESC LIMIT 1`).get(campaign, hash);
  const review = db.prepare(`SELECT seq,payload FROM event WHERE campaign=? AND kind='autotest.reviewed'
    AND json_extract(payload,'$.payload_hash')=? ORDER BY seq DESC LIMIT 1`).get(campaign, hash);
  if (!frozen || !review || review.seq !== reviewId || review.seq <= frozen.seq) return false;
  const {snapshot_json: snapshot, technical_fingerprint: frozenFingerprint} = JSON.parse(frozen.payload);
  if (createHash('sha256').update(snapshot).digest('hex') !== hash) return false;
  const payload = JSON.parse(snapshot);
  const result = JSON.parse(review.payload);
  return frozenFingerprint === fingerprint && result.technical_fingerprint === fingerprint
    && payload.schema_version === 'amos-publication/1' && payload.campaign === campaign && payload.release === version
    && payload.destination === target.platform+':'+target.account && payload.visibility === 'public'
    && (target.visibility ?? 'public') === payload.visibility && Date.parse(payload.publish_at) === planned
    && target.caption === payload.metadata.caption && (target.title ?? null) === payload.metadata.title
    && result.grader_sha256 === grader && result.reviewer_type === 'agent'
    && result.rubric_version === 'amos-editorial/1' && result.verdict === 'PASS';
}

function verifyPublishGrant(db, campaign, version, fingerprint, file, post, target, grader) {
  const now = Date.now();
  const planned = Date.parse(target?.publishAt);
  if (!Number.isFinite(planned) || planned <= now) denied('Cần giờ đăng hợp lệ trong tương lai.');
  const destination = target.platform + ':' + target.account;
  const checkout = fileURLToPath(new URL('../', import.meta.url));
  const rows = db.prepare(`SELECT e.seq,e.payload FROM event e
    WHERE e.campaign=? AND e.kind='publish.granted'
    AND NOT EXISTS (SELECT 1 FROM event r WHERE r.campaign=e.campaign AND r.kind='publish.revoked'
      AND json_extract(r.payload,'$.id')=json_extract(e.payload,'$.id')) ORDER BY e.seq DESC`).all(campaign);
  for (const {seq,payload} of rows) {
    const grant = JSON.parse(payload);
    const release = grant.releases?.[version];
    const opening = Date.parse(grant.from);
    const closing = Date.parse(grant.until);
    const approved = release?.packages?.[destination];
    if (grant.action === 'organic_publish' && grant.spend_vnd === 0 && grant.calendar === file
      && grant.companion && path.relative(checkout, grant.companion) === ''
      && release?.fingerprint === fingerprint && release.destinations.includes(destination)
      && opening <= now && now < closing && opening <= planned && planned < closing
      && hasReviewedPayload(db, campaign, version, fingerprint, target, approved, planned, grader)) {
      const target_key = post.id + '/' + target.id;
      const intent = createHash('sha256').update(JSON.stringify([campaign,version,destination,target_key])).digest('hex');
      return {schema_version:'amos-dispatch/1', operation_id:'op-'+intent.slice(0,24), target_key,
              version, destination, technical_fingerprint:fingerprint, ...approved,
              grant_id:grant.id, grant_event:seq, checked_at:new Date(now).toISOString(),
              ledger_seq:db.prepare('SELECT max(seq) AS seq FROM event WHERE campaign=?').get(campaign).seq};
    }
  }
  denied('Thiếu quyền đăng hiện hành hoặc hai phiếu duyệt cho đúng gói, tài khoản và giờ đăng.');
}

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
  let recordedRights;
  let recordedAudio;
  let reviewCode;
  try {
    db.exec('BEGIN');
    const row = db.prepare('SELECT r.state,r.sha,r.manifest_sha,r.spec,c.brief,a.report,a.fingerprint FROM release r JOIN campaign c ON c.id=r.campaign JOIN autocheck_run a ON a.campaign=r.campaign AND a.release=r.id WHERE r.campaign=? AND r.id=? ORDER BY a.id DESC LIMIT 1').get(campaign,version);
    if (!row || row.fingerprint !== fingerprint || row.state === 'CHANGES_REQUESTED') denied('Phiếu đã hết hiệu lực.');
    report = JSON.parse(row.report);
    spec = JSON.parse(row.spec);
    brief = JSON.parse(row.brief);
    if (nativeRecipes.has(spec.recipe)) {
      const record = currentRights(db,campaign,row.sha);
      if ((record?.seq ?? null) !== (report.rights_receipt ?? null))
        denied('Chứng từ quyền sử dụng đã đổi. Chạy lại AutoCheck.');
      if (record) recordedRights = JSON.parse(record.payload);
    }
    if (spec.weekly_slot) {
      const slot = db.prepare('SELECT assignment FROM editorial_slot WHERE campaign=? AND id=?').get(campaign,spec.weekly_slot);
      if (!slot) denied('Thiếu hồ sơ chủ đề của lịch tuần.');
      const assignment = JSON.parse(slot.assignment);
      if (!spec.destinations.every(d => assignment.destinations.includes(d) && brief.destinations.includes(d)))
        denied('Tài khoản nằm ngoài đề bài của mục trong tuần.');
      brief.sources = assignment.content.sources;
    }
    recordedAudio = currentPresenterAudio(db,campaign,spec,row.sha);
    if (releaseIsHeld(db,campaign,version)) denied('Bản dựng đang được yêu cầu chỉnh sửa.');
    if (report.ruleset !== 'amos-autocheck/1.2' || report.asset_sha256 !== row.sha || report.manifest_sha !== row.manifest_sha)
      denied('Phiếu và sản phẩm khác phiên bản.');
    if (spec.recipe === ctaRecipe) verifyCtaReview(db,campaign,version,spec,report,brief);
    if (recordedAudio) {
      verifyPresenterAudio(db,campaign,version,recordedAudio,report);
      verifyPresenterDemoReceipts(db,campaign,version,report,brief.kind);
    }
    if (submitting && (brief.kind !== 'CAMPAIGN_BRIEF' || report.scope !== 'campaign')) denied('Bộ thử chỉ dùng trong lịch cục bộ.');
    if (submitting && !entry) denied('Bàn giao vào lịch đã gắn trước khi đăng.');
    const config = JSON.parse(await readFile(new URL('./automarketing-grader.json',import.meta.url),'utf8'));
    const graders = ['autocheck.py','autocheck_rules.py'];
    if (spec.recipe === ctaRecipe) graders.push('experiments.py');
    if (recordedAudio) graders.push('presenters.py','presenter_demo.py','presenter_listen.py');
    const hashes = await Promise.all(graders.map(name => hashFile(path.join(config.graderDirectory,name))));
    const installed = createHash('sha256').update(JSON.stringify(hashes)).digest('hex');
    if (report.grader_sha256 !== installed) denied('Luật kiểm đã đổi. Chạy lại AutoCheck.');
    if (submitting) reviewCode = path.join(config.graderDirectory,'autotest.py');
  } finally { db.close(); }
  const dir = path.join(root,'campaigns',campaign,'versions',version);
  if (recordedAudio && await hashFile(path.join(root,'campaigns',campaign,'narration',recordedAudio.evidence_sha256+'.json'))
      !== recordedAudio.evidence_sha256) denied('Bằng chứng đối chiếu lời đã thay đổi.');

  if (!report.team_checks_sha256 || await hashFile(path.join(dir,'team-checks.json')) !== report.team_checks_sha256)
    denied('Phiếu kiểm của các team đã đổi. Chạy lại AutoCheck.');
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
  if (recordedRights || spec.rights_id) {
    const rights = recordedRights ?? (brief.media_rights || []).find(r => r.id === spec.rights_id && r.sha256 === report.asset_sha256);
    if (!rights || !['owned','licensed'].includes(rights.basis) ||
        requested.some(t => !rights.destinations?.includes(t.platform+':'+t.account)) ||
        rights.until && rights.until < dueDay) denied('Quyền asset không bao phủ tài khoản hoặc ngày đăng.');
  }
  if (submitting || recordedAudio || spec.recipe === ctaRecipe) {
    const grader = submitting ? await hashFile(reviewCode) : null;
    const gateDb = new DatabaseSync(path.join(root,'marketing.sqlite'),{readOnly:true});
    try {
      gateDb.exec('BEGIN');
      const current = gateDb.prepare('SELECT fingerprint FROM autocheck_run WHERE campaign=? AND release=? ORDER BY id DESC LIMIT 1')
        .get(campaign,version);
      if (current?.fingerprint !== fingerprint) denied('Phiếu AutoCheck đã đổi trong lúc kiểm media.');
      if (releaseIsHeld(gateDb,campaign,version)) denied('Bản dựng vừa được yêu cầu chỉnh sửa.');
      if (nativeRecipes.has(spec.recipe)
          && (currentRights(gateDb,campaign,report.asset_sha256)?.seq ?? null) !== (report.rights_receipt ?? null))
        denied('Chứng từ quyền vừa thay đổi.');
      if (spec.recipe === ctaRecipe) verifyCtaReview(gateDb,campaign,version,spec,report,brief);
      if (recordedAudio) {
        verifyPresenterAudio(gateDb,campaign,version,currentPresenterAudio(gateDb,campaign,spec,report.asset_sha256),report);
        verifyPresenterDemoReceipts(gateDb,campaign,version,report,brief.kind);
      }
      if (submitting) return verifyPublishGrant(gateDb, campaign, version, fingerprint, filePath, post, target, grader);
    } finally { gateDb.close(); }
  }
}
