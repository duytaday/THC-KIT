'use strict';
const kit=require('../finance-v6-0.2.0/index.cjs');
const layout=require('../finance-v6-0.2.0/components/layout.cjs');
const referenceIntro=require('../finance-v6-0.2.0/components/intro.cjs');
const {createCanvas}=require(require.resolve('@napi-rs/canvas',{paths:[require.resolve('../finance-v6-0.2.0/index.cjs')]}));
const style=require('./style.json'), area=style.layout;
const {navy,ice,white,muted,gold,line}=kit.palette;
const smooth=v=>1-(1-Math.max(0,Math.min(1,v)))**3;
const plate=createCanvas(720,1280), plateCtx=plate.getContext('2d');
function text(c,s,x,y,size,col=white,bold=true,max=475,italic=false) {
  c.font=(italic?'italic 600 ':bold?'800 ':'500 ')+size+'px '+(italic?'Playfair':bold?'InterBold':'InterMedium');
  c.fillStyle=col;c.textAlign='center';c.textBaseline='alphabetic';c.fillText(s,x,y,max);
}
function box(c,x,y,w,h,r,color){c.fillStyle=color;c.beginPath();c.roundRect(x,y,w,h,r);c.fill();}
function path(c,points,color,width=3){c.beginPath();points.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y));c.strokeStyle=color;c.lineWidth=width;c.lineCap='round';c.lineJoin='round';c.stroke();}
function dot(c,x,y,r,color){c.beginPath();c.arc(x,y,r,0,2*Math.PI);c.fillStyle=color;c.fill();}
function money(c,x,y,col=gold){
  box(c,x-16,y-10,32,20,3,col);box(c,x-12,y-7,24,14,2,navy);dot(c,x,y,4,col);
}
function glyph(c,key,x,y,color){
  c.save();c.translate(x,y);
  if(key==='bank'){
    path(c,[[-28,-8],[0,-25],[28,-8],[-28,-8]],color);
    for(const a of [-19,0,19])path(c,[[a,-2],[a,19]],color,5);
    path(c,[[-28,25],[28,25]],color,4);
  }else if(key==='wallet'){
    box(c,-29,-17,58,38,7,color);box(c,-25,-13,50,30,5,navy);
    box(c,7,-4,25,13,3,color);dot(c,13,2,2,navy);
  }else if(key==='person'){
    dot(c,0,-11,10,color);c.beginPath();c.arc(0,19,19,Math.PI,2*Math.PI);c.strokeStyle=color;c.lineWidth=4;c.stroke();
  }else if(key==='shield'){
    path(c,[[0,-24],[20,-16],[17,7],[8,18],[0,24],[-8,18],[-17,7],[-20,-16],[0,-24]],color);
    path(c,[[-8,0],[-1,7],[10,-7]],color,3);
  }else{
    path(c,[[-20,-22],[12,-22],[21,-13],[21,23],[-20,23],[-20,-22]],color);
    for(const a of [-8,1,10])path(c,[[-11,a],[11,a]],color,2);
  }c.restore();
}
function face(c,im,rect,cam,circle=false){
  const [x,y,w,h]=rect;
  const crop=kit.resolveCameraCrop(im,cam,0,w/h);
  c.save();c.beginPath();
  if(circle)c.arc(x+w/2,y+h/2,w/2,0,Math.PI*2);else c.roundRect(x,y,w,h,18);
  c.clip();c.drawImage(im,...crop,x,y,w,h);c.restore();
}
function header(c,{lines}){
  text(c,lines[0],300,125,30,white,true);text(c,lines[1],300,166,38,ice,true);
  path(c,[[61,181],[539,181]],line,1);
}
kit.drawHeader=header;
function intro(c,s,n,im){
  // Render reference layers once, then place their source rectangles outside the portrait.
  const t=n/30,p=s.props;
  face(c,im,area.introFace,p.safeCamera);
  plateCtx.clearRect(0,0,720,1280);referenceIntro(t,{c:plateCtx,props:p});
  c.drawImage(plate,43,766,594,151,53,594,392,100);
  c.drawImage(plate,504,403,141,175,455,590,82,102);
  c.drawImage(plate,55,924,571,137,80,699,437,105);
  c.drawImage(plate,87,1069,508,90,139,800,319,56);
}
function spread(c,p,n){
  const k=p.reveal.map(a=>smooth((n-a)/13)), [a,b]=p.rates;
  for(const [i,title,v] of [[0,'Huy động',a],[1,'Cho vay',b]]){
    if(!k[i])continue;
    const y=365+i*99;
    text(c,title,163,y,32,white,true,172);
    text(c,v+'%',465,y,40,i?gold:ice,true,105);
    box(c,84,y+19,428,15,7,'#213d53');
    box(c,84,y+19,Math.max(2,428*v/b*k[i]),15,7,i?gold:ice);
  }
  if(k[2]){
    c.save();c.globalAlpha=k[2];box(c,66,539,470,116,18,'#173850');
    text(c,b+' − '+a+' = '+(b-a)+' điểm phần trăm',301,586,34,white,true,444);
    text(c,'Trước chi phí và dự phòng',301,627,26,muted,false,434);c.restore();
  }
}
function diagram(c,p,n){
  const k=p.reveal.map(f=>smooth((n-f+.5)/16)), xs=[134,301,467];
  if(p.demo==='flow'){
    for(let i=0;i<2;i++){
      const lo=xs[i]+45,hi=xs[i+1]-46;
      path(c,[[lo,470],[hi,470]],line);path(c,[[hi-7,464],[hi,470],[hi-7,476]],muted,2);
      if(k[i+1]>0)money(c,lo+(hi-lo)*k[i+1],470);
    }
    ['wallet','bank','person'].forEach((g,i)=>{
      if(!k[i])return;c.save();c.globalAlpha=k[i];glyph(c,g,xs[i],469,ice);
      text(c,p.items[i],xs[i],553,26,white,true,152);c.restore();
    });
  }else if(p.demo==='costs'){
    p.items.forEach((v,i)=>{
      if(!k[i])return;const y=365+100*i;
      c.save();c.globalAlpha=k[i];c.translate((1-k[i])*18,0);
      box(c,71,y,461,77,13,'#14334c');glyph(c,['person','receipt','shield'][i],119,y+37,i===2?gold:ice);
      text(c,v,320,y+48,31,white,true,320);c.restore();
    });
  }else if(p.demo==='services'){
    const centers=[172,431];
    centers.forEach((x,i)=>{
      if(!k[i])return;c.save();c.globalAlpha=k[i];
      for(let j=2;j>=0;j--)box(c,x-83+j*3,397+j*5,166,99,10,j?'#294459':i?'#705c35':'#225471');
      text(c,p.items[i],x,457,39,white,true,140);c.restore();
    });
    if(k[1]){
      const x=255+93*k[1];path(c,[[252,434],[x,434]],ice,3);path(c,[[x-8,427],[x,434],[x-8,441]],ice,3);
    }
    if(k[2]){c.save();c.globalAlpha=k[2];text(c,p.items[2],301,595,32,white,true,450);c.restore();}
  }else{
    p.items.forEach((v,i)=>{
      if(!k[i])return;const y=379+87*i,ex=315+43*k[i],ey=y+(466-y)*k[i];
      box(c,61,y-26,246,53,11,'#14334c');text(c,v,183,y+9,25,i===1?gold:ice,true,225);
      path(c,[[308,y],[ex,ey]],i===1?gold:ice,2);dot(c,ex,ey,4,gold);
    });glyph(c,'receipt',453,442,white);text(c,p.result,452,512,27,white,true,161);
  }
}
kit.drawScene=function(c,s,n,assets){
  const p=s.props, im=assets.presenter;
  c.fillStyle=navy;c.fillRect(0,0,720,1280);
  if(s.component==='intro')intro(c,s,n,im);
  else if(s.component==='explain'){
    text(c,p.kicker||'HAI MỨC LÃI SUẤT',301,237,24,ice,true);
    text(c,p.title||'Chênh lệch đến từ đâu?',301,299,42,white,false,484,true);
    if(p.demo==='spread')spread(c,p,n);else diagram(c,p,n);
    face(c,im,area.demoFace,p.safeCamera,true);
  }else if(s.component==='cta'){
    const phase=48.2+n/30,[x,y,w,h]=area.ctaFace;
    c.save();c.globalAlpha=smooth(n/10.5);face(c,im,area.ctaFace,p.safeCamera,true);c.restore();
    c.beginPath();c.arc(x+w/2,y+h/2,w/2+2,0,Math.PI*2);c.strokeStyle=ice;c.lineWidth=1.8;c.stroke();
    c.save();const z=w/452;c.translate(x-124*z,y-424*z);c.scale(z,z);
    layout.drawCTA(phase,{c,question:p.question,action:phase<56.2?'BÌNH LUẬN':'THEO DÕI',actionStart:phase<56.2?55.12:56.2});c.restore();
  }else{
    face(c,assets.broll,[55,264,493,435],{fromZoom:1,toZoom:1,center:[.5,.5]});
    text(c,p.label,301,765,38,white,true,477);
  }
  header(c,{lines:s.headline});
};
require('../../finance_v6_bridge.cjs');
