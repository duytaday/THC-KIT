const fs=require('node:fs'),path=require('node:path');require('./charts.js');const {scenes}=globalThis.financeCharts;
const [out,assets,...ids]=process.argv.slice(2);
for(const id of ids){const dir=path.join(out,id);fs.mkdirSync(dir,{recursive:true});
fs.copyFileSync(path.join(__dirname,'charts.js'),path.join(dir,'charts.js'));fs.copyFileSync(path.join(assets,'gsap.min.js'),path.join(dir,'gsap.min.js'));
const frames=scenes[id][0];fs.writeFileSync(path.join(dir,'index.html'),`<!doctype html><html lang="vi"><meta charset="utf-8"><style>*{margin:0}body{background:#091f34}</style><script src="gsap.min.js"></script><script src="charts.js"></script><div id="main" data-composition-id="main" data-width="606" data-height="424" data-start="0" data-fps="30" data-duration="${frames/30}"></div><script>const model={f:0}, view=document.getElementById('main'),draw=()=>{view.innerHTML=financeCharts.chart('${id}',model.f)};draw();const tl=gsap.timeline({paused:true});tl.to(model,{f:${frames},duration:${frames/30},ease:'none',onUpdate:draw});window.__timelines={main:tl}</script></html>`)}

