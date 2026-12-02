'use strict';

// All timing comes from the episode. Both plates are drawn at the native 720px width.
const navy='#091b30', ink='#153348', paper='#f2edde', ice='#9cd6f3', gold='#edc280', mute='#b1c3cc';
const numbers=new Intl.NumberFormat('vi-VN',{maximumFractionDigits:1});
const unit=n=>Math.min(1,Math.max(0,n));
const ease=n=>{n=unit(n);return n*n*(3-2*n);};
const at=(f,a,b)=>ease((f-a)/Math.max(1,b-a));
function label(c,s,x,y,size,color=paper,font='InterMedium',align='left'){
  c.fillStyle=color;c.textAlign=align;c.textBaseline='alphabetic';c.font=size+'px '+font;c.fillText(String(s),x,y);
}
function line(c,pts,color,width=2){
  c.beginPath();pts.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y));
  c.strokeStyle=color;c.lineWidth=width;c.stroke();
}
function dot(c,x,y,r,color){c.fillStyle=color;c.beginPath();c.arc(x,y,r,0,2*Math.PI);c.fill();}
function rect(c,x,y,w,h,color){c.fillStyle=color;c.fillRect(x,y,w,h);}
function photograph(c,im,x,y,w,h,zoom){
  const scale=Math.max(w/im.width,h/im.height)*zoom;
  c.save();c.beginPath();c.rect(x,y,w,h);c.clip();
  c.drawImage(im,x+(w-im.width*scale)*.52,y+(h-im.height*scale)*.46,im.width*scale,im.height*scale);
  const shade=c.createLinearGradient(x,y,x,y+h);shade.addColorStop(0,'rgba(9,27,48,.13)');shade.addColorStop(.4,'rgba(9,27,48,.08)');shade.addColorStop(1,navy);
  c.fillStyle=shade;c.fillRect(x,y,w,h);c.restore();
}
function power(c,s,f,assets){
  const p=s.props, beats=p.speechFrames, pts=p.points, years=pts.length-1;
  const t=at(f,beats.inflation,beats.result+12), yIndex=t*years;
  const i=Math.floor(yIndex), j=Math.min(i+1,years);
  const value=pts[i].value+(pts[j].value-pts[i].value)*(yIndex-i);
  const first=pts[0].value, last=pts[years].value;
  const zoom=1.02+.09*at(f,0,s.durationFrames);
  c.save();rect(c,0,0,720,1280,navy);
  photograph(c,assets[p.imageKeys[0]],0,195,720,340,zoom);
  const shutter=at(f,beats.interpretation,s.durationFrames-25);
  if(shutter>0){
    const edge=720*(1-(1-last/first)*shutter);
    c.save();c.beginPath();c.rect(edge,215,720-edge,246);c.clip();
    rect(c,edge,215,720-edge,246,'rgba(9,27,48,.69)');
    for(let x=460;x<1040;x+=16)line(c,[[x,213],[x-130,463]],'rgba(242,237,222,.16)',1.4);
    c.restore();rect(c,edge-2,215,3,246,gold);
  }
  // The buying-power number owns the same baseline before, during and after the draw.
  label(c,'Sức mua',66,562,62,paper,'Playfair');
  label(c,numbers.format(Math.round(value)),62,705,132,ice,'InterBold');
  label(c,p.unit+' theo giá hôm nay',69,754,32,paper);
  const x0=83,x1=628,y0=858,y1=1009;
  const toX=n=>x0+(x1-x0)*n/years;
  const toY=v=>y0+(y1-y0)*(first-v)/Math.max(1,first-last);
  const start=at(f,beats.horizon-4,beats.horizon+11);
  if(start>0){
    c.save();c.globalAlpha=start;
    for(const y of [y0,(y0+y1)/2,y1])line(c,[[x0,y],[x1,y]],'#385264',1);
    for(let k=0;k<=years;k++)line(c,[[toX(k),y1+6],[toX(k),y1+12]],mute,1);
    label(c,pts[0].label,x0,1067,28,mute);label(c,pts[years].label,x1,1067,28,mute,'InterMedium','right');
    c.restore();
  }
  const path=pts.slice(0,i+1).map((a,k)=>[toX(k),toY(a.value)]);
  path.push([toX(yIndex),toY(value)]);
  if(f>=beats.inflation){
    const fill=c.createLinearGradient(0,y0,0,y1+12);
    fill.addColorStop(0,'rgba(141,208,236,.38)');fill.addColorStop(1,'rgba(141,208,236,.03)');
    c.fillStyle=fill;c.beginPath();c.moveTo(x0,y1+6);for(const [x,y] of path)c.lineTo(x,y);
    c.lineTo(toX(yIndex),y1+6);c.closePath();c.fill();
    line(c,path,ice,5);dot(c,toX(yIndex),toY(value),8,gold);
    const tagX=Math.max(x0+50,Math.min(x1-50,toX(yIndex)));
    label(c,'Năm '+Math.round(yIndex),tagX,toY(value)-20,23,paper,'InterMedium','center');
    label(c,'Lạm phát giả định '+numbers.format(100*p.annualRate)+'%/năm',69,813,28,gold);
  }
  if(f>=beats.interpretation){
    const a=at(f,beats.interpretation,beats.interpretation+12);
    c.save();c.globalAlpha=a;
    label(c,'Còn '+numbers.format(Math.round(100*last/first))+'% sức mua ban đầu',x0,1123,31,paper,'InterBold');c.restore();
  }
  c.restore();
}

