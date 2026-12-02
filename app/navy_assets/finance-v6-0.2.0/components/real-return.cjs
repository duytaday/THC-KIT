'use strict';
// V6 large-stage causal demo: printing calculator -> one result receipt -> inflation inspection -> purchasing power.
// No invented return values, chart data, or nominal-minus-inflation identity.
const P={navy:'#07182e',white:'#f5f7fb',ice:'#89c8ff',muted:'#b4c4d8',line:'#355776'};
const T={start:1304/30,sourceLand:43.87,printStart:43.9,printLand:44.3,wideStart:44.05,wideEnd:44.72,receiptInspectStart:44.3,receiptInspectLand:45.2,lensStart:44.98,lensLand:45.36,scanStart:45.1,scanLand:45.48,receiptExitStart:45.72,receiptExitLand:46.39,bagStart:46.02,bagLand:46.39,end:1446/30};
const clamp=x=>Math.max(0,Math.min(1,x)),ease=x=>1-(1-clamp(x))**3,mix=(a,b,q)=>a+(b-a)*q;
function drawRealReturn(t,{c,W=720,H=1280}){
 if(t<T.start||t>=T.end)return false;c.save();c.scale(W/720,H/1280);
 const p=(s,e)=>ease((t-s)/(e-s));
 const text=(s,x,y,z=26,col=P.white,k='medium',max=580)=>{c.save();s=String(s).normalize('NFC');const f=size=>k==='italic'?`italic 600 ${size}px Playfair`:`${k==='bold'?800:500} ${size}px ${k==='bold'?'InterBold':'InterMedium'}`;c.font=f(z);const w=c.measureText(s).width;if(w>max)c.font=f(z*max/w);c.textAlign='center';c.textBaseline='alphabetic';c.fillStyle=col;c.fillText(s,x,y);c.restore()};
 const line=(x,y,xx,yy,col=P.ice,w=2)=>{c.beginPath();c.moveTo(x,y);c.lineTo(xx,yy);c.strokeStyle=col;c.lineWidth=w;c.lineCap='round';c.stroke()};
 const rr=(x,y,w,h,r,fill,stroke)=>{c.beginPath();c.roundRect(x,y,w,h,r);if(fill){c.fillStyle=fill;c.fill()}if(stroke){c.strokeStyle=stroke;c.lineWidth=1.1;c.stroke()}};
 const alpha=(q,fn)=>{if(q<=0)return;c.save();c.globalAlpha*=q;fn();c.restore()};
 const shadow=(x,y,rx,ry,a=.24)=>{c.save();let g=c.createRadialGradient(x,y,1,x,y,rx);g.addColorStop(0,`rgba(0,3,13,${a})`);g.addColorStop(1,'rgba(0,3,13,0)');c.translate(x,y);c.scale(1,ry/rx);c.fillStyle=g;c.translate(-x,-y);c.beginPath();c.arc(x,y,rx,0,2*Math.PI);c.fill();c.restore()};
 function calculator(cx,cy,scale,angle,press){
  c.save();c.translate(cx,cy);c.rotate(angle);c.scale(scale,scale*.95);
  // The result receipt is a separate moving object, emitted at the output slot.
  // Extruded, beveled body. The camera angle belongs only to this prop.
  rr(-66,-93,132,202,16,'#0b1c2d','#294b67');
  let body=c.createLinearGradient(-65,-100,70,90);body.addColorStop(0,'#466b88');body.addColorStop(.22,'#204460');body.addColorStop(1,'#102b43');
  rr(-70,-102,132,202,16,body,'#8abbdc');
  rr(-48,-110,90,9,4,'#07111d','#56819f');
  let display=c.createLinearGradient(-54,-84,46,-34);display.addColorStop(0,'#091c2c');display.addColorStop(1,'#173f53');rr(-54,-84,101,45,7,display,'#6e9bb6');
  line(-28,-65,20,-65,P.muted,2);line(-38,-50,31,-50,'#c8f1ff',2.5);
  // Real keypad positions identify a calculator; digits are controls, not financial claims.
  const labels=[['7','8','9'],['4','5','6'],['1','2','3'],['0','·','=']];
  for(let row=0;row<4;row++)for(let col=0;col<3;col++){
   const x=-53+col*34,y=-23+row*27,isEq=row===3&&col===2,down=isEq?press*2:0;
   rr(x,y+3,27,22,5,'#071624');
   rr(x,y+down,27,21,5,isEq?'#8acafa':'#345a76',isEq?'#cceaff':'#638aa6');
   text(labels[row][col],x+13.5,y+15+down,13,isEq?'#0b263e':P.white,'bold',23);
  }
  line(-53,-94,38,-94,'rgba(229,248,255,.65)',1.1);c.restore();
 }
 function lens(cx,cy,q,scale=1){
  c.save();c.translate(cx,cy);c.rotate(mix(-.28,-.12,q));c.scale((.88+.12*q)*scale,scale);
  // Metal handle in perspective, glass ring, and clipped inspection sweep.
  c.save();c.rotate(-.68);let hg=c.createLinearGradient(-9,0,9,0);hg.addColorStop(0,'#16364c');hg.addColorStop(.45,'#91bed8');hg.addColorStop(1,'#315b75');rr(-8,52,16,60,8,hg,'#83aec9');c.restore();
  let rim=c.createLinearGradient(-64,-62,64,62);rim.addColorStop(0,'#def3ff');rim.addColorStop(.22,'#7aa9c7');rim.addColorStop(.48,'#17374e');rim.addColorStop(.68,'#b5e0fa');rim.addColorStop(1,'#426d8b');
  c.beginPath();c.arc(0,0,64,0,2*Math.PI);c.arc(0,0,56,0,2*Math.PI,true);c.fillStyle=rim;c.fill('evenodd');
  let g=c.createRadialGradient(-22,-24,5,0,0,58);g.addColorStop(0,'rgba(204,236,255,.18)');g.addColorStop(.5,'rgba(60,129,175,.05)');g.addColorStop(1,'rgba(9,31,52,.34)');c.beginPath();c.arc(0,0,56,0,2*Math.PI);c.fillStyle=g;c.fill();
  c.save();c.beginPath();c.arc(0,0,54,0,2*Math.PI);c.clip();
  for(let i=-2;i<=2;i++){line(-52,i*18,52,i*18,'rgba(153,204,238,.17)',1);line(i*18,-52,i*18,52,'rgba(153,204,238,.17)',1)}
  const scan=clamp((t-T.scanStart)/(T.scanLand-T.scanStart)),x=-80+160*scan;let sheen=c.createLinearGradient(x-18,0,x+18,0);sheen.addColorStop(0,'rgba(235,249,255,0)');sheen.addColorStop(.5,'rgba(235,249,255,.46)');sheen.addColorStop(1,'rgba(235,249,255,0)');c.fillStyle=sheen;c.transform(1,0,-.38,1,0,0);c.fillRect(x-20,-70,40,140);c.restore();
  // The inspected receipt remains visible through the glass; no clock-like glyph.
  c.beginPath();c.arc(0,0,56,Math.PI*1.14,Math.PI*1.8);c.strokeStyle='rgba(240,251,255,.75)';c.lineWidth=2;c.stroke();c.restore();
 }
 function bag(cx,cy,q,scale=1){
  c.save();c.translate(cx,cy+mix(23,0,q));c.rotate(mix(.12,0,q));c.scale((.9+.1*q)*scale,(.9+.1*q)*scale);
  // Dimensional paper shopping bag and a visible side gusset.
  c.beginPath();c.moveTo(-55,-42);c.lineTo(43,-51);c.lineTo(60,77);c.lineTo(-63,77);c.closePath();
  let front=c.createLinearGradient(-62,-40,62,70);front.addColorStop(0,'#92c8e8');front.addColorStop(.43,'#518caf');front.addColorStop(1,'#244d6b');c.fillStyle=front;c.fill();c.strokeStyle='#a1cee7';c.lineWidth=1.6;c.stroke();
  c.beginPath();c.moveTo(43,-51);c.lineTo(61,-35);c.lineTo(71,64);c.lineTo(60,77);c.closePath();c.fillStyle='#1b3e58';c.fill();c.strokeStyle='#699cbc';c.lineWidth=1.1;c.stroke();
  c.beginPath();c.moveTo(-31,-40);c.bezierCurveTo(-34,-104,26,-109,27,-45);c.strokeStyle='#142e45';c.lineWidth=9;c.stroke();c.strokeStyle='#b4dcef';c.lineWidth=3;c.stroke();
  // Basket emblem makes the object semantic without made-up item counts or prices.
  c.beginPath();c.moveTo(-26,5);c.lineTo(24,5);c.lineTo(18,39);c.lineTo(-20,39);c.closePath();c.strokeStyle='#e6f7ff';c.lineWidth=2.6;c.stroke();line(-15,5,-2,-12,'#e6f7ff',2.6);line(13,5,1,-12,'#e6f7ff',2.6);line(-9,15,-7,30,'#d4edfb',1.7);line(6,15,5,30,'#d4edfb',1.7);
  line(-52,66,51,66,'rgba(214,240,255,.25)',1);c.restore();
 }
 function beam(x0,x1,y,q){if(q<=0)return;const end=mix(x0,x1,q);c.save();c.globalAlpha*=q;c.shadowColor=P.ice;c.shadowBlur=8;line(x0,y,end,y,'rgba(137,200,255,.85)',2);c.shadowBlur=0;c.beginPath();c.arc(end,y,3.3,0,2*Math.PI);c.fillStyle=P.white;c.fill();if(q>.98){line(x1-6,y-4,x1,y,P.ice,1.5);line(x1-6,y+4,x1,y,P.ice,1.5)}c.restore()}
 function receipt(cx,cy,scale,angle,adjusted){
  c.save();c.translate(cx,cy);c.rotate(angle);c.scale(scale,scale);
  c.shadowColor='rgba(0,7,18,.35)';c.shadowBlur=12;c.shadowOffsetY=5;
  // A cut-paper result slip; ruled entries are intentionally non-numerical.
  c.beginPath();c.moveTo(-42,-60);c.lineTo(32,-60);c.lineTo(42,-50);c.lineTo(42,52);
  for(let x=42;x>=-42;x-=7)c.lineTo(x,52+((42-x)/7%2===0?5:0));
  c.lineTo(-42,-60);c.closePath();
  let paper=c.createLinearGradient(-42,-60,42,60);paper.addColorStop(0,adjusted>.5?'#def2ff':'#e5edf2');paper.addColorStop(1,adjusted>.5?'#8ac6ed':'#b6cedc');c.fillStyle=paper;c.fill();c.shadowColor='transparent';
  c.beginPath();c.moveTo(32,-60);c.lineTo(32,-49);c.lineTo(42,-50);c.closePath();c.fillStyle='#8ba8bd';c.fill();
  line(-26,-36,23,-36,'#183c55',4);
  for(let i=0;i<4;i++)line(-28,-18+i*12,27-(i%2)*8,-18+i*12,'#55788f',1.8);
  if(adjusted>0){
   c.save();c.globalAlpha*=adjusted;const scale=1+.09*(1-adjusted);c.translate(18,30);c.scale(scale,scale);c.rotate(-.12);
   c.beginPath();c.arc(0,0,14,0,2*Math.PI);c.fillStyle='#173f60';c.fill();c.strokeStyle='#dcf4ff';c.lineWidth=1;c.stroke();line(-7,0,-2,5,'#dff5ff',2.2);line(-2,5,8,-7,'#dff5ff',2.2);c.restore();
  }
  c.restore();
 }
 const appear=p(T.start,T.sourceLand),wide=p(T.wideStart,T.wideEnd),l=p(T.lensStart,T.lensLand),b=p(T.bagStart,T.bagLand),print=p(T.printStart,T.printLand),into=p(T.receiptInspectStart,T.receiptInspectLand),out=p(T.receiptExitStart,T.receiptExitLand),stamp=p(T.scanLand-.10,T.scanLand);
 alpha(appear,()=>text('lợi nhuận thực',340,338+12*(1-appear),54,P.white,'italic'));
 // The larger stage belongs to the explanation; the parent presenter sits below y970.
 alpha(wide*.7,()=>{c.beginPath();c.moveTo(72,735);c.lineTo(587,735);c.lineTo(626,765);c.lineTo(51,765);c.closePath();let g=c.createLinearGradient(0,735,0,766);g.addColorStop(0,'rgba(61,113,151,.1)');g.addColorStop(1,'rgba(18,54,82,.36)');c.fillStyle=g;c.fill();line(51,766,626,766,'rgba(114,173,214,.25)',1)});
 const sx=mix(340,150,wide),sy=mix(600,620,wide),ss=mix(1.50,1.22,wide);
 // A single conceptual slip feeds out, is inspected, then reaches real purchasing power.
 let rx=mix(sx+8,346,into),ry=mix(sy-40-95*print,616,into),rs=mix(1.05,1.30,into),ra=mix(-.12,0,into);
 rx=mix(rx,535,out);ry=mix(ry,588,out);rs=mix(rs,1.02,out);ra=mix(ra,.08,out);
 beam(233,263,621,p(44.8,45.24));beam(430,458,621,p(45.72,46.30));
 alpha(appear,()=>shadow(sx,751,64*ss,13));
 if(into<.04)alpha(print,()=>receipt(rx,ry,rs,ra,0));
 alpha(appear,()=>calculator(sx,sy+18*(1-appear),ss*(.94+.06*appear),mix(-.12,-.035,wide),Math.sin(Math.PI*clamp((t-43.82)/.3))));
 if(into>=.04)alpha(print,()=>receipt(rx,ry,rs,ra,stamp));
 alpha(l,()=>{shadow(346,751,80,11);lens(346,616,l,1.24)});
 alpha(b,()=>{shadow(535,751,82,12);bag(535,653,b,1.24)});
 alpha(appear,()=>{text('LỢI NHUẬN',mix(340,150,wide),812,32,P.white,'bold',190);text('danh nghĩa',mix(340,150,wide),855,30,P.muted,'medium',190)});
 alpha(l,()=>{text('ĐIỀU CHỈNH',346,812,32,P.muted,'bold',190);text('LẠM PHÁT',346,855,32,P.ice,'bold',190)});
 alpha(b,()=>{text('SỨC MUA',535,812,34,P.white,'bold',190);text('THỰC',535,855,34,P.ice,'bold',190)});
 // Clarify the spoken shortcut without crowding this short shot with an unreadable formula.
 alpha(p(46.39,46.67),()=>{line(100,883,580,883,P.line,1);text('Phép trừ hai tỷ lệ là xấp xỉ',340,920,30,P.muted,'medium',580)});
 c.restore();return true;
}
module.exports=drawRealReturn;module.exports.drawRealReturn=drawRealReturn;module.exports.ANCHORS=T;
