'use strict';
// Topic-specific opening. Amount and horizon come from the original hypothetical narration.
// No fabricated return, profit counter, currency conversion or market data is drawn.
const ANCHORS=Object.freeze({cashStart:.04,cashSettled:.36,identityStart:.55,identitySettled:.95,timeStart:1.53,timeSettled:2.24,questionStart:2.30,questionSettled:2.72,end:143/30});
const P={navy:'#07182e',white:'#f5f7fb',ice:'#89c8ff',muted:'#b4c4d8',line:'#355776'};
const clamp=x=>Math.max(0,Math.min(1,x)),ease=x=>1-(1-clamp(x))**3;
function drawIntro(t,{c,images={},W=720,H=1280,props={}}){
 if(t<0||t>=ANCHORS.end)return false;
 c.save();c.scale(W/720,H/1280);
 const prog=(s,d=.36)=>ease((t-s)/d);
 const alpha=(q,fn)=>{if(q<=0)return;c.save();c.globalAlpha*=q;fn();c.restore()};
 const line=(x,y,xx,yy,col=P.ice,w=2)=>{c.beginPath();c.moveTo(x,y);c.lineTo(xx,yy);c.strokeStyle=col;c.lineWidth=w;c.lineCap='round';c.stroke()};
 const box=(x,y,w,h,r,fill,stroke)=>{c.beginPath();c.roundRect(x,y,w,h,r);if(fill){c.fillStyle=fill;c.fill()}if(stroke){c.strokeStyle=stroke;c.lineWidth=1.4;c.stroke()}};
 const dot=(x,y,r,col)=>{c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.fillStyle=col;c.fill()};
 const text=(s,x,y,z=28,col=P.white,kind='medium',max=570,align='center')=>{s=String(s).normalize('NFC');const family=kind==='italic'?'Playfair':kind==='bold'?'InterBold':'InterMedium',f=kind==='italic'?`italic 600 ${z}px ${family}`:`${kind==='bold'?800:500} ${z}px ${family}`;c.font=f;const width=c.measureText(s).width;if(width>max)c.font=f.replace(`${z}px`,`${z*max/width}px`);c.fillStyle=col;c.textAlign=align;c.textBaseline='alphabetic';c.fillText(s,x,y)};
 // A continuous navy light falloff makes the diagram readable without dimming the face.
 const scrim=c.createLinearGradient(0,695,0,1280);scrim.addColorStop(0,'rgba(7,24,46,0)');scrim.addColorStop(.22,'rgba(7,24,46,.77)');scrim.addColorStop(.58,'rgba(7,24,46,.96)');scrim.addColorStop(1,P.navy);c.fillStyle=scrim;c.fillRect(0,695,720,585);
 box(49,226,253,47,14,'rgba(7,24,46,.9)',P.line);text((props.badge||'VÍ DỤ GIẢ ĐỊNH'),175.5,261,28,P.muted,'bold',229);
 const cash=prog(ANCHORS.cashStart,ANCHORS.cashSettled-ANCHORS.cashStart);
 alpha(cash,()=>{
  const yy=780+16*(1-cash);c.save();c.shadowColor='rgba(0,6,18,.4)';c.shadowBlur=20;c.shadowOffsetY=9;
  let g=c.createLinearGradient(54,yy,628,yy+128);g.addColorStop(0,'rgba(32,67,97,.93)');g.addColorStop(1,'rgba(11,34,59,.94)');box(54,yy,574,128,22,g,'#527899');c.restore();
  const glint=clamp((t-.07)/.65);if(glint>0&&glint<1){c.save();c.globalAlpha=.34*Math.sin(Math.PI*glint);const xx=76+510*glint;let band=c.createLinearGradient(xx-42,0,xx+42,0);band.addColorStop(0,'rgba(137,200,255,0)');band.addColorStop(.5,P.ice);band.addColorStop(1,'rgba(137,200,255,0)');line(xx-42,yy+2,xx+42,yy+2,band,2.5);c.restore()}
  text((props.kicker||'TIỀN MẶT TRONG VÍ DỤ'),340,yy+34,28,P.muted,'bold',526);
  text((props.amountLabel||'100 triệu đồng'),340,yy+108,61,P.white,'bold',526);
 });
 const time=prog(ANCHORS.timeStart,ANCHORS.timeSettled-ANCHORS.timeStart);
 // A single timepiece, outside the face, introduces elapsed time rather than trading performance.
 alpha(time,()=>{
  const cx=573,cy=464,r=43;
  c.save();c.shadowColor='rgba(0,8,25,.35)';c.shadowBlur=14;dot(cx,cy,r+7,'rgba(7,24,46,.88)');c.restore();
  c.beginPath();c.arc(cx,cy,r,0,Math.PI*2);c.strokeStyle='#7da6c3';c.lineWidth=1.5;c.stroke();
  for(let i=0;i<12;i++){let a=i*Math.PI/6-Math.PI/2;line(cx+Math.cos(a)*(r-4),cy+Math.sin(a)*(r-4),cx+Math.cos(a)*(r-10),cy+Math.sin(a)*(r-10),'#8fadc4',1.3)}
  const a=-Math.PI/2+time*Math.PI*1.50;line(cx,cy,cx+Math.cos(a)*29,cy+Math.sin(a)*29,P.ice,2.5);line(cx,cy,cx+Math.cos(a*.3-1)*18,cy+Math.sin(a*.3-1)*18,P.white,3);dot(cx,cy,3.5,P.white);
  box(514,522,118,54,14,'rgba(7,24,46,.91)',P.line);text((props.horizonLabel||'10 NĂM'),573,558,28,P.ice,'bold',104);
 });
 // Fixed start/end point, active light moves once along the same temporal rail.
 alpha(time,()=>{
  const x1=88,x2=592,y=942;
  line(x1,y,x2,y,'#355776',2);line(x1,y,x1+(x2-x1)*time,y,P.ice,3);
  dot(x1,y,5,P.white);dot(x2,y,5,time>.99?P.ice:P.line);
  if(time<.999){let xx=x1+(x2-x1)*time;c.save();c.shadowColor=P.ice;c.shadowBlur=12;dot(xx,y,5,P.white);c.restore()}
  text((props.startLabel||'HÔM NAY'),83,985,28,P.muted,'bold',220,'left');text((props.endLabel||'10 NĂM SAU'),597,985,28,P.ice,'bold',260,'right');
 });
 const question=prog(ANCHORS.questionStart,ANCHORS.questionSettled-ANCHORS.questionStart);
 alpha(question,()=>{text((props.question||'Sức mua còn bao nhiêu?'),340,1051+12*(1-question),41,P.white,'italic',585)});
 const identity=prog(ANCHORS.identityStart,ANCHORS.identitySettled-ANCHORS.identityStart);
 alpha(identity,()=>{
  line(148,1074,532,1074,'#355776',1.2);
  text((props.name||''),340,1109,29,P.ice,'bold',560);
  text((props.role||''),340,1152,28,P.muted,'medium',600);
 });
 c.restore();return true;
}
module.exports=drawIntro;module.exports.drawIntro=drawIntro;module.exports.ANCHORS=ANCHORS;
