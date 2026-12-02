// A local companion checkout is selected by the operator. No browser or provider calls.
import path from 'node:path';
import fs from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { autoCheckVersion } from './companion_gate.mjs';

const [command, root, working] = process.argv.slice(2);
const input = JSON.parse(await new Promise((resolve, reject) => {
  let body = '';
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', part => { body += part; });
  process.stdin.on('end', () => resolve(body));
  process.stdin.on('error', reject);
}));
const fromCheckout = name => import(pathToFileURL(path.join(root, 'src', name)).href);
if (command === 'copy') {
  const {previewAutoContentVariants, autoContentSkillPlan} = await fromCheckout('autocontent.mjs');
  const result = previewAutoContentVariants(input);
  console.log(JSON.stringify({variants: result.variants, goal: result.goal,
    skills: autoContentSkillPlan({...input, sourceMode: 'thc', platforms: Object.keys(result.variants[0].editorial)})}));
} else if (command === 'inspect-news-copy') {
  const {inspectMarketNewsCopy} = await fromCheckout('autocontent.mjs');
  if (!inspectMarketNewsCopy) throw new Error('Install the current AutoCheck companion integration.');
  console.log(JSON.stringify(await inspectMarketNewsCopy(input.draft)));
} else if (command === 'post-copy') {
  const {reviewCaption, isQtcTarget} = await fromCheckout('content-agent.mjs');
  const editorial = {};
  for (const dest of input.destinations) {
    const [platform, ...rest] = dest.split(':');
    const caption = input.copy[platform];
    editorial[platform] = isQtcTarget({platform, account: rest.join(':')})
      ? reviewCaption(caption, platform) : {caption, valid: Boolean(caption)};
    if (platform === 'youtube' || input.news && platform === 'tiktok') editorial[platform].title = input.title;
  }
  console.log(JSON.stringify({variants:[{id:'A', editorial}]}));
} else if (command === 'pilot-check') {
  const {inspectPostingSubmission, autoCheckVersion: installedVersion} = await fromCheckout('posting-calendar.mjs');
  if (installedVersion !== autoCheckVersion) throw new Error('Run doctor to align the companion before checking a pilot.');
  const file = path.resolve(input.calendar);
  const calendar = JSON.parse(await fs.readFile(file, 'utf8'));
  const [postId, targetId] = input.key.split('/');
  const posts = calendar.posts.filter(p => p.id === postId);
  const post = posts[0];
  const targets = post?.targets.filter(t => t.id === targetId) ?? [];
  const target = targets[0];
  const accounts = (calendar.accounts ?? []).filter(a => a.platform + ':' + a.account === input.destination);
  const stillMatches = posts.length === 1 && targets.length === 1 && target.status === 'ready'
    && target.publishAt === input.publishAt && target.platform + ':' + target.account === input.destination
    && accounts.length === 1 && accounts[0].enabled === true && accounts[0].session === 'verified'
    && ['campaign', 'version', 'fingerprint'].every(key => post.autoCheck?.[key] === input.marker[key]);
  let result = {ok:false, reason:'Dòng lịch vừa đổi. Chạy lại pilot-check.'};
  if (stillMatches) {
    try {
      const dispatch = await inspectPostingSubmission(calendar, input.key, file);
      result = {ok:true, payload_hash:dispatch.payload_hash,
        grant_id:dispatch.grant_id};
    } catch (err) {
      result = {ok:false, reason:err instanceof Error && !err.code ?
        err.message.slice(0, 350) : 'Không đọc được tệp hoặc hồ sơ kiểm của dòng lịch.'};
    }
  }
  console.log(JSON.stringify(result));
} else if (command === 'check-native-video-reviews') {
  const {localReviewMatches} = await fromCheckout('cutroom-handoff.mjs');
  if (typeof localReviewMatches !== 'function') throw new Error('This AutoPost checkout has no local video review verifier.');
  const reviews = input.posts.map(post => {
    const review = post.localReview;
    if (!review) return {id: post.id, status: 'MISSING'};
    if (review.sha256 !== post.sha256) return {id: post.id, status: 'WRONG_PAYLOAD'};
    if (review.verdict !== 'READY') return {id: post.id, status: 'NOT_READY'};
    return {id: post.id, status: localReviewMatches(post) ? 'CURRENT' : 'STALE_OR_INCOMPLETE'};
  });
  console.log(JSON.stringify(reviews));
} else if (command === 'checked-stage') {
  const api = await fromCheckout('posting-calendar.mjs');
  if (api.autoCheckVersion !== autoCheckVersion) throw new Error('AutoPost and AMOS use different AutoCheck versions. Run doctor and align the companion before handing off.');
  const file = input.calendar ? path.resolve(input.calendar) : path.join(working, 'autopost-drafts.json');
  await fs.mkdir(working, {recursive:true});
  const rows = [];
  const rejected = [];
  for (const post of input.posts) {
    try {
      const calendar = await api.addPost(post, file);
      const saved = calendar.posts.find(p => p.id === post.id);
      rows.push(...saved.targets.map(t => ({key:post.id+'/'+t.id, platform:t.platform, account:t.account, status:t.status})));
    } catch (err) {
      const t = post.targets[0];
      rejected.push({destination:t.platform+':'+t.account, reason:String(err.message).slice(0,350)});
    }
  }
  console.log(JSON.stringify({mode:'local_checked_calendar', rows, rejected}));
} else {
  throw new Error('Unsupported local bridge operation');
}