// Engraved line drawings share a baseline and scale, like plates in one printed atlas.
function etch(c,key,u){
  const paths=[];
  function path(...a){paths.push(a);}
  function quad(x,y,w,h){path([x,y],[x+w,y],[x+w,y+h],[x,y+h],[x,y]);}
  if(key==='deposit'){
    path([-145,-44],[0,-108],[145,-44],[-145,-44]);path([-103,-55],[0,-96],[103,-55]);
    quad(-136,-38,272,11);
    for(let x=-99;x<=99;x+=66){quad(x-11,-24,22,98);for(let k=-5;k<=5;k+=5)path([x+k,-16],[x+k,69]);}
    quad(-128,77,256,10);quad(-146,89,292,11);
  }else if(key==='stock'){
    for(let i=0;i<7;i++){
      const x=-126+i*42,y=[54,30,40,4,10,-44,-67][i];
      path([x,y-27],[x,y+36]);quad(x-10,y-13,20,26);
    }
    path([-150,99],[150,99]);for(let x=-132;x<150;x+=22)path([x,99],[x,105]);
  }else if(key==='bond'){
    quad(-137,-99,274,184);quad(-126,-88,252,162);
    for(let i=0;i<5;i++)path([-99,-48+i*19],[i<2?65:10,-48+i*19]);
    const ring=Array.from({length:41},(_,i)=>{const a=i*Math.PI/20,r=i%2?32:37;return [69+Math.cos(a)*r,26+Math.sin(a)*r];});paths.push(ring);
    path([49,54],[42,103],[66,86],[84,100],[88,53]);
  }else if(key==='property'){
    path([-133,-14],[-42,-88],[51,-36],[-39,35],[-133,-14]);
    path([51,-36],[137,-64],[63,-111],[-42,-88]);path([-108,0],[-108,64],[-37,104],[108,54],[108,-53]);
    path([-37,104],[-37,34],[129,-24]);path([-78,78],[-78,37],[-54,50],[-54,91]);
    for(let i=0;i<3;i++){let x=-9+38*i,y=48-13*i;path([x,y],[x,y-30],[x+20,y-37],[x+20,y-7],[x,y]);}
  }else{
    for(let i=3;i>=0;i--){const y=i*10;path([-144,-20+y],[34,-96+y],[148,-27+y],[-33,52+y],[-144,-20+y]);}
    path([-118,-19],[31,-80],[122,-26],[-31,36],[-118,-19]);
    const ring=Array.from({length:49},(_,i)=>{const a=i*Math.PI/24;return [5+Math.cos(a)*32+Math.sin(a)*12,-19+Math.sin(a)*15];});paths.push(ring);
  }
  c.lineJoin='round';c.lineCap='round';
  paths.forEach((pts,index)=>{
    const portion=unit(u*1.65-(index/paths.length)*.65);
    if(portion===0)return;
    const n=(pts.length-1)*portion, k=Math.floor(n), fragment=pts.slice(0,k+1);
    if(k+1<pts.length){const a=pts[k],b=pts[k+1],t=n-k;fragment.push([a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t]);}
    line(c,fragment,index===0||index===paths.length-1?'#246382':'#365872',index===0?4.4:2.8);
  });
}
function allocation(c,s,f){
  const beats=s.props.allocationFrames;
  const stages=[['cash','Nguồn vốn',0],['cash','Phân bổ vốn',beats.allocate],['deposit','Tiền gửi',beats.deposit],['stock','Cổ phiếu',beats.stock],['bond','Trái phiếu',beats.bond],['property','Bất động sản',beats.property]];
  const stage=stages.filter(a=>a[2]<=f).at(-1),idx=stages.indexOf(stage);
  c.save();c.beginPath();c.rect(0,215,720,759);c.clip();rect(c,0,215,720,759,navy);
  // Cream stock with a registration frame and ruled ticks. The material remains in view as the subject changes.
  const x=69,y=268,w=582,h=568;
  rect(c,x+7,y+10,w,h,'#061322');rect(c,x,y,w,h,paper);
  line(c,[[96,330],[624,330]],'#9baca8',1.6);
  label(c,'Phân bổ vốn',100,312,30,ink,'Playfair');
  if(f<beats.return){
    c.save();c.translate(352,539);
    const settling=at(f,stage[2],stage[2]+15);
    c.translate((1-settling)*22,0);c.scale(1.16+.09*at(f,stage[2],stage[2]+64),1.16+.09*at(f,stage[2],stage[2]+64));
    c.save();
    c.beginPath();c.ellipse(40,-18,74,74,0,0,Math.PI*2);c.clip();
    rect(c,-34,-92,148,148,'#e6d9b9');
    for(let k=-120;k<180;k+=7)line(c,[[k,-92],[k-70,58]],'#d6c69f',1.2);
    c.restore();
    etch(c,stage[0],.23+.77*settling);c.restore();
    const name=idx===1?'Chọn kênh':stage[1];label(c,name,354,725,61,ink,'Playfair','center');
    for(let k=0;k<4;k++)rect(c,243+k*62,773,49,5,k<idx-1?'#32789a':'#c4cbc2');
  }else{
    const items=[['Lợi nhuận',beats.return],['Rủi ro',beats.risk],['Thanh khoản',beats.liquidity]];
    items.forEach(([name,start],i)=>{
      const a=at(f,start,start+9);if(a===0)return;
      const yy=429+138*i;
      c.save();c.globalAlpha=a;c.translate(0,9*(1-a));
      label(c,name,110,yy+14,46,ink,'Playfair');
      const cx=535;line(c,[[100,yy+49],[618,yy+49]],'#a9b8ae',1.4);
      if(i===0){const pts=[[cx-46,yy+14],[cx-18,yy-4],[cx+4,yy+3],[cx+43,yy-26]];line(c,pts,'#29759a',4);dot(c,cx+43,yy-26,5,ink);}
      if(i===1){for(const dir of [-1,1])line(c,[[cx-45,yy],[cx-10,yy],[cx+42,yy+dir*21*a]],'#29759a',4);}
      if(i===2){line(c,[[cx-44,yy+11],[cx-44,yy-7],[cx-29,yy-20],[cx-14,yy-7],[cx-14,yy+11],[cx-44,yy+11]],'#29759a',3);line(c,[[cx-8,yy],[cx+11,yy]],ink,2);dot(c,cx+32,yy,19*a,'#286483');label(c,'₫',cx+32,yy+7,22,paper,'InterBold','center');}
      c.restore();
    });
  }
  c.restore();
}
module.exports={power,allocation,etch,photograph};