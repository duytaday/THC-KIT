'use strict';
const kit = require('../finance-v6-0.2.0/index.cjs');
const layout = require('../finance-v6-0.2.0/components/layout.cjs');
const intro = require('../finance-v6-0.2.0/components/intro.cjs');
const style = require('./style.json');
const base = kit.drawScene;
const ease = x => 1 - (1 - Math.min(1, Math.max(0, x))) ** 3;
const {navy, ice, muted, white, gold, line} = kit.palette;

function backdrop(c) {
  c.fillStyle = navy;
  c.fillRect(0, 0, 720, 1280);
  const light = c.createRadialGradient(550, 200, 0, 550, 200, 900);
  light.addColorStop(0, 'rgba(45,104,163,.24)');
  light.addColorStop(1, 'rgba(7,24,46,0)');
  c.fillStyle = light;
  c.fillRect(0, 0, 720, 1280);
}

function drawFace(c, source, camera, x, y, w, h) {
  const crop = kit.resolveCameraCrop(source, camera, 1, w/h);
  c.drawImage(source, ...crop, x, y, w, h);
}

function box(c,x,y,w,h,r,color) {
  c.fillStyle=color;
  c.beginPath(); c.roundRect(x,y,w,h,r); c.fill();
}

function spread(c, p, n) {
  const [deposit,loan]=p.rates, [a,b,d]=p.reveal;
  if (!(loan>deposit && deposit>0 && 0<=a && a<b && b<d)) throw Error('Invalid rate example');
  const q=layout.createPainter(c);
  q.text('HAI MỨC LÃI SUẤT',360,306,26,ice,'bold');
  q.text('Chênh lệch đến từ đâu?',360,385,57,white,'italic',628);
  const x=86, width=548, scale=loan;
  function row(y,label,value,cue,color) {
    const progress=ease((n-cue)/13);
    if(n<cue) return;
    c.save(); c.globalAlpha=progress;
    q.text(label,191,y,31,white,'bold',206);
    q.text(value+'%',555,y,55,color,'bold',125);
    box(c,x,y+27,width,17,8,'#203a51');
    if(progress>0) box(c,x,y+27,Math.max(2,width*value/scale*progress),17,8,color);
    c.restore();
  }
  row(500,'Huy động',deposit,a,ice);
  row(644,'Cho vay',loan,b,gold);
  if(n>=d) {
    const progress=ease((n-d)/13);
    c.save(); c.globalAlpha=progress; c.translate(0,16*(1-progress));
    box(c,63,744,594,178,22,'#14334a');
    q.text(loan+' − '+deposit+' = '+(loan-deposit)+' điểm phần trăm',360,816,41,white,'bold',540);
    q.text('Trước chi phí và dự phòng',360,874,28,muted,'medium',515);
    c.restore();
  }
}

kit.drawScene=function(c,scene,n,assets) {
  const p=scene.props;
  if(!['intro','cta'].includes(scene.component) && p.demo!=='spread')
    return base(c,scene,n,assets);
  backdrop(c);
  const t=n/style.fps;
  if(scene.component==='intro') {
    if(scene.durationFrames!==style.motion.introFrames) throw Error('Reference intro duration');
    const zoom=1+.055*ease((t-1.53)/.85);
    drawFace(c,assets.presenter,{...p.camera,fromZoom:zoom,toZoom:zoom},0,180,720,1012);
    intro(t,{c,props:p});
  } else if(scene.component==='cta') {
    if(scene.durationFrames!==style.motion.ctaFrames) throw Error('Reference CTA duration');
    const phase=48.2+t, zoom=1+.045*ease((phase-55.12)/.6);
    c.save(); c.globalAlpha=ease(t/.35);
    c.beginPath(); c.arc(350,650,226,0,2*Math.PI); c.clip();
    drawFace(c,assets.presenter,{...p.camera,fromZoom:zoom,toZoom:zoom},124,424,452,452);
    c.restore(); c.strokeStyle=ice; c.lineWidth=2;
    c.beginPath(); c.arc(350,650,229,0,2*Math.PI); c.stroke();
    layout.drawCTA(phase,{c,start:48.2,question:p.question,action:phase<56.2?'BÌNH LUẬN':'THEO DÕI',actionStart:phase<56.2?55.12:56.2});
  } else {
    spread(c,p,n);
    layout.drawPresenterCircle(c,{source:assets.presenter,crop:kit.resolveCameraCrop(assets.presenter,p.presenterCamera,0,1),center:[350,1088],radius:108});
  }
  layout.drawHeader(c,{lines:scene.headline});
};
require('../../finance_v6_bridge.cjs');

