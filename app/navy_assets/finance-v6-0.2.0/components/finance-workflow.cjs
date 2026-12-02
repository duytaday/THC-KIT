'use strict';
const P={navy:'#07182e',ice:'#89c8ff',white:'#f5f7fb',muted:'#b4c4d8',line:'#355776',gold:'#efd18b'};
const clamp=x=>Math.min(1,Math.max(0,x)),ease=x=>1-(1-clamp(x))**3;
function painter(c){return {
 text(s,x,y,z=30,col=P.white,bold=false,max=580){s=String(s).normalize('NFC');const family=bold?'InterBold':'InterMedium';c.font=`${bold?800:500} ${z}px ${family}`;const w=c.measureText(s).width;const actual=Math.min(z,z*max/Math.max(w,1));if(actual<23.5)throw Error('TEXT_TOO_LONG: shorten or split '+s.slice(0,30));c.font=`${bold?800:500} ${actual}px ${family}`;c.fillStyle=col;c.textAlign='center';c.fillText(s,x,y);},
 box(x,y,w,h,fill='#102b46'){c.fillStyle=fill;c.beginPath();c.roundRect(x,y,w,h,18);c.fill();c.strokeStyle=P.line;c.lineWidth=1.5;c.stroke();},
 line(x,y,xx,yy,col=P.ice,width=2){c.strokeStyle=col;c.lineWidth=width;c.beginPath();c.moveTo(x,y);c.lineTo(xx,yy);c.stroke();}
};}
function brandIntro(c,t,p){
 const q=painter(c),g=c.createLinearGradient(0,620,0,1240);g.addColorStop(0,'rgba(7,24,46,0)');g.addColorStop(.35,'rgba(7,24,46,.92)');g.addColorStop(1,P.navy);c.fillStyle=g;c.fillRect(0,620,720,620);
 c.save();c.globalAlpha=ease(t/.45);q.box(50,748,580,130);q.text(p.name||'DƯƠNG QUANTECHCAP',340,803,39,P.white,true,550);q.text(p.role||'CEO QUỸ QUANTECHCAP',340,851,27,P.ice,true,550);c.restore();
 const tags=p.specialties||['ĐẦU TƯ','QUANT TRADING','QUANT FINANCE'];if(tags.length!==3)throw Error('THREE_SPECIALTIES_REQUIRED');
 tags.forEach((label,i)=>{const a=ease((t-.85-i*.35)/.4);c.save();c.globalAlpha=a;const x=50+i*198,y=930+12*(1-a);q.box(x,y,184,145);const cx=x+92;
 if(i===0){q.line(cx-35,y+51,cx-8,y+39);q.line(cx-8,y+39,cx+12,y+44);q.line(cx+12,y+44,cx+36,y+20);}
 if(i===1){for(let n=0;n<3;n++){const xx=cx-27+n*27;q.line(xx,y+19,xx,y+60);c.fillStyle=P.ice;c.fillRect(xx-6,y+28+n*3,12,20-n*4);}}
 if(i===2){for(let n=0;n<3;n++){c.beginPath();c.arc(cx-28+n*28,y+38+(n%2)*10,7,0,7);c.strokeStyle=P.ice;c.stroke();}q.line(cx-21,y+40,cx-7,y+47);q.line(cx+7,y+47,cx+21,y+40);}
 const lines=label.startsWith('QUANT ')?['QUANT',label.slice(6)]:[label];lines.forEach((v,j)=>q.text(v,cx,y+92+j*30,24,P.white,true,170));c.restore();});
 c.save();c.globalAlpha=ease((t-2.3)/.4);q.text(p.tagline||'Hiểu rõ cơ chế. Ra quyết định có cơ sở.',340,1122,27,P.muted,false,590);c.restore();
}
function validateChart(p){
 if(!['HYPOTHETICAL','HISTORICAL'].includes(p.classification))throw Error('CHART_CLASSIFICATION_REQUIRED');
 if(p.classification==='HISTORICAL'&&(!p.evidenceId||!p.source))throw Error('CHART_EVIDENCE_REQUIRED');
 if(!p.title||!p.unit||!Array.isArray(p.points)||p.points.length<2||p.points.length>100)throw Error('CHART_INPUT_REQUIRED');
 if(p.points.some(x=>!Number.isFinite(x.value)||typeof x.label!=='string'))throw Error('INVALID_CHART_POINT');
 return p.points;
}
function chartDemo(c,t,p,assets){
 const points=validateChart(p),q=painter(c);
 q.text(p.classification==='HISTORICAL'?'SỐ LIỆU CÓ NGUỒN':'VÍ DỤ GIẢ ĐỊNH',340,278,25,p.classification==='HISTORICAL'?P.gold:P.muted,true);
 q.text(p.title,340,342,42,P.white,true);q.text('Đơn vị: '+p.unit,340,386,26,P.muted);
 const x=112,y=697,w=472,h=235,vals=points.map(v=>v.value),lo=Math.min(0,...vals),max=Math.max(0,...vals),hi=max===lo?lo+1:max,sy=v=>y-h*(v-lo)/(hi-lo);
 for(let i=0;i<4;i++){const v=lo+(hi-lo)*i/3,yy=sy(v);q.line(x,yy,x+w,yy,P.line,1);q.text(v.toLocaleString('vi-VN',{maximumFractionDigits:1}),76,yy+9,24,P.muted,false,70);}
 q.line(x,y,x+w,y,P.muted,1.5);const progress=clamp((t-.6)/2.8)*(points.length-1),end=Math.floor(progress);
 c.beginPath();for(let i=0;i<=end;i++){const xx=x+w*i/(points.length-1),yy=sy(points[i].value);i?c.lineTo(xx,yy):c.moveTo(xx,yy);}if(end<points.length-1){const a=points[end].value,b=points[end+1].value;c.lineTo(x+w*progress/(points.length-1),sy(a+(b-a)*(progress-end)));}c.strokeStyle=P.ice;c.lineWidth=4;c.stroke();
 q.text(points[0].label,x+35,739,24,P.muted,false,140);q.text(points.at(-1).label,x+w-35,739,24,P.muted,false,140);
 const ix=Math.min(points.length-1,end);q.text(`${points[ix].label}: ${points[ix].value.toLocaleString('vi-VN')} ${p.unit}`,340,804,35,P.ice,true,575);
 if(p.imageKeys?.length){const keys=p.imageKeys,key=keys[Math.min(keys.length-1,Math.floor(clamp(t/6)*keys.length))],im=assets[key];if(!im)throw Error('DEMO_IMAGE_MISSING: '+key);q.box(65,842,155,118);c.save();c.beginPath();c.roundRect(65,842,155,118,18);c.clip();const phase=clamp(t/6)*keys.length,local=phase-Math.floor(phase);const k=Math.max(155/im.width,118/im.height)*(1+.035*ease(local));c.drawImage(im,65+(155-im.width*k)/2,842+(118-im.height*k)/2,im.width*k,im.height*k);c.restore();q.text(p.imageCaption||'Hình hỗ trợ giải thích',425,886,25,P.muted,false,355);}
 if(p.classification==='HISTORICAL')q.text(p.source,340,1008,24,P.muted,false,580);
}
function explain(c,t,p){
 const q=painter(c);if(!p.title||!Array.isArray(p.steps)||p.steps.length!==3||p.steps.some(x=>!x.title||!x.detail))throw Error('THREE_EXPLANATION_STEPS_REQUIRED');
 q.text(p.title,340,295,42,P.white,true);p.steps.forEach((step,i)=>{const a=ease((t-i*1.15)/.4);c.save();c.globalAlpha=a;const y=350+i*185+12*(1-a);q.box(65,y,550,145);q.text(step.title,340,y+49,34,P.ice,true,510);q.text(step.detail,340,y+104,27,P.white,false,510);if(i<2){q.line(340,y+153,340,y+172);q.line(332,y+165,340,y+173);q.line(348,y+165,340,y+173);}c.restore();});
}
module.exports={brandIntro,chartDemo,explain,validateChart};
