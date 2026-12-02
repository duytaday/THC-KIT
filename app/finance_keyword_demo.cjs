'use strict';

// Studio illustrations use episode facts and local speech anchors exclusively.
const navy='#091b30', paper='#f3eee2', white='#f5f6f4', muted='#b8ccd6', mint='#9ad8ce', gold='#efc181', ink='#153642', grid='#385264';
const num=new Intl.NumberFormat('vi-VN',{maximumFractionDigits:1});
function step(f,start,span){const x=Math.max(0,Math.min(1,(f-start)/span));return x*x*(3-2*x);}
function fill(c,x,y,w,h,color){c.fillStyle=color;c.fillRect(x,y,w,h);}
function type(c,s,x,y,px,color=white,font='InterMedium',align='left',width=605){
  c.font=px+'px '+font;c.textAlign=align;c.textBaseline='alphabetic';c.fillStyle=color;c.fillText(String(s),x,y,width);
}
function line(c,pts,color,w=2){
  c.beginPath();pts.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y));c.strokeStyle=color;c.lineWidth=w;c.lineJoin='round';c.lineCap='round';c.stroke();
}
function disc(c,x,y,r,color){c.beginPath();c.arc(x,y,r,0,2*Math.PI);c.fillStyle=color;c.fill();}
function power(c,s,f){
 const p=s.props, b=p.speechFrames, pts=p.points,first=pts[0].value,last=pts.at(-1).value,years=pts.length-1;
 const rate=num.format(100*p.annualRate)+'%/năm',pct=num.format(100*last/first)+'%';
 c.save();fill(c,0,0,720,1280,navy);
 if(f<b.inflation){
   const horizon=f>=b.horizon;
   type(c,'Giữ tiền mặt',58,352,68,white,'Playfair');
   fill(c,55,448,610,512,paper);type(c,'SỐ TIỀN GIỮ LẠI',93,535,26,ink,'InterBold');
   type(c,num.format(first),87,697,122,ink,'InterBold');type(c,p.unit,95,760,40,ink);
   line(c,[[95,815],[620,815]],'#a9b8b4',2);
   if(horizon){
     const a=step(f,b.horizon,20);line(c,[[96,855],[96+513*a,855]],'#39776c',4);
     type(c,'Hôm nay',94,917,27,ink);type(c,'Sau '+p.horizonLabel,617,917,27,ink,'InterMedium','right');
   }else type(c,'Tại thời điểm ban đầu',94,904,30,ink);
 }else if(f<b.result){
   type(c,'Lạm phát giả định',59,329,44,white,'Playfair');type(c,rate,57,444,93,gold,'InterBold');
   type(c,'Sức mua theo giá hôm nay',58,557,35,white);type(c,p.unit,61,608,25,muted);
   const x=k=>130+485*k/years,y=v=>997-315*v/first;
   for(const k of [0,.5,1]){
     line(c,[[130,y(k*first)],[615,y(k*first)]],grid,1);
     type(c,num.format(k*first),111,y(k*first)+9,23,muted,'InterMedium','right');
   }
   const phase=step(f,b.inflation,b.result-b.inflation-4)*years;
   const a=Math.floor(phase),end=pts[a].value+(pts[Math.min(years,a+1)].value-pts[a].value)*(phase-a);
   const path=pts.slice(0,a+1).map((v,k)=>[x(k),y(v.value)]).concat([[x(phase),y(end)]]);
   line(c,path,mint,6);disc(c,x(phase),y(end),8,gold);
   type(c,pts[0].label,126,1046,27,white);type(c,pts.at(-1).label,620,1046,27,white,'InterMedium','right');
 }else{
   const interpret=f>=b.interpretation;
   type(c,'Sau '+p.horizonLabel,58,331,51,white,'Playfair');
   type(c,'Lạm phát giả định '+rate,60,396,30,gold);
   const width=598;
   const rows=[['Tiền mặt giữ nguyên',first,mint],['Sức mua theo giá hôm nay',last,gold]];
   rows.forEach(([label,v,color],i)=>{
     const y=507+i*235;
     type(c,label,60,y,34,white);
     type(c,num.format(v),58,y+92,71,color,'InterBold');
     const left=c.measureText(num.format(v)).width+79;type(c,p.unit,left,y+90,28,muted);
     fill(c,60,y+121,width,15,grid);fill(c,60,y+121,width*v/first,15,color);
   });
   if(interpret){
     let a=step(f,b.interpretation,8);c.globalAlpha=a;
     type(c,'Còn '+pct+' sức mua ban đầu',59,1052,40,white,'Playfair');
   }
 }
 c.restore();
}
const channels=[
 ['deposit','Tiền gửi','Sổ tiết kiệm'],
 ['stock','Cổ phiếu','Phần sở hữu'],
 ['bond','Trái phiếu','Khoản cho vay'],
 ['property','Bất động sản','Nhà và đất']
];
function symbol(c,key,x,y,a){
 c.save();c.translate(x,y);c.strokeStyle=ink;c.lineWidth=3;
 const path=(pts,col=ink,w=3)=>line(c,pts,col,w);
 if(key==='deposit'){
   fill(c,2,1,104,82,'#c1d7ca');c.strokeRect(2,1,104,82);
   path([[17,2],[17,81]]);path([[32,23],[89,23]]);path([[32,33],[76,33]]);
   disc(c,77,57,12,'#448173');type(c,'₫',77,63,17,white,'InterBold','center');
 }else if(key==='stock'){
   disc(c,52,43,39,'#b6d4cb');c.beginPath();c.moveTo(52,43);c.arc(52,43,39,-Math.PI/2,-Math.PI/2+1.7*a);c.closePath();c.fillStyle=ink;c.fill();
   path([[53,43],[82,23],[113,23]],'#44776e',2);
 }else if(key==='bond'){
   fill(c,0,6,115,72,'#f4dfaf');c.strokeRect(0,6,115,72);
   for(let y=12;y<75;y+=10)path([[83,y],[83,y+4]],ink,2);
   path([[11,21],[66,21]]);path([[11,33],[56,33]]);path([[11,59],[47,59]],'#885c2d',2);
   disc(c,98,41,8,'#a7773b');
 }else{
   path([[4,62],[40,79],[111,55],[76,41],[4,62]],'#477c71',3);
   fill(c,27,32,57,28,'#b9d6ce');path([[17,35],[55,5],[94,35],[17,35]]);
   path([[27,37],[27,63],[83,63],[83,37]]);c.strokeRect(53,43,12,20);
 }
 c.restore();
}
function allocation(c,s,f){
 const b=s.props.allocationFrames;
 c.save();c.beginPath();c.rect(0,215,720,760);c.clip();fill(c,0,215,720,760,navy);
 if(f<b.deposit){
   type(c,'Phân bổ vốn',57,363,63,white,'Playfair');
   type(c,'Một nguồn tiền',61,519,41,white);
   line(c,[[65,574],[644,574]],grid,2);const t=step(f,b.allocate,22);
   for(let i=0;i<4;i++){
     const dest=96+i*175;
     if(t>0){line(c,[[360,575],[360,625],[360+(dest-360)*t,625],[360+(dest-360)*t,625+70*t]],mint,3);disc(c,360+(dest-360)*t,625+70*t,6*t,gold);}
   }
   if(t>0){c.globalAlpha=t;type(c,'Nhiều kênh tài sản',62,823,42,mint);c.globalAlpha=1;}
 }else if(f<b.return){
   type(c,'Các kênh phân bổ',55,326,53,white,'Playfair');
   channels.forEach(([key,title,caption],i)=>{
     if(f<b[key])return;
     const x=53+(i%2)*319,y=380+Math.floor(i/2)*246;
     const active=i===3||f<b[channels[i+1][0]],a=step(f,b[key],7);
     fill(c,x,y,293,224,paper);fill(c,x,y,293,6,active?gold:'#91afaa');
     symbol(c,key,x+23,y+18,.7+.3*a);
     type(c,title,x+20,y+150,38,ink,'InterBold','left',255);
     type(c,caption,x+21,y+194,26,'#3b5b5d','InterMedium','left',256);
   });
 }else{
   type(c,'So sánh từng kênh',56,327,53,white,'Playfair');
   const items=[['return','Lợi nhuận','Có thể sinh lời bao nhiêu?'],['risk','Rủi ro','Có thể mất bao nhiêu?'],['liquidity','Thanh khoản','Đổi ra tiền nhanh đến đâu?']];
   items.forEach(([k,title,desc],i)=>{
     if(f<b[k])return;
     const y=385+170*i,a=step(f,b[k],8);
     fill(c,54,y,612,147,paper);fill(c,54,y,5,147,gold);
     type(c,title,81,y+65,39,ink,'InterBold');
     c.save();c.globalAlpha=.65+.35*a;type(c,desc,82,y+116,32,'#355657');c.restore();
   });
 }
 c.restore();
}
module.exports={power,allocation};
