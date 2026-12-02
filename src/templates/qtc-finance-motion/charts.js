// Shared scene-local chart renderer. Coordinates are inside the editorial window.
(function(root){
 const scenes = {
  Outlook:[197,'ĐỊNH GIÁ CỔ PHIẾU','Giá nhìn về tương lai','Kết quả đã biết','Kỳ vọng mới',90],
  Growth:[341,'TĂNG TRƯỞNG LỢI NHUẬN','Tăng trưởng vẫn hụt kỳ vọng','Thị trường kỳ vọng','Doanh nghiệp đạt',124],
  Loss:[274,'KẾT QUẢ KINH DOANH','Vẫn lỗ, nhưng lỗ ít hơn','Kỳ trước','Kỳ này',101],
  Valuation:[130,'MÔ HÌNH ĐỊNH GIÁ','Ba lực tác động lên giá','Kỳ vọng','Định giá',60],
  Horizon:[155,'THỜI GIAN NẮM GIỮ','Một phiên hay vài năm?','Vài năm','Vài ngày',79],
  Thesis:[277,'CĂN CỨ MUA CỔ PHIẾU','Điều gì đứng sau lệnh mua?','Doanh nghiệp','Định giá',113],
  Price:[131,'GIAO DỊCH NGẮN HẠN','Nếu chỉ nhìn đường giá…','Giá quan sát','Kỳ vọng',92],
  Forex:[91,'THỊ TRƯỜNG NGOẠI HỐI','Hai phía của một giao dịch','Quầy mua vào','Quầy bán ra',40]
 };
 const ink='#eef6ff', ice='#85cdf7', gold='#f6c27d', mint='#91dec6', faint='#385871';
 function chart(id,f){
  const [len,section,title,a,b,beat]=scenes[id];
  const reveal=(at,d=22)=>{let t=Math.max(0,Math.min(1,(f-at)/d));return t*t*(3-2*t)};
  const txt=(x,y,t,size=22,color=ink,weight=500)=>'<text x="'+x+'" y="'+y+'" fill="'+color+'" font-family="Arial, sans-serif" font-size="'+size+'" font-weight="'+weight+'">'+t+'</text>';
  const rect=(x,y,w,h,c,rx=4)=>'<rect x="'+x+'" y="'+y+'" width="'+Math.max(0,w)+'" height="'+h+'" rx="'+rx+'" fill="'+c+'"/>';
  const line=(x,y,X,Y,c,w=2,dash='')=>'<line x1="'+x+'" y1="'+y+'" x2="'+X+'" y2="'+Y+'" stroke="'+c+'" stroke-width="'+w+'" stroke-dasharray="'+dash+'"/>';
  const dot=(x,y,r,c)=>'<circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="'+c+'"/>';
  const layer=(name,s,opacity=1)=>'<g data-component="'+name+'" opacity="'+opacity+'">'+s+'</g>';
  const axis=(ys)=>layer('ruled-axis',ys.map(y=>line(42,y,522,y,faint,1)).join(''));
  const point=(x,y,label,col,alpha)=>layer('value-marker',dot(x,y,7,col)+txt(x+12,y+6,label,22,col,700),alpha);
  const trace=(pts,p,color,style='')=>{
   const path=pts.map(([x,y],i)=>(i?'L':'M')+x+' '+y).join(' ');
   return layer('drawn-series','<path d="'+path+'" pathLength="1" stroke="'+color+'" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" fill="none" stroke-dasharray="'+p+' 2"/>'+style);
  };
  const label=(s,at)=>layer('interpretation-band',rect(28,347,513,46,'#13334a',9)+txt(44,378,s,23,mint,650),reveal(at));
  const rail=(y,p,color)=>layer('interval-rail',rect(43,y,468,12,'#233e52')+rect(43,y,468*p,12,color));
  const vbar=(x,w,h,base,c)=>layer('vertical-measure',rect(x,base-h,w,h,c,5));
  const bracket=(x1,x2,y,str,p)=>layer('delta-bracket',line(x1,y,x2,y,gold)+line(x1,y-5,x1,y+7,gold)+line(x2,y-5,x2,y+7,gold)+txt(x1+8,y-9,str,20,gold,700),p);
  const flag=(x,y,str,p,c)=>layer('event-flag',line(x,y+8,x,y+34,c,2)+dot(x,y+34,5,c)+txt(x-8,y,str,21,c,650),p);
  let g='',p=reveal(6,36),q=reveal(beat,32);
  if(id==='Growth'){
   g=axis([185,254])+txt(43,145,a)+rail(159,p,ice)+txt(457,146,'30%',33,ice,700)+layer('reported-result',txt(43,240,b)+rail(253,q/3,mint)+txt(457,240,'10%',33,mint,700),q)+bracket(199,511,325,'20 điểm phần trăm',reveal(beat+45))+label('Tăng 10% vẫn thấp hơn mức kỳ vọng.',beat+60);
  }else if(id==='Loss'){
   g=axis([162,232,302])+layer('break-even-line',line(40,162,519,162,mint,2,'7 5')+txt(42,149,'Hòa vốn',22,mint))+layer('loss-column',rect(110,164,75,126*p,ice)+rect(358,164,75,50*q,gold))+txt(100,329,a)+txt(350,329,b)+trace([[185,290],[260,267],[355,216]],q,gold)+label('Thu hẹp khoản lỗ ≠ có lãi.',170);
  }else if(id==='Horizon'){
   g=axis([218,302])+txt(43,151,'Nắm giữ dài hạn',25)+rail(172,p,ice)+flag(453,227,'Vài năm',p,ice)+layer('short-window',txt(42,274,'Nắm giữ ngắn hạn',25)+rail(287,.12*q,gold),q)+label('Thời gian chỉ là một dấu hiệu.',109);
  }else if(id==='Thesis'||id==='Valuation'){
   const names=id==='Thesis'?['Doanh nghiệp','Định giá','Tăng trưởng']:['Kỳ vọng','Định giá','Dòng tiền'];
   const detail=id==='Thesis'?['Hoạt động cốt lõi','Giá so với giá trị','Triển vọng dài hạn']:['Kết quả tương lai','Mức giá đang trả','Sức cầu trên thị trường'];
   g=axis([182,249,317])+layer('model-spine',line(61,160,61,160+135*reveal(10,len*.6),ice,3));
   names.forEach((n,i)=>{let t=reveal([0,id==='Thesis'?113:13,id==='Thesis'?165:60][i]);g+=layer('model-node',dot(61,159+67*i,10,i===2?gold:ice)+txt(86,168+67*i,n,24,ink,700)+txt(274,168+67*i,detail[i],21,ice),t)});
   g+=label(id==='Thesis'?'Xét căn cứ ra quyết định mua.':'Ba yếu tố cùng tác động đến giá.',len-48);
  }else if(id==='Price'){
   const bars=[[64,248,232],[105,233,251],[146,249,211],[187,212,224],[228,224,190],[269,191,210],[310,209,183]];
   g=axis([172,226,280])+layer('ohlc-candles',bars.map(([x,o,c],i)=>{let col=c<o?mint:gold;return '<g opacity="'+reveal(i*6,12)+'">'+line(x,Math.min(o,c)-15,x,Math.max(o,c)+11,col,2)+rect(x-9,Math.min(o,c),18,Math.abs(c-o),col,2)+'</g>'}).join(''))+layer('forecast-branch',line(328,183,328+116*reveal(50),183-49*reveal(50),ice,3,'6 6')+txt(360,187,'Kỳ vọng',22,ice),reveal(50))+txt(43,322,'Đường giá minh họa',21)+label('Dự đoán giá chưa phải phân tích doanh nghiệp.',87);
  }else if(id==='Forex'){
   g=axis([206,301])+layer('two-way-flow',line(60,185,64+408*p,185,ice,5)+txt(45,153,a,27,ice)+txt(455,191,'▶',23,ice)+line(472,270,472-408*q,270,gold,5)+txt(45,244,b,27,gold)+txt(48,277,'◀',23,gold),1);
  }else{
   g=axis([165,235,303])+trace([[52,289],[113,262],[178,273],[235,223]],p,ice)+point(236,223,'Hiện tại',ice,p)+layer('scenario-envelope','<path d="M236 223L514 128L514 234Z" fill="'+ice+'" opacity=".16"/>',q)+trace([[236,223],[315,203],[408,191],[505,151]],q,gold)+txt(44,327,'Kết quả đã biết',21,ice)+layer('scenario-label',txt(338,327,'Kỳ vọng tương lai',21,gold),q)+label('Giá phản ánh cả kỳ vọng mới.',beat+12);
  }
  return '<svg xmlns="http://www.w3.org/2000/svg" width="606" height="423" viewBox="0 0 606 423">'+rect(0,0,606,423,'#091f34',0)+txt(30,40,section,19,ice,700)+txt(28,94,title,37,ink,700)+g+'</svg>';
 }
 root.financeCharts={scenes,chart}; if(typeof module!=='undefined')module.exports=root.financeCharts;
})(globalThis);

