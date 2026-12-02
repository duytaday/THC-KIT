'use strict';

// Draw in composition space. The bridge pins the hook above and captions below.
const { etch, photograph } = require('./finance_editorial_demo.cjs');
const navy='#091b30', paper='#f3eee2', ice='#a4ddf6', gold='#f2c786', ink='#143748', teal='#286779', rule='#446173';
const fmt=new Intl.NumberFormat('vi-VN',{maximumFractionDigits:1});
function reveal(f,start,length){
  const t=Math.max(0,Math.min(1,(f-start)/Math.max(1,length)));
  return t*t*(3-2*t);
}
function box(c,x,y,w,h,col){c.fillStyle=col;c.fillRect(x,y,w,h);}
function text(c,str,x,y,size,col,font='InterMedium',align='left'){
  c.fillStyle=col;c.font=size+'px '+font;c.textAlign=align;c.textBaseline='alphabetic';c.fillText(str,x,y);
}
function stroke(c,pts,col,w=2){
  c.beginPath();pts.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y));
  c.strokeStyle=col;c.lineWidth=w;c.stroke();
}
function point(c,x,y,r,col){c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.fillStyle=col;c.fill();}
function buyingPowerChart(c,p,progress){
  const pts=p.points, n=pts.length-1, ceiling=pts[0].value;
  const x=k=>115+505*k/n, y=v=>973-372*v/ceiling;
  for(const fraction of [0,.5,1]){
    const yy=y(fraction*ceiling);
    stroke(c,[[114,yy],[622,yy]],rule,1);
    text(c,fmt.format(fraction*ceiling),100,yy+8,22,paper,'InterMedium','right');
  }
  for(const k of [0,n])text(c,pts[k].label,x(k),1017,24,paper,'InterMedium',k?'right':'left');
  const step=n*progress, k=Math.floor(step), a=pts[k].value,b=pts[Math.min(n,k+1)].value;
  const end=[x(step),y(a+(b-a)*(step-k))];
  const coords=pts.slice(0,k+1).map((v,i)=>[x(i),y(v.value)]).concat([end]);
  const wash=c.createLinearGradient(0,600,0,974);wash.addColorStop(0,'rgba(164,221,246,.28)');wash.addColorStop(1,'rgba(164,221,246,0)');
  c.beginPath();c.moveTo(x(0),y(0));coords.forEach(q=>c.lineTo(...q));c.lineTo(end[0],y(0));c.closePath();c.fillStyle=wash;c.fill();
  stroke(c,coords,ice,5);point(c,...end,8,gold);
}
function power(c,s,f,assets){
  const p=s.props,b=p.speechFrames,first=p.points[0],last=p.points.at(-1);
  const rate=fmt.format(p.annualRate*100)+'%/năm', share=last.value/first.value;
  const image=assets[p.imageKeys[0]];
  c.save();box(c,0,0,720,1280,navy);
  if(f<b.inflation){
    const horizon=f>=b.horizon;
    photograph(c,image,0,215,720,horizon?352:528,(horizon?1.24:1.02)+.07*reveal(f,horizon?b.horizon:0,70));
    const yy=horizon?646:785;
    text(c,horizon?'Thời gian nắm giữ':'Tiền mặt hôm nay',62,yy,39,paper,'Playfair');
    text(c,horizon?p.horizonLabel:fmt.format(first.value),58,yy+122,104,ice,'InterBold');
    if(horizon){
      const x1=643, x0=67, y=881;
      stroke(c,[[x0,y],[x1,y]],rule,3);
      const travel=reveal(f,b.horizon,36);
      stroke(c,[[x0,y],[x0+(x1-x0)*travel,y]],gold,4);
      for(let i=0;i<p.points.length;i++){const x=x0+(x1-x0)*i/(p.points.length-1);stroke(c,[[x,y+5],[x,y+15]],paper,1);}
      text(c,first.label,x0,942,26,paper);text(c,last.label,x1,942,26,paper,'InterMedium','right');
    }else text(c,p.unit,64,yy+179,35,paper);
  }else if(f<b.result){
    text(c,'Sức mua qua từng năm',62,346,53,paper,'Playfair');
    text(c,'Lạm phát giả định '+rate,63,416,30,gold);
    text(c,p.unit,64,539,26,ice);
    buyingPowerChart(c,p,reveal(f,b.inflation,b.result-b.inflation-5));
  }else if(f<b.interpretation){
    photograph(c,image,0,215,720,435,1.26+.10*reveal(f,b.result,84));
    text(c,'Sức mua sau '+p.horizonLabel,60,683,47,paper,'Playfair');
    text(c,fmt.format(last.value),56,872+12*(1-reveal(f,b.result,12)),158,ice,'InterBold');
    text(c,p.unit+' theo giá hôm nay',64,950,35,paper);
    text(c,'Lạm phát giả định '+rate,65,1030,28,gold);
  }else{
    // A separate comparison panel keeps the photo intact; lengths share a true zero.
    photograph(c,image,0,215,720,282,1.04+.08*reveal(f,b.interpretation,95));
    text(c,'Cùng tiền, ít hàng hơn',58,536,48,paper,'Playfair');
    text(c,'Sức mua tính bằng '+p.unit,60,591,28,paper);
    for(const [i,item] of [first,last].entries()){
      const yy=702+i*130, width=596*item.value/first.value;
      text(c,item.label,62,yy,30,paper);
      text(c,fmt.format(item.value),658,yy,36,i?gold:ice,'InterBold','right');
      box(c,62,yy+24,596,18,rule);
      box(c,62,yy+24,width*(.75+.25*reveal(f,b.interpretation,12)),18,i?gold:ice);
    }
    text(c,fmt.format(Math.round(100*share))+'%',58,1031,87,gold,'InterBold');
    text(c,'sức mua ban đầu',61,1087,34,paper);
  }
  c.restore();
}
function engraving(c,key,x,y,scale,progress){
  c.save();c.translate(x,y);c.scale(scale,scale);etch(c,key,progress);c.restore();
}
function allocation(c,s,f){
  const b=s.props.allocationFrames;
  const options=[['deposit','Tiền gửi'],['stock','Cổ phiếu'],['bond','Trái phiếu'],['property','Bất động sản']];
  c.save();c.beginPath();c.rect(0,215,720,759);c.clip();box(c,0,215,720,759,navy);
  const active=options.filter(([key])=>f>=b[key]).at(-1);
  if(f<b.allocate){
    box(c,40,282,640,555,paper);
    engraving(c,'cash',360,538,1.24+.17*reveal(f,0,b.allocate),.55+.45*reveal(f,0,30));
    text(c,'Nguồn vốn',361,760,63,ink,'Playfair','center');
  }else if(!active){
    text(c,'Phân bổ vốn',58,346,55,paper,'Playfair');
    const x=360,y=508;
    point(c,x,y,59,gold);text(c,'₫',x,y+21,68,ink,'InterBold','center');
    for(let i=0;i<4;i++){
      const dest=96+i*176,k=reveal(f,b.allocate+i*5,23);
      stroke(c,[[x,y+60],[x,622],[x+(dest-x)*k,622],[x+(dest-x)*k,622+56*k]],ice,3);
      if(k>0)point(c,x+(dest-x)*k,622+56*k,7*k,ice);
    }
    text(c,'Chọn kênh',360,806,51,paper,'Playfair','center');
  }else if(f<b.return){
    const [key,name]=active;
    const overview=key==='property'&&f>=b.property+35;
    if(overview){
      text(c,'Các kênh phân bổ',55,326,51,paper,'Playfair');
      options.forEach(([id,title],i)=>{
        const xx=50+(i%2)*320,yy=366+Math.floor(i/2)*254;
        box(c,xx,yy,303,234,paper);engraving(c,id,xx+152,yy+101,.70,1);
        text(c,title,xx+152,yy+204,28,ink,'InterMedium','center');
      });
    }else{
      const a=reveal(f,b[key],12);
      box(c,44,288,632,520,paper);engraving(c,key,360+(1-a)*22,515,1.27,.48+.52*a);
      text(c,name,360,741,57,ink,'Playfair','center');
      options.forEach(([id],i)=>box(c,60+152*i,858,135,5,id===key?gold:rule));
    }
  }else{
    text(c,'So sánh từng kênh',56,327,51,paper,'Playfair');
    const criteria=[['return','Lợi nhuận'],['risk','Rủi ro'],['liquidity','Thanh khoản']];
    for(const [i,[key,name]] of criteria.entries()){
      if(f<b[key])continue;
      const a=reveal(f,b[key],11), y=386+157*i;
      box(c,51,y,618,128,paper);text(c,name,82,y+83,47,ink,'Playfair');
      const x=543,mid=y+65;
      if(i===0)stroke(c,[[x-53,mid+21],[x-18,mid-1],[x+2,mid+5],[x+47,mid-24*a]],teal,5);
      if(i===1)for(const side of [-1,1])stroke(c,[[x-53,mid],[x-19,mid],[x+45,mid+side*26*a]],teal,5);
      if(i===2){stroke(c,[[x-54,mid],[x-5,mid]],teal,4);point(c,x+26,mid,25,gold);text(c,'₫',x+26,mid+10,28,ink,'InterBold','center');}
    }
  }
  c.restore();
}
module.exports={power,allocation};
