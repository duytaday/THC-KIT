'use strict';

// A fixed nominal amount and an animated window onto the same basket.
// The width and amount follow the episode's compiled annual purchasing power.
module.exports = function drawBasket(ctx, scene, frame, assets, cues, kit) {
  if (scene.props.pacing === 'cut-sequence') {
    return drawCutSequence(ctx, scene, frame, assets, kit);
  }
  const p = scene.props;
  const points = p.points;
  const opening = points[0].value;
  const clamp = x => Math.max(0, Math.min(1, x));
  const ease = x => 1 - (1 - clamp(x)) ** 3;
  const sweep = clamp((frame - cues.start) / (cues.result - cues.start));
  const year = Math.round(sweep * (points.length - 1));
  const current = points[year].value;
  const index = sweep * (points.length - 1);
  const fraction = index % 1;
  const low = Math.floor(index);
  const power = (points[low].value * (1 - fraction) + points[Math.min(low + 1, points.length - 1)].value * fraction) / opening;
  const ink = '#10283c', paper = '#f6f2e9', gold = '#f0c785';
  const {navy, ice, white, muted} = kit.palette;
  const number = new Intl.NumberFormat('vi-VN');
  function label(s,x,y,size,color,font='InterMedium',max=605) {
    ctx.fillStyle=color; ctx.font=size+'px '+font; ctx.textAlign='left';
    ctx.fillText(s,x,y,max);
  }
  ctx.save();
  ctx.fillStyle = navy; ctx.fillRect(0,0,720,1280);
  const photo = assets[p.imageKeys[0]];
  const x=42, y=252, w=636, h=390;
  ctx.save();
  ctx.beginPath(); ctx.roundRect(x,y,w,h,20); ctx.clip();
  const scale = Math.max(w/photo.width,h/photo.height) * (1 + .065 * ease(frame/scene.durationFrames));
  const dw = photo.width*scale, dh=photo.height*scale;
  ctx.drawImage(photo,x+(w-dw)/2,y+(h-dh)*.46,dw,dh);
  const edge = x+w*power;
  ctx.fillStyle='rgba(7,24,46,.86)'; ctx.fillRect(edge,y,w*(1-power),h);
  ctx.save(); ctx.beginPath(); ctx.rect(edge,y,w*(1-power),h); ctx.clip();
  ctx.strokeStyle='rgba(192,208,220,.18)'; ctx.lineWidth=2;
  for (let k=x-h;k<x+w;k+=22) {
    ctx.beginPath();ctx.moveTo(k,y+h);ctx.lineTo(k+h,y);ctx.stroke();
  }
  ctx.restore();
  if (sweep>0) {ctx.fillStyle=gold;ctx.fillRect(edge-2,y,4,h);}
  const shade=ctx.createLinearGradient(0,y+h-126,0,y+h);
  shade.addColorStop(0,'rgba(7,24,46,0)');shade.addColorStop(1,'rgba(7,24,46,.88)');
  ctx.fillStyle=shade;ctx.fillRect(x,y+h-126,w,126);
  label('Giỏ hàng',x+24,y+h-24,42,white,'Playfair');
  ctx.restore();

  const shift = 42*(1-ease(frame/17));
  ctx.save();ctx.translate(0,shift);
  ctx.fillStyle=paper;ctx.beginPath();ctx.moveTo(58,657);ctx.lineTo(662,657);ctx.lineTo(662,1030);
  for(let i=0;i<24;i++){const right=662-i*(604/24);ctx.lineTo(right-604/48,1039);ctx.lineTo(right-604/24,1030);}
  ctx.closePath();ctx.fill();
  label('TIỀN MẶT',86,715,25,ink,'InterBold');
  const nominal=number.format(opening)+' '+p.unit;
  ctx.textAlign='right';ctx.fillStyle=ink;ctx.font='32px InterBold';ctx.fillText(nominal,632,717,374);
  ctx.strokeStyle='#b5bebc';ctx.lineWidth=1.5;ctx.setLineDash([5,6]);
  ctx.beginPath();ctx.moveTo(86,746);ctx.lineTo(633,746);ctx.stroke();ctx.setLineDash([]);
  label('Sức mua theo giá hôm nay',86,806,32,ink);
  label(number.format(current),82,922,111,ink,'InterBold',340);
  label(p.unit,86,982,32,ink);
  ctx.fillStyle=ink;ctx.beginPath();ctx.roundRect(462,839,165,58,29);ctx.fill();
  ctx.fillStyle=white;ctx.textAlign='center';ctx.font='27px InterBold';ctx.fillText(points[year].label,544,877,146);
  ctx.restore();
  const speech = p.speechFrames;
  if (speech && frame >= speech.horizon && frame < cues.start) {
    ctx.globalAlpha=ease((frame-speech.horizon+1)/5);
    label('Giữ tiền mặt trong '+p.horizonLabel,58,1111,34,ice,'InterBold');
    ctx.globalAlpha=1;
  }
  const resultAge = frame-(speech ? speech.interpretation : cues.result);
  if (resultAge>=0) {
    ctx.globalAlpha=ease(resultAge/15);
    const remaining = number.format(Math.round(100*current/opening));
    label('Còn khoảng '+remaining+'% sức mua ban đầu',58,1111,34,ice,'InterBold');
  } else if (!speech || frame < speech.horizon || frame >= cues.start) {
    label('Ví dụ giả định',58,1111,29,muted);
  }
  ctx.restore();
  kit.drawHeader(ctx,{lines:speech && frame < cues.start ? [scene.headline[0], ''] : scene.headline});
};

