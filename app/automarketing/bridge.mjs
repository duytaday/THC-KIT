// A local companion checkout is selected by the operator. No browser or provider calls.
import path from 'node:path';
import fs from 'node:fs/promises';
import { pathToFileURL } from 'node:url';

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
} else if (command === 'checked-stage') {
  const api = await fromCheckout('posting-calendar.mjs');
  if (api.autoCheckVersion !== 1) throw new Error('Install the AutoCheck companion hook first.');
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
