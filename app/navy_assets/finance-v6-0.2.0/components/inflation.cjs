'use strict';
// V6: authentic goods imagery, explicit hypothetical-price labeling, and larger
// three-group explanations. All numerical geometry uses a flat linear scale.
const P={navy:'#07182e',deep:'#0b223b',panel:'#102b46',ice:'#89c8ff',white:'#f5f7fb',muted:'#b4c4d8',line:'#355776',track:'#173650'};
const T=Object.freeze({start:437/30,principalStart:15.74,principalSettled:16.10,graph:17.5,traceStart:17.7,priceSettled:595/30,compound:21.4,rateFocus:22.38,rateAnchor:22.7,compare:712/30,cashStart:24.1,cashSettled:734/30,paymentStart:27.1,cashRepeat:824/30,paymentSettled:28.3,insufficient:28.4,gapStart:29.3,gapSettled:29.7,end:32});
const clamp=v=>Math.max(0,Math.min(1,v)),ease=v=>1-(1-clamp(v))**3,mix=(a,b,q)=>a+(b-a)*q;
function drawInflation(t,{c,images={},W=720,H=1280,model:M}){
 if(t<T.start||t>=T.end)return false;
 if(!images.goods)throw Error('V6 inflation requires the authentic images.goods asset; no AI-image fallback.');
 c.save();c.scale(W/720,H/1280);
 const prog=(s,d=.34)=>ease((t-s)/d);
 const font=(z,k='medium')=>`${k==='bold'?800:500} ${z}px ${k==='bold'?'InterBold':'InterMedium'}`;
 const text=(s,x,y,z=30,col=P.white,k='medium',align='center',max=570)=>{s=String(s).normalize('NFC');c.font=font(z,k);let w=c.measureText(s).width;if(w>max)c.font=font(z*max/w,k);c.fillStyle=col;c.textAlign=align;c.textBaseline='alphabetic';c.fillText(s,x,y)};
 const alpha=(q,fn)=>{if(q<=0)return;c.save();c.globalAlpha*=q;fn();c.restore()};
 const enter=(s,fn,d=.34,dy=8)=>{let q=prog(s,d);alpha(q,()=>{c.translate(0,(1-q)*dy);fn(q)})};
 const line=(x,y,xx,yy,col=P.ice,w=2)=>{c.beginPath();c.moveTo(x,y);c.lineTo(xx,yy);c.lineWidth=w;c.strokeStyle=col;c.lineCap='round';c.lineJoin='round';c.stroke()};
 const dot=(x,y,r,col=P.ice)=>{c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.fillStyle=col;c.fill()};
 const box=(x,y,w,h,r,fill,stroke)=>{if(w<=0||h<=0)return;c.beginPath();c.roundRect(x,y,w,h,r);if(fill){c.fillStyle=fill;c.fill()}if(stroke){c.strokeStyle=stroke;c.lineWidth=1.2;c.stroke()}};
 const grad=(x,y,w,h,a,b)=>{let g=c.createLinearGradient(x,y,x+w,y+h);g.addColorStop(0,a);g.addColorStop(1,b);return g};
 const arrow=(x,y,xx,yy,col=P.ice)=>{line(x,y,xx,yy,col,2.2);let a=Math.atan2(yy-y,xx-x);line(xx-7*Math.cos(a-.6),yy-7*Math.sin(a-.6),xx,yy,col,2.2);line(xx-7*Math.cos(a+.6),yy-7*Math.sin(a+.6),xx,yy,col,2.2)};
 function photo(x,y,w,h,r=14){const im=images.goods,sw=im.width,sh=Math.min(im.height,im.width/2.2),sy=(im.height-sh)*.45;c.save();c.beginPath();c.roundRect(x,y,w,h,r);c.clip();c.drawImage(im,0,sy,sw,sh,x,y,w,h);c.restore();box(x,y,w,h,r,null,P.line)}
 function identity(y=355){box(65,y,550,122,18,grad(65,y,550,122,'#1a3751',P.deep),P.line);photo(79,y+18,190,86,11);text('Cùng nhóm',442,y+47,32,P.white,'bold','center',303);text('hàng hoá',442,y+91,32,P.muted,'medium','center',303)}
 function note(x,y,q=1){const im=images.usd;if(!im)return;alpha(q,()=>{let w=98,h=45,k=Math.min(w/im.width,h/im.height),iw=im.width*k,ih=im.height*k;c.save();c.shadowColor='rgba(0,5,15,.45)';c.shadowBlur=6;c.shadowOffsetY=3;box(x-iw/2-1,y-ih/2-1,iw+2,ih+2,3,'#d7e2d2');c.drawImage(im,x-iw/2,y-ih/2,iw,ih);c.restore()})}
 text('VÍ DỤ TÍNH TOÁN',340,280,30,P.white,'bold');
 text(`${M.rateLabel}/năm · Giữ cố định ${M.years} năm`,340,324,30,P.muted);
 if(t<T.graph){
  enter(T.start,()=>{photo(65,356,550,250,20);text('Nhóm hàng hoá không đổi',340,650,34,P.white,'bold')},.35,6);
  enter(T.start+.1,()=>{box(65,688,550,218,20,grad(65,688,550,218,'#214b69',P.deep),P.line);text('GIÁ KHỞI ĐIỂM GIẢ ĐỊNH',340,729,30,P.muted,'bold');alpha(prog(T.principalStart,T.principalSettled-T.principalStart),()=>text(`${M.fmt(M.principal)} triệu VND`,340,815,62,P.white,'bold','center',508));text('Không phải giá bán thực tế',340,875,30,P.muted,'medium','center',510)},.3,4);
 }else if(t<T.compound){
  identity();
  const n=M.years*clamp((t-T.traceStart)/(T.priceSettled-T.traceStart)),yr=Math.min(M.years,Math.floor(n+1e-6)),atEnd=t>=T.priceSettled-.001;
  const value=M.fmt(M.priceAtYear(yr),2);
  enter(T.graph,()=>{
   box(65,498,550,174,18,grad(65,498,550,174,'#1d4565',P.deep),P.line);
   box(80,514,143,141,12,P.deep,P.line);line(94,555,209,555,P.line,1);for(let x of[100,203])line(x,508,x,522,P.muted,4);text('NĂM',151,546,30,P.muted,'bold');text(yr,151,620,58,P.white,'bold');
   line(245,515,245,655,P.line,1);text('GIÁ GIẢ ĐỊNH',432,536,30,P.muted,'bold','center',324);text(atEnd?'≈'+M.fmt(M.futurePrice,2):value,432,601,54,P.white,'bold','center',324);text('triệu VND',432,649,30,P.ice);
  },.3,4);
  const gx=123,gw=477,gy=872,gh=168,pt=year=>({x:gx+gw*year/M.years,y:gy-gh*M.priceAtYear(year)/M.scaleMax});
  alpha(prog(T.graph+.08,.3),()=>{
   for(let v of M.ticks){let yy=gy-gh*v/M.scaleMax;line(gx,yy,gx+gw,yy,v===0?P.muted:P.line,v===0?1.5:1);text(v,103,yy+10,30,P.muted,'medium','right',62)}line(gx,gy,gx,gy-gh,P.muted,1.4);
   for(let year of[0,Math.floor(M.years/2),M.years]){let x=gx+gw*year/M.years;line(x,gy,x,gy+6,P.muted,1.3);text(year===M.years?`${M.years} năm`:year,x,909,30,P.muted,'medium',year===M.years?'right':'center',104)}
   let seg=Math.max(1,Math.ceil(n*12)),end=pt(n);c.beginPath();c.moveTo(gx,gy);for(let i=0;i<=seg;i++){let p=pt(n*i/seg);c.lineTo(p.x,p.y)}c.lineTo(end.x,gy);c.closePath();c.fillStyle=grad(0,gy-gh,0,gh,'rgba(137,200,255,.24)','rgba(137,200,255,.015)');c.fill();
   c.beginPath();for(let i=0;i<=seg;i++){let p=pt(n*i/seg);i?c.lineTo(p.x,p.y):c.moveTo(p.x,p.y)}c.strokeStyle=P.ice;c.lineWidth=3.7;c.stroke();for(let year=0;year<=Math.floor(n);year++){let p=pt(year);dot(p.x,p.y,year%5===0?4.5:2.3)}dot(end.x,end.y,10,'rgba(137,200,255,.16)');dot(end.x,end.y,5,P.white);
  });
 }else if(t<T.compare){
  identity();
  box(65,500,550,184,18,grad(65,500,550,184,'#173853',P.deep),P.line);
  const ys=[{x:145,year:0,v:M.fmt(M.principal),s:T.compound},{x:340,year:1,v:M.fmt(M.priceAtYear(1),2),s:T.compound+.15},{x:535,year:2,v:M.fmt(M.priceAtYear(2),2),s:T.compound+.36}];
  for(let a of ys)enter(a.s,()=>{text('NĂM '+a.year,a.x,539,30,P.muted,'bold','center',162);text(a.v,a.x,607,44,P.white,'bold','center',158)},.28,5);
  for(let i=0;i<2;i++){let x=242+i*195;alpha(prog(T.compound+.15+i*.21,.28),()=>{text('+'+M.rateLabel,x,576,30,P.ice,'bold','center',98);arrow(x-15,610,x+15,610)})}
  text('Đơn vị: triệu VND',340,663,30,P.muted);
  enter(T.compound+.48,()=>{box(65,718,550,202,18,grad(65,718,550,202,'#214b69',P.deep),P.line);text(`${M.rateLabel} của ${M.fmt(M.priceAtYear(1),2)} = ${M.fmt(M.priceAtYear(1)*M.rate,2)}`,340,770,40,P.white,'bold','center',511);text('Tính trên giá của năm trước',340,824,30,P.muted,'medium','center',510);line(87,849,593,849,P.line,1);text(`${M.fmt(M.principal)} × ${M.fmt(1+M.rate,3)}^${M.years} ≈${M.fmt(M.futurePrice,2)} triệu`,340,899,32,P.ice,'bold','center',510)},.3,0);
 }else{
  identity();
  const rq=prog(T.compare,.38),cq=prog(T.cashStart,T.cashSettled-T.cashStart),ins=prog(T.insufficient,.25);
  // One checkout panel with two clearly separated columns: required vs available.
  box(65,498,550,212,18,P.deep,P.line);line(340,518,340,690,P.line,1.2);
  alpha(rq,()=>{const rh=mix(15,210,rq);c.save();c.beginPath();c.rect(65,498,274,rh);c.clip();box(66,499,273,210,16,grad(66,499,273,210,'#25455f',P.deep));text('GIÁ GIẢ ĐỊNH',202,539,30,P.muted,'bold','center',245);text('≈'+M.fmt(M.futurePrice,2),202,610,60,P.white,'bold','center',244);text('triệu VND',202,654,30,P.muted);alpha(ins,()=>text('CHƯA ĐỦ',202,697,30,P.ice,'bold'));c.restore();if(rq<.999)line(81,498+rh-2,324,498+rh-2,P.ice,2)});
  alpha(cq,()=>{text('TIỀN MẶT',478,539,30,P.muted,'bold','center',245);text(M.fmt(M.principal),478,610,60,P.ice,'bold','center',244);text('triệu VND',478,654,30,P.muted);box(448,672,60,25,5,'#2c5876',P.ice);box(480,678,28,13,4,'#477c9f',P.ice);dot(487,684,2.1,P.white)});
  const pay=ease((t-T.paymentStart)/(T.paymentSettled-T.paymentStart));
  if(t>=T.cashSettled&&t<T.paymentSettled+.12){let q=t<T.paymentSettled?1:1-clamp((t-T.paymentSettled)/.12);let x=mix(478,202,pay),y=693+48*pay*(1-pay);c.save();c.translate(x,y);c.rotate(-.035*Math.sin(Math.PI*pay));note(0,0,q);c.restore()}
  const left=85,width=515,pw=width*M.futurePrice/M.scaleMax,cw=width*M.principal/M.scaleMax;
  alpha(rq,()=>{box(left,751,width,31,8,P.track);box(left,751,pw*rq,31,8,P.white);line(left,748,left,785,P.muted,1.4)});
  alpha(cq,()=>{box(left,809,width,31,8,P.track);box(left,809,cw*cq,31,8,P.ice);line(left,806,left,843,P.muted,1.4)});
  let age=t-T.cashRepeat;if(age>=0&&age<.6)alpha(Math.sin(Math.PI*age/.6)*.55,()=>box(left-3,806,cw+6,37,9,null,P.ice));
  const gap=prog(T.gapStart,T.gapSettled-T.gapStart);
  if(!gap){for(let v of M.ticks){let x=left+width*v/M.scaleMax;line(x,856,x,862,P.line,1.3);text(v,x,897,30,P.muted,'medium',v===M.scaleMax?'right':'center',76)}}
  else{let a=left+cw,b=left+pw,y=867;line(a,843,a,y,P.ice,2);c.save();c.setLineDash([4,6]);line(b,785,b,y,P.line,1.5);c.restore();line(a,y,a+(b-a)*gap,y,P.ice,2.7);line(a,y-6,a,y+6,P.ice,2.2);if(gap>.99)line(b,y-6,b,y+6,P.ice,2.2);enter(T.gapStart,()=>text(`Thiếu ≈${M.fmt(M.shortfall,2)} triệu VND`,340,919,40,P.white,'bold','center',550),.4,1)}
 }
 c.restore();return true;
}
module.exports=drawInflation;module.exports.drawInflation=drawInflation;module.exports.ANCHORS=T;
