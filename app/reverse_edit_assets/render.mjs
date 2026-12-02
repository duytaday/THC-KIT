// Render a locally installed, pinned Remotion composition after validating its data.
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';

export function validate(p) {
  const text = (s, max) => typeof s==='string' && s.trim()===s && s.length>0 && s.length<=max && !/[\r\n<>]/.test(s);
  assert(p && Object.getPrototypeOf(p)===Object.prototype, 'Expected props object');
  assert(text(p.title, 33) && text(p.sourceLabel, 75) && text(p.unit, 7), 'Keep title, source and unit within the typography contract');
  for (const item of [p.left, p.right]) {
    assert(item && text(item.label, 23), 'Each value needs a short, readable label');
    assert(Number.isFinite(item.value) && item.value>=0 && item.value<=9999, 'Use a finite value from 0 to 9999');
  }
  assert(Math.max(p.left.value,p.right.value)>0,'At least one value must be above zero');
  assert(Number.isInteger(p.revealFrame) && p.revealFrame>=10 && p.revealFrame<=75,'Keep at least a 1s hold after the second value appears');
  return Object.fromEntries(['title','left','right','unit','sourceLabel','revealFrame'].map(k=>[k,p[k]]));
}

async function main() {
  const [runtime, chrome, input, target, ...modes] = process.argv.slice(2);
  assert(runtime && chrome && input && target, 'Usage: node render.mjs <installed-remotion-dir> <chrome-exe> <props.json> <out.mp4> [stills]');
  const props=validate(JSON.parse((await fs.readFile(input,'utf8')).replace(/^\ufeff/,'')));
  const require=createRequire(path.join(path.resolve(runtime),'package.json'));
  for (const pkg of ['@remotion/bundler','@remotion/renderer','remotion']) {
    assert.equal(require(pkg+'/package.json').version,'4.0.484',pkg+' is pinned at 4.0.484');
  }
  const {bundle}=require('@remotion/bundler');
  const {renderMedia, renderStill, selectComposition}=require('@remotion/renderer');
  await fs.mkdir(path.dirname(path.resolve(target)),{recursive:true});
  const parent=await fs.realpath(path.dirname(path.resolve(target)));
  const bundleDir=await fs.mkdtemp(path.join(parent,'remotion-bundle-'));
  try {
  const serveUrl=await bundle({outDir:bundleDir,enableCaching:false,
    entryPoint: fileURLToPath(new URL('./comparison.tsx',import.meta.url)),
    webpackOverride: (c) => ({...c,resolve:{...c.resolve,modules:[path.join(runtime,'node_modules'),...(c.resolve?.modules || ['node_modules'])]}}),
    onProgress: () => {},
  });
    const browserExecutable=chrome;
    const comp=await selectComposition({serveUrl,id:'SourceComparison',inputProps:props,browserExecutable,logLevel:'error'});
    await fs.mkdir(path.dirname(path.resolve(target)),{recursive:true});
    if (modes.includes('stills')) {
      for (const frame of [4, props.revealFrame-1, props.revealFrame+9, 112]) {
        await renderStill({serveUrl,composition:comp,inputProps:props,browserExecutable,frame,
                           output:path.join(path.dirname(target),path.parse(target).name+'-'+frame+'.png'),logLevel:'error'});
      }
    }
    if (!modes.includes('stills-only')) {
      await renderMedia({serveUrl,composition:comp,inputProps:props,browserExecutable,codec:'h264',muted:true,
                         concurrency:2,outputLocation:target,logLevel:'error'});
    }
    console.log(JSON.stringify({target,frames:120,fps:30,renderer:'Remotion 4.0.484',compositing:'video-only',props}));
  } finally {
    const resolved=await fs.realpath(bundleDir);
    assert.equal(path.dirname(resolved),parent,'Bundle cleanup must stay under the confirmed output folder');
    assert(path.basename(resolved).startsWith('remotion-bundle-'));
    await fs.rm(resolved,{recursive:true,force:true});
  }
}

if (process.argv[1] && path.resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  main().catch(error=>{console.error(error);process.exitCode=1});
}



