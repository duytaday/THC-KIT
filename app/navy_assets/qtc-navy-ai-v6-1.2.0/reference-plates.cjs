'use strict';
const kit=require('../finance-v6-0.2.0/index.cjs');
const layout=require('../finance-v6-0.2.0/components/layout.cjs');
const inherited=kit.drawScene;
const {navy,ice,white,muted,gold,line}=kit.palette;
const ease=x=>1-(1-Math.max(0,Math.min(1,x)))**3;
function rect(c,x,y,w,h,r,color){
  c.fillStyle=color;c.beginPath();c.roundRect(x,y,w,h,r);c.fill();
}
function node(c,x,y,r,color){
  c.fillStyle=color;c.beginPath();c.arc(x,y,r,0,2*Math.PI);c.fill();
}
function label(c,str,x,y,size,color=white,align='center',bold=false,max=600){
  c.textAlign=align;c.textBaseline='alphabetic';c.fillStyle=color;
  c.font=(bold?'800 ':'500 ')+size+'px '+(bold?'InterBold':'InterMedium');
  c.fillText(str,x,y,max);
}
function flow(c,p,k){
  const xs=[135,360,585], y=635;
  for(let i=0;i<2;i++){
    const start=xs[i]+44, end=xs[i+1]-44;
    rect(c,start,y-2,end-start,4,2,line);
    const f=k[i+1]; if(f>0){rect(c,start,y-2,Math.max(2,(end-start)*f),4,2,ice);node(c,start+(end-start)*f,y,6,gold);}
  }
  xs.forEach((x,i)=>{
    if(!k[i])return;
    c.save();c.globalAlpha=k[i];c.translate(0,10*(1-k[i]));
    node(c,x,y,42,'#193c56');node(c,x,y,24,'#28516c');
    label(c,String(i+1),x,y+11,32,ice,'center',true);
    label(c,p.items[i],x,y+100,29,white,'center',true,191);c.restore();
  });
}
function costs(c,p,k){
  p.items.forEach((text,i)=>{
    if(!k[i])return;
    const y=470+128*i;
    c.save();c.globalAlpha=k[i];c.translate(18*(1-k[i]),0);
    rect(c,76,y,568,104,15,'#143049');
    rect(c,76,y+15,4,74,2,i===2?gold:ice);
    label(c,String(i+1).padStart(2,'0'),109,y+64,24,muted,'left');
    label(c,text,178,y+66,36,white,'left',true,410);c.restore();
  });
}
function services(c,p,k){
  const q=layout.createPainter(c);
  const x=[214,505];
  x.forEach((cx,i)=>{
    if(!k[i])return;
    c.save();c.globalAlpha=k[i];c.translate(0,12*(1-k[i]));
    rect(c,cx-123,453,246,205,25,'#17364d');
    label(c,p.items[i],cx,575,45,i?gold:ice,'center',true,202);
    c.restore();
  });
  if(k[1]){
    let end=218+282*k[1];
    q.line(218,710,end,710,ice,4);
    node(c,end,710,7,ice);
  }
  if(k[2]){c.save();c.globalAlpha=k[2];label(c,p.items[2],360,806,35,white,'center',true);c.restore();}
}
function drivers(c,p,k){
  const y=[490,625,760];
  y.forEach((cy,i)=>{
    if(!k[i])return;
    c.save();c.globalAlpha=k[i];const end=330+77*k[i];
    rect(c,62,cy-42,268,84,20,'#15374f');
    label(c,p.items[i],196,cy+12,29,i===1?gold:ice,'center',true,240);
    layout.createPainter(c).line(330,cy,end,625+(cy-625)*(1-k[i]),muted,2);
    c.restore();
  });
  node(c,407,625,6,gold);
  label(c,p.result,535,638,34,white,'center',true,232);
}
const drawings={flow,costs,services,drivers};
kit.drawScene=function(c,scene,n,assets){
  const p=scene.props,draw=drawings[p.demo];
  if(!draw)return inherited(c,scene,n,assets);
  c.fillStyle=navy;c.fillRect(0,0,720,1280);
  const q=layout.createPainter(c);
  q.text(p.kicker,360,300,25,ice,'bold',580);
  q.text(p.title,360,385,52,white,'italic',622);
  draw(c,p,p.reveal.map(f=>ease((n-f+.5)/14)));
  layout.drawPresenterCircle(c,{source:assets.presenter,crop:kit.resolveCameraCrop(assets.presenter,p.presenterCamera,0,1),center:[350,1088],radius:108});
  layout.drawHeader(c,{lines:scene.headline});
};
require('../qtc-navy-ai-v6-1.1.0/reference-plates.cjs');