function drawCutSequence(ctx, scene, frame, assets, kit) {
  const p = scene.props;
  const starts = p.shotStarts;
  const shot = starts.findLastIndex(start => start <= frame);
  const age = frame - starts[shot];
  const duration = (starts[shot + 1] ?? scene.durationFrames) - starts[shot];
  const progress = age / duration;
  const enter = 1 - (1 - Math.min(1, (age + 1) / 9)) ** 3;
  const {navy, ice, white, muted, line} = kit.palette;
  const paper = '#f6f2e9', ink = '#10283c', gold = '#f0c785';
  const points = p.points, years = points.length - 1;
  const nominal = points[0].value, real = points[years].value;
  const fmt = value => value.toLocaleString('vi-VN', {maximumFractionDigits: 2});
  const rate = fmt(100*p.annualRate) + '%';
  const photo = assets[p.imageKeys[0]];
  function card(x,y,w,h,fill,r=18) {
    ctx.beginPath(); ctx.roundRect(x,y,w,h,r); ctx.fillStyle=fill; ctx.fill();
  }
  function text(value,x,y,size,color=white,font='InterBold',maxWidth=600) {
    ctx.fillStyle=color; ctx.font=size+'px '+font; ctx.textAlign='left';
    ctx.fillText(String(value),x,y,maxWidth);
  }
  function picture(x,y,w,h,zoom,focus) {
    ctx.save(); ctx.beginPath(); ctx.roundRect(x,y,w,h,18); ctx.clip();
    const scale = Math.max(w/photo.width,h/photo.height)*zoom;
    const dw = photo.width*scale, dh=photo.height*scale;
    ctx.drawImage(photo,x+(w-dw)*focus,y+(h-dh)*.48,dw,dh); ctx.restore();
  }
  function bar(x,y,w,h,fraction,color) {
    card(x,y,w,h,line,h/2);
    if (fraction>0) card(x,y,w*fraction,h,color,Math.min(h/2,w*fraction/2));
  }
  ctx.save(); ctx.fillStyle=navy; ctx.fillRect(0,0,720,1280);
  ctx.save(); ctx.translate(0,12*(1-enter));
  if (shot===0) {
    picture(40,255,640,505,1.02+.08*progress,.38);
    card(65,682,590,302,paper);
    text('Tiền mặt hôm nay',98,754,40,ink,'Playfair');
    text(fmt(nominal),94,883,106,ink);
    text(p.unit,100,942,36,ink,'InterMedium');
  } else if (shot===1) {
    text('Thời gian nắm giữ',52,360,40,muted,'Playfair');
    card(50,419,620,482,paper);
    text(p.horizonLabel,83,627,110,ink);
    const n=Math.min(10,years);
    for(let i=0;i<n;i++) {
      const x=86+i*(546/n);
      card(x,725,546/n-6,42,i/n<=progress ? '#276797' : '#cbd4d5',5);
    }
    text('Giữ nguyên tiền mặt',85,847,36,ink,'InterMedium');
  } else if (shot===2) {
    picture(40,251,640,724,1.18+.10*progress,.70);
    card(73,569,574,347,paper);
    text('Lạm phát giả định',109,660,44,ink,'Playfair');
    text(rate,104,804,114,ink);
    text('mỗi năm',110,869,38,ink,'InterMedium');
    text('Chỉ số giá',50,1032,32,muted,'InterMedium');
    const maximum = 100*(1+p.annualRate);
    bar(49,1058,410,12,100/maximum,ice);
    bar(49,1100,410,12,(100+(maximum-100)*enter)/maximum,gold);
    text('100',480,1075,30,white);
    text(fmt(maximum),480,1118,30,gold);
  } else if (shot===3) {
    text('Cùng một số tiền',50,335,38,muted,'Playfair');
    text('Sức mua giảm dần',48,432,63,white);
    text('Chỉ số sức mua · năm đầu = 100',50,496,27,muted,'InterMedium');
    const toX=i=>80+560*i/years;
    const toY=i=>530+280*(nominal-points[i].value)/Math.max(1,nominal-real);
    [550,685,820].forEach(y=>card(68,y,580,2,line,1));
    const t=Math.min(1,(age+1)/(duration*.82))*years, n=Math.floor(t);
    ctx.strokeStyle=ice;ctx.lineWidth=8;ctx.lineJoin='round';ctx.beginPath();ctx.moveTo(toX(0),toY(0));
    for(let i=1;i<=n;i++) ctx.lineTo(toX(i),toY(i));
    const next=Math.min(n+1,years), py=toY(n)+(toY(next)-toY(n))*(t-n);
    ctx.lineTo(toX(t),py);ctx.stroke();ctx.beginPath();ctx.arc(toX(t),py,10,0,Math.PI*2);ctx.fillStyle=gold;ctx.fill();
    text(points[0].label,60,910,32,muted);text(points[years].label,485,910,32,muted);
  } else if (shot===4) {
    card(42,303,636,690,paper);
    text('Sức mua sau '+p.horizonLabel,80,416,42,ink,'Playfair');
    text(fmt(real),74,644,148,ink);
    text(p.unit+' theo giá hôm nay',82,714,34,ink,'InterMedium');
    card(83,772,550*enter,4,'#ac7d46',2);
    text(fmt(nominal)+' ÷ (1 + '+rate+')',82,861,43,ink);
    const expression=fmt(nominal)+' ÷ (1 + '+rate+')';
    text(years,84+ctx.measureText(expression).width,836,25,ink);
    text('Kết quả làm tròn',83,935,29,ink,'InterMedium');
  } else if (shot===5) {
    text('Sau khi trừ lạm phát',48,354,53,white);
    text('Tiền mặt',52,518,39,muted,'Playfair');
    text(fmt(nominal)+' '+p.unit,52,598,56,white);
    bar(54,644,600,27,1,ice);
    text('Sức mua theo giá hôm nay',52,791,39,muted,'Playfair');
    text(fmt(real)+' '+p.unit,52,874,56,gold);
    bar(54,920,600,27,real/nominal,gold);
  } else {
    picture(38,256,644,372,1.02+.04*progress,.48);
    const cut=644*real/nominal;
    ctx.fillStyle='rgba(7,24,46,.82)';ctx.fillRect(38+cut,256,644-cut,372);
    ctx.fillStyle=gold;ctx.fillRect(37+cut,256,3,372);
    const cx=200, cy=876, r=113, share=real/nominal;
    ctx.lineWidth=24;
    ctx.beginPath();ctx.arc(cx,cy,r,0,2*Math.PI);ctx.strokeStyle=line;ctx.stroke();
    ctx.beginPath();ctx.arc(cx,cy,r,-Math.PI/2,-Math.PI/2+2*Math.PI*share*enter);ctx.strokeStyle=gold;ctx.stroke();
    const percentage=fmt(Math.round(100*share))+'%';
    ctx.textAlign='center';ctx.font='56px InterBold';ctx.fillStyle=gold;ctx.fillText(percentage,cx,cy+21);
    text('Sức mua',361,856,48,white);
    text('còn lại',361,923,54,white,'Playfair');
    text('So với năm đầu',361,996,29,muted,'InterMedium');
  }
  ctx.restore();
  if (scene.showScenarioBadge !== false) text('Ví dụ giả định',50,1146,26,muted,'InterMedium');
  ctx.restore();
  kit.drawHeader(ctx,{lines:scene.headline});
}
