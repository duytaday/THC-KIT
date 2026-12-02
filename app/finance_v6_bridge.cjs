'use strict';
const fs = require('node:fs');
const path = require('node:path');
const {once} = require('node:events');
const {createRequire} = require('node:module');
const root = path.join(__dirname, 'navy_assets', 'finance-v6-0.2.0');
const kit = require(path.join(root, 'index.cjs'));
const {createCanvas, ImageData, loadImage} = createRequire(path.join(root, 'package.json'))('@napi-rs/canvas');
kit.registerFonts();

async function main() {
  if (process.argv[2] === 'events') {
    const scenes = JSON.parse(fs.readFileSync(0,'utf8'));
    return console.log(JSON.stringify(scenes.map(s => s.component === 'presenter' ? [] : kit.eventsFor(s))));
  }
  const spec = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const {scene, raw, width, height, tail, previous} = spec;
  const output = createCanvas(720,1280), body = createCanvas(720,1280);
  const ctx = output.getContext('2d'), paint = body.getContext('2d');
  const frame = createCanvas(width,height), rawCtx = frame.getContext('2d');
  const pixels = new Uint8ClampedArray(width*height*4);
  const fd = raw ? fs.openSync(raw, 'r') : null;
  // Extend only the outer edges for tight portrait recordings. The central take
  // keeps its native proportions as the reference card comes up below the chin.
  const margin = scene.component === 'intro' ? scene.props.edgeMargin || 0 : 0;
  const mx = Math.round(width * margin), my = Math.round(height * margin);
  const extended = margin ? createCanvas(width + 2*mx, height + 2*my) : null;
  const edges = extended?.getContext('2d');
  // Optional pack overlay for package components which paint their own scenario label.
  if (scene.showScenarioBadge === false) {
    const fillText = paint.fillText.bind(paint);
    paint.fillText = (value, ...args) => {
      if (String(value).toLocaleLowerCase('vi') !== 'ví dụ giả định') fillText(value, ...args);
    };
  }
  const assets = {};
  for (const [key,file] of Object.entries(spec.images)) assets[key] = await loadImage(file);
  const basket = scene.component==='chart_demo' && scene.props.treatment==='basket-window';
  const editorial = scene.props.artDirection === 'keyword-ledger' ? require('./finance_keyword_demo.cjs')
    : scene.props.artDirection === 'editorial-cutaway-v2' ? require('./finance_demo_cutaway.cjs')
    : scene.props.artDirection === 'engraved-ledger' ? require('./finance_editorial_demo.cjs') : null;
  const framed = scene.props.framing === 'editorial-shots' && ['intro','broll','cta'].includes(scene.component);
  const actionCues = framed && scene.component==='cta' ? kit.eventsFor(scene) : [];
  let beats;
  if (basket) {
    const events = kit.eventsFor(scene);
    beats = {start:events.find(e=>e.id===scene.id+':chart_start').localFrame,
             result:events.find(e=>e.id===scene.id+':chart_result').localFrame};
    if (beats.result<=beats.start) throw Error('BASKET_DEMO_TIMING');
  }
  const track = scene.cameraBeats || [];
  let beatIndex = 0;
  const graphic = ['explain','chart_demo'].includes(scene.component);
  const plate = graphic && track.length ? createCanvas(720,1280) : null;
  const plateCtx = plate?.getContext('2d');
  const composed = plate || body;
  const prev = previous && await loadImage(previous);
  for (let i=0;i<scene.durationFrames;i++) {
    if (fd !== null) {
      if (fs.readSync(fd,pixels,0,pixels.length,null) !== pixels.length) throw Error('Missing decoded frame '+i);
      rawCtx.putImageData(new ImageData(pixels,width,height),0,0);
      if (extended) {
        for (const x of [-1,0,1]) for (const y of [-1,0,1]) {
          edges.setTransform(x ? -1 : 1,0,0,y ? -1 : 1,
            mx + (x===1 ? 2*width : 0),my + (y===1 ? 2*height : 0));
          edges.drawImage(frame,0,0);
        }
      }
      assets[scene.component === 'broll' ? 'broll' : 'presenter'] = extended || frame;
    }
    let camera = scene.props.camera;
    let shotProgress = i/Math.max(1,scene.durationFrames-1);
    let shot = scene;
    if (track.length) {
      if (track[beatIndex+1]?.startFrame === i) beatIndex++;
      const beat=track[beatIndex];
      const end=track[beatIndex+1]?.startFrame ?? scene.durationFrames;
      const t=(i-beat.startFrame)/Math.max(1,end-beat.startFrame-1);
      const zoom=beat.fromZoom+(beat.toZoom-beat.fromZoom)*t*t*(3-2*t);
      camera={fromZoom:zoom,toZoom:zoom,center:beat.center};
      shotProgress=0;
      if (!graphic && scene.component!=='presenter') {
        const source=scene.component==='broll' ? assets.broll : assets.presenter;
        const aspect=scene.component==='broll' ? 580/545 : scene.component==='cta' ? 1 : 720/1012;
        shot={...scene,props:{...scene.props,crop:kit.resolveCameraCrop(source,camera,0,aspect)}};
      }
    }
    if (framed) {
      require('./finance_episode_framing.cjs').draw(paint,scene,i,assets,kit,camera,actionCues);
      kit.drawHeader(paint,{lines:scene.headline});
    } else if (scene.component === 'presenter') {
      paint.fillStyle=kit.palette.navy;
      paint.fillRect(0,0,720,1280);
      const crop=kit.resolveCameraCrop(frame,camera,shotProgress,720/1012);
      paint.drawImage(frame,...crop,0,180,720,1012);
      kit.drawHeader(paint,{lines:scene.headline});
    } else if (basket && editorial) {
      editorial.power(paint,scene,i,assets);
      kit.drawHeader(paint,{lines:scene.headline});
    } else if (basket) {
      require('./finance_basket_demo.cjs')(paint,scene,i,assets,beats,kit);
    } else kit.drawScene(paint,shot,i,assets);
    if (scene.component === 'explain' && scene.props.allocationFrames) {
      if (editorial) editorial.allocation(paint,scene,i);
      else require('./finance_allocation_motion.cjs')(paint,scene,i,kit.palette);
    }
    if (!framed && scene.component === 'intro' && scene.showScenarioBadge === false) {
      // Restore the presenter under the packaged intro's optional badge plate.
      const presenter = assets.presenter;
      const crop = kit.resolveCameraCrop(presenter,camera,shotProgress,720/1012);
      paint.save();paint.beginPath();paint.rect(46,222,261,55);paint.clip();
      paint.drawImage(presenter,...crop,0,180,720,1012);paint.restore();
    }
    if (plate) {
      // Frame only the illustration. Keep the hook and presenter in screen space.
      const top=215, bottom=scene.component==='explain' ? 974 : 1160;
      const height=bottom-top, w=720/camera.fromZoom, h=height/camera.fromZoom;
      plateCtx.drawImage(body,0,0);
      plateCtx.drawImage(body,(720-w)*camera.center[0],top+(height-h)*camera.center[1],
                         w,h,0,top,720,height);
    }
    ctx.drawImage(composed,0,0);
    if (prev && i<scene.transition.frames) {
      kit.drawTransition(ctx,prev,composed,i,scene.transition.frames,scene.transition.kind);
      const heading = basket && scene.props.speechFrames && i < beats.start
        ? [scene.headline[0], ''] : scene.headline;
      kit.drawHeader(ctx,{lines:heading});
    }
    if (scene.fixedHook) kit.drawHeader(ctx,{lines:scene.fixedHook});
    if (!process.stdout.write(output.data())) await once(process.stdout,'drain');
  }
  if (fd !== null) fs.closeSync(fd);
  fs.writeFileSync(tail,composed.toBuffer('image/png'));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
