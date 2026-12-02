'use strict';
const {drawFinance}=require('./finance.cjs');
const mechanics=require('../../../src/templates/talking-head/finance/mechanics-v1.cjs');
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
  text(c,lines[0],301,127,37,white,true);text(c,lines[1],301,172,46,ice,true);
  path(c,[[61,181],[539,181]],line,1);
}
kit.drawHeader=header;
function intro(c,s,n,im){
  // Render reference layers once, then place their source rectangles outside the portrait.
  const t=n/30,p=s.props;
  face(c,im,area.introFace,p.safeCamera);
  plateCtx.clearRect(0,0,720,1280);referenceIntro(t,{c:plateCtx,props:p});
  c.drawImage(plate,43,766,594,151,50,613,408,104);
  c.drawImage(plate,504,403,141,175,461,612,89,110);
  c.drawImage(plate,55,924,571,72,54,720,495,56);
  c.save();c.globalAlpha=smooth((t-2.30)/.42);
  text(c,p.question,301,804,34,white,false,484,true);c.restore();
  c.save();c.globalAlpha=smooth((t-.55)/.40);
  text(c,p.name,301,832,23,ice,true,465);
  text(c,p.role,301,852,18,muted,false,465);c.restore();
}
function spread(c,p,n){
  const k=p.reveal.map(a=>smooth((n-a)/13)), [a,b]=p.rates;
  for(const [i,title,v] of [[0,'Huy động',a],[1,'Cho vay',b]]){
    if(!k[i])continue;
    const y=383+i*110;
    text(c,title,175,y,44,white,true,235);
    text(c,v+'%',456,y,65,i?gold:ice,true,172);
    box(c,53,y+16,495,23,10,'#213d53');
    box(c,53,y+16,Math.max(2,495*v/b*k[i]),23,10,i?gold:ice);
  }
  if(k[2]){
    c.save();c.globalAlpha=k[2];box(c,53,547,495,124,18,'#173850');
    text(c,b+' − '+a+' = '+(b-a)+' điểm phần trăm',301,600,46,white,true,474);
    text(c,'Trước chi phí và dự phòng',301,648,34,muted,false,468);c.restore();
  }
}
function diagram(c,p,n){
  const k=p.reveal.map(f=>smooth((n-f+.5)/16)), xs=[134,301,467];
  if(p.demo==='flow'){
    box(c,53,326,494,104,18,'#16384e');
    glyph(c,'bank',120,376,ice);text(c,p.items[0],346,394,55,white,true,320);
    for(const [i,name] of [[1,'Thu lãi'],[2,'Giải ngân']]){
      if(!k[i])continue;
      const y=i===1?465:574, inward=i===1, col=inward?gold:ice;
      c.save();c.globalAlpha=k[i];box(c,53,y,494,87,13,'#102a40');
      const from=inward?190:88,to=inward?88:190;
      path(c,[[from,y+43],[to,y+43]],col,3);
      const dx=inward?9:-9;
      path(c,[[to+dx,y+35],[to,y+43],[to+dx,y+51]],col,3);
      money(c,from+(to-from)*k[i],y+24,col);
      text(c,p.items[i],362,y+40,40,col,true,323);
      text(c,name,362,y+73,25,muted,false,300);c.restore();
    }
  }else if(p.demo==='costs'){
    p.items.forEach((v,i)=>{
      if(!k[i])return;const y=323+113*i;
      c.save();c.globalAlpha=k[i];c.translate((1-k[i])*18,0);
      box(c,53,y,494,97,13,'#14334c');glyph(c,['person','receipt','shield'][i],112,y+48,i===2?gold:ice);
      text(c,v,332,y+65,45,white,true,390);c.restore();
    });
  }else if(p.demo==='services'){
    const i=k[2]>0?2:k[1]>0?1:0, tick=k[i];
    box(c,53,323,494,326,20,'#12314a');
    for(let j=0;j<3;j++)box(c,76+j*150,347,144,6,3,j<=i?ice:line);
    c.save();c.globalAlpha=.3+.7*tick;c.translate(0,(1-tick)*12);
    if(i===0){
      box(c,304,398,108,123,12,'#294a64');box(c,321,412,74,41,5,navy);
      for(let j=0;j<6;j++)dot(c,335+(j%3)*20,471+Math.floor(j/3)*18,4,ice);
      const x=141+45*tick;box(c,x,408,130,78,8,'#45657a');box(c,x+11,426,34,23,4,gold);
    }else if(i===1){
      for(const [x,letter,col] of [[179,'A',ice],[426,'B',gold]]){
        dot(c,x,460,44,col);dot(c,x,460,35,navy);text(c,letter,x,474,40,col);
      }
      const x=234+114*tick;
      path(c,[[232,442],[x,442],[x-9,435]],ice,4);
      path(c,[[370,480],[603-x,480],[612-x,488]],gold,4);
    }else{
      c.save();c.translate(300,462);c.scale(2.1,2.1);glyph(c,'receipt',0,0,ice);c.restore();
      money(c,193+46*tick,505,gold);
    }
    text(c,p.items[i],301,603,51,white,true,460);c.restore();
  }else{
    box(c,55,355,488,108,17,'#19394d');
    glyph(c,'bank',117,408,ice);text(c,p.items[0],350,428,55,white,true,316);
    for(let i=1;i<=2;i++){
      if(!k[i])continue;
      const x=i===1?58:313,col=i===1?ice:gold,center=x+116;
      c.save();c.globalAlpha=k[i];
      path(c,[[center,520],[center,489],[301,475]],col,3);
      box(c,x,525,231,115,15,'#112d42');
      if(i===1)text(c,'%',center,574,39,col);
      else glyph(c,'receipt',center,557,col);
      text(c,p.items[i],center,621,39,white,true,214);c.restore();
    }
  }
}
kit.drawScene=function(c,s,n,assets){
  const p=s.props, im=assets.presenter;
  c.fillStyle=navy;c.fillRect(0,0,720,1280);
  if(s.component==='intro')intro(c,s,n,im);
  else if(s.component==='explain'){
    text(c,p.kicker||'HAI MỨC LÃI SUẤT',301,226,29,ice,true);
    text(c,p.title||'Chênh lệch đến từ đâu?',301,296,53,white,false,484,true);
    const card=(s.financeClips||[]).find(clip=>n>=clip.start && n<clip.start+clip.duration);
    const fx=(s.financeClips||[]).find(clip=>clip.id==='fin-arrows-exchange');
    const fxActive=p.demo==='services' && fx && n>=fx.start && n<p.reveal[2];
    if(p.demo==='spread' || fxActive){
      c.save();c.translate(52,320);
      if(p.demo==='spread')mechanics.rateSpread(c,n,p);
      else mechanics.exchange(c,n-fx.start,{sellAt:Math.min(style.financeMechanics.fxMaxLegIntroFrames,Math.round((p.reveal[2]-fx.start)*style.financeMechanics.fxSellFraction))});
      c.restore();
    }else if(p.demo==='costs'){
      box(c,53,325,495,71,9,'#17364b');
      text(c,'Thu nhập từ lãi',301,374,38,white,true,460);
      for(let i=0;i<p.items.length;i++){
        const y=415+81*i, k=smooth((n-p.reveal[i]+1)/10);
        path(c,[[65,y+59],[538,y+59]],line,1);
        if(k){
          c.save();c.globalAlpha=k;
          text(c,'−',91,y+41,44,gold);text(c,p.items[i],314,y+41,41,white,true,395);
          c.restore();
        }
      }
    }else if(p.demo==='services' && (!card || card.id!=='fin-candles'))diagram(c,p,n);
    else if(card)drawFinance(c,card,n-card.start,{box,text,ice,gold,white,navy});
    else diagram(c,p,n);
    face(c,im,area.demoFace,p.safeCamera,true);
  }else if(s.component==='cta'){
    const phase=48.2+n/30,[x,y,w,h]=area.ctaFace;
    c.save();c.globalAlpha=smooth(n/10.5);face(c,im,area.ctaFace,p.safeCamera,true);c.restore();
    c.beginPath();c.arc(x+w/2,y+h/2,w/2+2,0,Math.PI*2);c.strokeStyle=ice;c.lineWidth=1.8;c.stroke();
    c.save();const z=w/452;c.translate(x-124*z,y-424*z);c.scale(z,z);
    layout.drawCTA(phase,{c,question:p.question,action:phase<56.2?'BÌNH LUẬN':'THEO DÕI',actionStart:phase<56.2?55.12:56.2});c.restore();
  }else{
    face(c,assets.broll,[51,200,501,537],{fromZoom:1,toZoom:1,center:[.5,.5]});
    text(c,p.label,301,813,47,white,true,489);
  }
  header(c,{lines:s.headline});
};
require('../../finance_v6_bridge.cjs');
