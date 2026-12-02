'use strict';
// A 500 × 355 drawing surface shared by the Library and the native QTC renderer.
const {shapeBar}=require('@d3fc/d3fc-shape');
const {linkHorizontal}=require('d3-shape');
const ink='#0c2339',paper='#112f48',rule='#39546a',white='#f0f5fa',blue='#91cfff',gold='#f6cd86',muted='#b9cddd';
const limit=t=>Math.min(1,Math.max(0,t));
const ease=t=>{t=limit(t);return t*t*(3-2*t)};
const fmt=n=>Number(n.toFixed(3)).toLocaleString('vi-VN');
function rect(c,x,y,w,h,fill){c.fillStyle=fill;c.fillRect(x,y,w,h)}
function line(c,x,y,u,v,color=rule,w=1){c.beginPath();c.moveTo(x,y);c.lineTo(u,v);c.strokeStyle=color;c.lineWidth=w;c.stroke()}
function label(c,t,x,y,size,col=white,align='left',width=452,weight=700){
 c.fillStyle=col;c.font=weight+' '+size+'px '+(weight>=700?'InterBold, Arial':'InterMedium, Arial');
 c.textAlign=align;c.textBaseline='alphabetic';c.fillText(t,x,y,width);
}
function panel(c){rect(c,0,0,500,355,ink);rect(c,0,0,500,4,rule)}
function bar(c,x,y,w,h,fill){
 if(w<=0)return;
 c.beginPath();shapeBar().context(c).horizontalAlign('right').verticalAlign('top').width(w).height(h)([{x,y}]);c.fillStyle=fill;c.fill();
}
function rateSpread(c,n,{rates,reveal}){
 const [a,b]=rates,[first,second,result]=reveal;
 if(!rates.every(Number.isFinite)||Math.min(a,b)<0)throw Error('Expected two non-negative rates');
 const range=Math.max(a,b,1),x=25,width=450,scale=v=>width*v/range;
 const u=ease((n-first+1)/15),v=ease((n-second+1)/17),g=ease((n-result+1)/16);
 const endA=x+scale(a),endB=x+scale(b);
 panel(c);
 for(const [i,t,val,k,col] of [[0,'Huy động',a,u,blue],[1,'Cho vay',b,v,gold]]){
   const y=50+94*i;
   label(c,t,x,y,34,k?white:muted);
   if(k){c.save();c.globalAlpha=k;label(c,fmt(val)+'%',475,y,46,col,'right',170);c.restore()}
   rect(c,x,y+15,width,15,'#203d54');bar(c,x,y+15,scale(val)*k,15,col);
 }
 if(g){
   const left=Math.min(endA,endB),right=Math.max(endA,endB);
   c.save();c.globalAlpha=g;
   line(c,endA,84,endA,201,blue,1.5);line(c,endB,176,endB,201,gold,1.5);
   line(c,left,197,left+(right-left)*g,197,gold,4);
   for(const xx of [left,right])line(c,xx,189,xx,206,gold,3);
   rect(c,0,224,500,131,paper);rect(c,0,224,4,131,gold);
   label(c,fmt(b)+'% − '+fmt(a)+'%',24,258,29,muted);
   label(c,fmt(b-a)+' điểm phần trăm',24,310,51,gold,'left',455);
   label(c,'Trước chi phí và dự phòng',26,341,24,white);c.restore();
 }else{
   line(c,25,214,475,214);
   label(c,n<second?'Chi phí vốn huy động':'Lãi thu từ khoản vay',25,270,33,white);
   label(c,'Cùng thang đo lãi suất',25,311,25,muted);
 }
}
function banknote(c,x,y,color){
 c.save();c.translate(x,y);rect(c,-31,-17,62,34,color);c.strokeStyle=ink;c.lineWidth=1.5;c.strokeRect(-26,-12,52,24);
 c.beginPath();c.ellipse(0,0,9,10,0,0,Math.PI*2);c.stroke();
 for(const dx of [-22,15])for(let i=0;i<3;i++)line(c,dx+i*2,-6,dx+i*2+3,6,ink,.8);c.restore();
}
function exchange(c,n,{buyAt=0,sellAt=30}={}){
 panel(c);
 const left=57,right=443;
 label(c,'Khách hàng',26,44,32,white);label(c,'Ngân hàng',473,44,32,white,'right');line(c,25,62,475,62);
 for(const [i,title,from,to,start,col] of [[0,'Ngân hàng mua ngoại tệ',left,right,buyAt,blue],[1,'Ngân hàng bán ngoại tệ',right,left,sellAt,gold]]){
   const local=n-start,y=153+i*135,dir=Math.sign(to-from),rise=ease((local+1)/8);
   c.save();c.globalAlpha=.28+.72*rise;
   label(c,title,250,y-38,29,col,'center',447);
   const curve=linkHorizontal().context(c);
   c.beginPath();curve({source:[from,y],target:[to,y]});c.lineWidth=2;c.strokeStyle=rule;c.stroke();
   if(local>=0){
     const travel=ease(local/24),pos=from+(to-from)*travel;
     line(c,from,y,pos,y,col,3);
     banknote(c,pos-dir*2,y,col);
   }
   // Arrowheads sit outside the bill's resting position.
   const tip=to+dir*36;
   line(c,tip-dir*11,y-7,tip,y,col,3);line(c,tip,y,tip-dir*11,y+7,col,3);
   c.restore();
 }
}
module.exports={rateSpread,exchange};
