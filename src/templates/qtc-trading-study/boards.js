(function(){
 const {number, shots}=edition;
 const scenes=Object.fromEntries(shots.map(s=>[s.id,[s.duration]]));
 const bg='#091e30', pane='#10293d', text='#f2f4f1', dim='#afc2d0', teal='#80e2c5', amber='#ffc77e', grid='#2a4558', blue='#90cdf9';
 const clamp=x=>Math.max(0,Math.min(1,x));
 const txt=(x,y,v,size=22,c=text,anchor='start',weight=600)=>'<text x="'+x+'" y="'+y+'" text-anchor="'+anchor+'" font-family="Arial,sans-serif" font-weight="'+weight+'" font-size="'+size+'" fill="'+c+'">'+v+'</text>';
 const line=(x,y,X,Y,c=grid,w=1,d='')=>'<line x1="'+x+'" y1="'+y+'" x2="'+X+'" y2="'+Y+'" stroke="'+c+'" stroke-width="'+w+'" stroke-dasharray="'+d+'"/>';
 const rect=(x,y,w,h,c,r=0)=>'<rect x="'+x+'" y="'+y+'" width="'+Math.max(0,w)+'" height="'+Math.max(0,h)+'" rx="'+r+'" fill="'+c+'"/>';
 const dot=(x,y,r,c)=>'<circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="'+c+'"/>';
 const group=(id,body,a=1)=>'<g data-component="'+id+'" opacity="'+a+'">'+body+'</g>';
 const fmt=n=>Number(n.toFixed(1)).toLocaleString('vi-VN');
 const bounds={l:65,r:494,t:144,b:302};
 function plot(values,min,max,progress,color,opts={}){
  const {l,r,t,b}=bounds, pts=values.map((v,i)=>[l+(r-l)*i/(values.length-1),b-(b-t)*(v-min)/(max-min)]);
  const pos=clamp(progress)*(pts.length-1),i=Math.min(Math.floor(pos),pts.length-2),f=pos-i;
  let path='M'+pts[0].join(' ');
  for(let k=1;k<=i;k++)path+=' L'+pts[k].join(' ');
  const tip=pts[i].map((v,k)=>v+(pts[i+1][k]-v)*f);
  path+=' L'+tip.join(' ');
  return group(opts.id||'equity-curve','<path d="'+path+'" stroke="'+color+'" stroke-width="'+(opts.width||4.5)+'" stroke-linecap="round" stroke-linejoin="round" fill="none" '+(opts.dash?'stroke-dasharray="8 5"':'')+'/>')+group('live-marker',dot(tip[0],tip[1],5,color));
 }
 function axes(min,max,ticks,left,right){
  const {l,r,t,b}=bounds;
  return group('calibrated-axis',ticks.map(v=>{const y=b-(b-t)*(v-min)/(max-min);return line(l,y,r+12,y,v===0?dim:grid,v===0?1.8:1,v===0?'':'3 5')+txt(l-10,y+5,fmt(v),17,dim,'end',500)}).join('')+txt(l,330,left,18,dim)+txt(r,330,right,18,dim,'end'));
 }
 function chart(id,frame){
  const s=shots.find(x=>x.id===id),n=s.at;
  function anim(at,d=18){const t=clamp((frame-at)/d);return t*t*(3-2*t)}
  function phase(i){return anim(n[Math.min(i,n.length-1)],Math.max(10,Math.min(35,((n[i+1]||s.duration)-n[i])*.55)))}
  function progression(){const phaseEnd=n[n.length-1]+Math.max(12,Math.min(35,(s.duration-n[n.length-1])*.5));return clamp((frame-n[0])/(phaseEnd-n[0]))}
  function footer(copy){return group('conclusion',rect(21,353,561,48,pane,7)+rect(21,353,4,48,amber,2)+txt(39,384,copy,22,text),phase(n.length-1))}
  function label(x,y,v,col,i){return group('direct-label',txt(x,y,v,21,col,'start',700),phase(i))}
  let content='',title=s.title,unit=s.unit;
  if(s.mode==='compounding'||s.mode==='compareGrowth'){
   const full=s.mode==='compareGrowth',years=full?10:2,vals=Array.from({length:years+1},(_,i)=>100*1.1**i),limit=full?270:125;
   content+=axes(100,limit,full?[100,150,200,250]:[100,110,120],'Năm 0','Năm '+years);
   const p=(phase(0)*.04+phase(1)*.46+phase(2)*.5);
   if(full)content+=plot(vals.map((_,i)=>100+10*i),100,limit,p,dim,{id:'simple-interest-benchmark',dash:true})+label(318,244,'Lãi đơn 200',dim,2);
   content+=plot(vals,100,limit,p,teal)+label(full?344:315,143,full?'259,4 triệu':'121 triệu',teal,2)+footer(full?'Lãi kép = 100 × 1,1¹⁰.':'Năm hai nhận 11 triệu tiền lãi.');
  } else if(s.mode==='drawdown'||s.mode==='forcedSale'){
   const fall=s.mode==='drawdown',v=fall?[100,150,75]:[100,50],top=fall?150:100,bot=fall?50:0;
   content+=axes(bot,top,fall?[50,75,100,150]:[0,50,100],'Ban đầu',fall?'Sau 2 năm':'Lúc cần rút');
   content+=plot(v,bot,top,fall?(phase(1)+phase(2))/2:phase(1),amber,{id:'drawdown-path'});
   content+=label(75,155,fall?'Đỉnh 150':'Vốn 100 triệu',blue,fall?1:0)+group('exit-flag',line(494,146,494,301,amber,2,'4 6')+txt(480,289,fall?'75':'50 triệu',24,amber,'end'),phase(2))+footer(fall?'Tăng 50% rồi giảm 50% → còn 75%.':'Bán lúc giảm 50% → thu về 50 triệu.');
  } else if(s.mode==='trades'){
   content+=group('ten-trades',Array.from({length:10},(_,i)=>{const a=anim((i<7?n[0]+i*3:n[1]+(i-7)*4),10),x=30+i*54;return group('trade-ticket',rect(x,173,47,70,i<7?'#18483e':'#4e3733',6)+txt(x+24,193,'L'+(i+1),15,dim,'middle')+txt(x+24,229,i<7?'+':'−',32,i<7?teal:amber,'middle'),a)}).join(''));
   content+=label(44,286,'7 lệnh thắng',teal,0)+label(365,286,'3 lệnh thua',amber,1)+footer('Tỷ lệ thắng chỉ đếm số lệnh.');
  } else if(s.mode==='pnl'){
   const wins=phase(0)*7,losses=phase(1)*3;
   const values=[0,1,2,3,4,5,6,7,4,1,-2],xx=i=>65+i*42.9,yy=v=>302-(v+3)*158/11;
   content+=axes(-3,8,[-2,0,4,7],'Lệnh 0','Lệnh 10');
   content+=group('break-even',line(65,yy(0),510,yy(0),dim,1.8,'5 4'));
   for(let i=1;i<=10;i++){
    const state=clamp(i<=7?wins-i+1:losses-i+8);
    if(state<=0) continue;
    const col=i<=7?teal:amber,current=values[i-1]+(values[i]-values[i-1])*clamp(state*2-1);
    const x=xx(i-1)+42.9*clamp(state*2);
    content+=group('trade-step',line(xx(i-1),yy(values[i-1]),x,yy(values[i-1]),col,3.8)+line(x,yy(values[i-1]),x,yy(current),col,3.8));
    if(state>.94)content+=group('closed-fill',dot(xx(i),yy(values[i]),4.2,col));
   }
   content+=group('peak-tag',txt(xx(7)-4,yy(7)-13,'+7 triệu',19,teal,'middle'),phase(0))+group('loss-tag',txt(xx(10)-6,yy(-2)-14,'−2 triệu',19,amber,'end'),phase(2))+footer('Thứ tự lệnh minh họa · +7 − 9 = −2 triệu.');
  } else if(s.mode==='expectancy'){
   const items=[['7 × 1','+7',teal,7],['3 × 3','−9',amber,9]];
   content+=group('payoff-bars',items.map(([l,v,c,a],i)=>txt(42,181+70*i,l,24,dim)+rect(149,159+i*70,32*a*phase(0),27,c,4)+txt(465,182+70*i,v,25,c)).join(''))+label(38,320,'Bình quân: −2 ÷ 10',text,1)+footer('Kỳ vọng mẫu: −0,2 triệu mỗi lệnh.');
  } else if(s.mode==='rate'){
   const p=(phase(0)+phase(1))/2;content+=axes(0,100,[0,50,95],'0 tháng','12 tháng');
   content+=plot([0,95],0,100,p,teal)+plot([0,9.5],0,100,p,blue,{dash:true,id:'second-principal'})+label(313,149,'1 tỷ → 95 triệu',teal,1)+label(232,282,'100 triệu → 9,5 triệu',blue,0)+footer('Giả định đủ 12 tháng, lãi suất 9,5%/năm.');
  } else if(s.mode==='sector'){
   content+=group('sector-basket',Array.from({length:10},(_,i)=>{const x=28+i%5*110,y=152+Math.floor(i/5)*64;return group('holding',rect(x,y,101,50,phase(2)>.5?'#473531':pane,5)+txt(x+12,y+32,'NH '+String(i+1).padStart(2,'0'),19,dim)+txt(x+82,y+32,phase(2)>.5?'↓':'·',22,amber,'middle'),anim(n[0]+i*2))}).join(''))+label(40,318,'10 mã • cùng rủi ro ngành',blue,1)+footer('Cú sốc ngành có thể tác động cả 10 mã.');
  } else if(s.mode==='correlation'){
   const pp=progression(),v=[5,6,5.8,7,5.1,4,3.5],w=[4,4.8,4.7,5.8,4.2,3.7,3.1],h=[4,3.9,4.3,4,4.8,5,5.9];
   content+=group('scenario-grid',[168,220,270,300].map(y=>line(55,y,511,y,grid,1,'3 6')).join(''))+plot(v,2,8,pp,blue)+plot(w,2,8,pp,amber,{id:'common-exposure',dash:true})+group('offsetting-path',plot(h,2,8,phase(2),teal),phase(2))+label(48,145,'Các phản ứng giả định',dim,0)+footer('Đa dạng hóa phụ thuộc cách tài sản biến động.');
  } else if(s.mode==='assets'){
   const labs=[['Vàng','Giá có thể giảm'],['Bitcoin','Có thể cùng giảm'],['Đất','Có thể khó bán']];
   labs.forEach(([a,b],i)=>{const y=148+i*65,co=i===2?blue:amber;
    let glyph=i===2?line(176,y+22,260,y+22,co,3,'6 5')+rect(256,y+13,5,19,co):line(178,y+8,205,y+15,co,3)+line(205,y+15,222,y+13,co,3)+line(222,y+13,259,y+34,co,3);
    content+=group('asset-response',txt(39,y+27,a,25,text)+glyph+txt(286,y+27,b,22,co),phase(i))});
   content+=footer('Kịch bản trong lời kể · giá và thanh khoản.');
  } else if(s.mode==='terms'){
   const xs=[65,252,476];content+=group('maturity-ladder',line(65,218,476,218,grid,4)+txt(56,268,'Gửi vốn',20,dim)+txt(405,268,'Đáo hạn',20,dim));
   content+=group('term-window',line(65,218,65+411*phase(0),218,blue,5)+dot(65,218,8,blue),phase(0))+group('early-exit',line(252,166,252,241,amber,2,'5 4')+txt(177,156,'Nếu rút sớm?',23,amber),phase(1))+group('terms-check',dot(476,218,10,teal)+txt(36,316,'Đọc điều kiện của từng sản phẩm.',22,text),phase(2))+footer('Kỳ hạn • khả năng rút • điều kiện nhận lãi.');
  } else if(s.mode==='horizon'||s.mode==='liquidity'){
   const list=s.mode==='horizon'?[['Đầu tư','Hôm nay'],['Cần tiền','Ngày đến hạn'],['Rút vốn','Tiền khả dụng']]:[['Thời hạn','Ngày cần vốn'],['Rủi ro','Mức lỗ chịu được'],['Thanh khoản','Khả năng bán']];
   content+=group('time-axis',line(66,226,520,226,grid,4));
   list.forEach(([a,b],i)=>{const x=76+i*213;content+=group('liquidity-stop',dot(x,226,12,[blue,amber,teal][i])+txt(x,185,a,23,text,'middle')+txt(x,277,b,19,dim,'middle'),phase(i))});
   content+=footer(s.mode==='horizon'?'Bắt đầu từ ngày bạn cần dùng tiền.':'Chọn danh mục theo thời điểm cần vốn.');
  } else {
   const labels=s.labels;labels.forEach(([a,b],i)=>{const y=150+i*69,c=[blue,amber,teal][i];content+=group('instrument-row',rect(25,y,545,53,pane,6)+rect(25,y,5,53,c,2)+txt(45,y+34,a,25,c)+txt(220,y+34,b,22,text),phase(i))});
   content+=footer(s.foot);
  }
  return '<svg xmlns="http://www.w3.org/2000/svg" width="606" height="424">'+rect(0,0,606,424,bg)+group('board-header',txt(26,39,unit,18,blue)+txt(26,90,title,36,text)+line(27,111,563,111,grid,1.5))+content+'</svg>';
 }
 globalThis.financeCharts={scenes,chart};
})();
