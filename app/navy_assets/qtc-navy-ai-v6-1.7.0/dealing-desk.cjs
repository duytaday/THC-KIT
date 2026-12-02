'use strict';
const ink='#102c3d',cream='#f2ebd7',gold='#fad58c',blue='#adddff';
const clamp=x=>Math.max(0,Math.min(1,x));
const ease=x=>{x=clamp(x);return x*x*(3-2*x)};
function text(c,t,x,y,size,col,align='left',width=460,italic=false){
 c.textAlign=align;c.textBaseline='alphabetic';c.fillStyle=col;
 c.font=(italic?'italic 600 ':'800 ')+size+'px '+(italic?'Playfair':'InterBold');c.fillText(t,x,y,width);
}
function photo(c,img,n,speed=1){
 if(!img)throw Error('Missing verified cash-desk photograph');
 const w=500,h=355,z=1.02+.055*speed*ease(n/(80*speed)),sw=img.width/z,sh=sw*h/w;
 c.save();c.beginPath();c.roundRect(0,0,w,h,16);c.clip();
 c.drawImage(img,(img.width-sw)/2,img.height*.58-sh/2,sw,sh,0,0,w,h);
 const wash=c.createLinearGradient(0,0,0,h);wash.addColorStop(0,'rgba(6,21,31,.18)');wash.addColorStop(.65,'rgba(6,21,31,.44)');wash.addColorStop(1,'rgba(6,21,31,.92)');c.fillStyle=wash;c.fillRect(0,0,w,h);c.restore();
}
function sheet(c,x,y,w,h,angle,fill,draw){
 c.save();c.translate(x,y);c.rotate(angle);
 c.shadowColor='#031020aa';c.shadowBlur=12;c.shadowOffsetY=6;c.fillStyle=fill;c.fillRect(0,0,w,h);
 c.shadowColor='transparent';draw();c.restore();
}
function receipt(c,x,y,angle,name,rate,tint,phase){
 if(phase<=0)return;
 sheet(c,x+(1-phase)*90,y+(1-phase)*18,205,117,angle+(1-phase)*.12,cream,()=>{
 c.fillStyle=tint;c.fillRect(0,0,205,6);text(c,name,13,36,26,ink);
 text(c,rate.toLocaleString('vi-VN')+'%',13,93,58,ink);
 c.strokeStyle='#7b8377';c.setLineDash([3,4]);c.beginPath();c.moveTo(10,105);c.lineTo(195,105);c.stroke();c.setLineDash([]);
 });
}
function spread(c,n,p,img){
 photo(c,img,n,p.photoMotion);
 const [a,b]=p.rates,[f,s,g]=p.reveal,k=ease((n-s+1)/18),result=ease((n-g+1)/14);
 receipt(c,43-12*k,101-51*k+(1-result)*4,-.045,'Huy động',a,'#528aa2',ease((n-f+1)/16));
 receipt(c,257,67,.035,'Cho vay',b,'#bd903d',k);
 if(result>0){
 c.save();c.globalAlpha=result;
 sheet(c,23,219+(1-result)*48,455,121,-.009,'#143b50',()=>{
 text(c,b+'% − '+a+'%',18,33,27,blue);
 text(c,Number((b-a).toFixed(3)).toLocaleString('vi-VN')+' điểm phần trăm',18,79,48,gold);
 text(c,'Trước chi phí và dự phòng',19,108,24,'#e2e9df');});c.restore();
 }
}
function note(c,x,y,z,angle,bright){
 c.save();c.translate(x,y);c.rotate(angle);c.scale(z,z);
 sheet(c,-58,-26,116,52,0,bright?'#ece2b8':'#b2c6ad',()=>{
 c.strokeStyle='#526956';c.lineWidth=1.3;c.strokeRect(4,4,108,44);
 for(let j=0;j<6;j++){c.beginPath();c.ellipse(58,26,17+j*1.6,10+j*.9,j*.25,0,Math.PI*2);c.stroke()}
 for(let i=0;i<9;i++){const a=6+i*2;c.beginPath();c.moveTo(a,39);c.lineTo(a+13,12);c.stroke();c.beginPath();c.moveTo(81+i*2,39);c.lineTo(91+i*2,12);c.stroke()}
 });c.restore();
}
function exchange(c,n,duration,img,motion){
 photo(c,img,n,motion);
 const pivot=Math.min(40,Math.round(duration*.46)),sell=n>=pivot;
 const k=ease((sell?n-pivot:n)/Math.min(26,pivot-5)),height=Math.sin(Math.PI*k);
 for(const [x,title] of [[22,'Khách hàng'],[279,'Ngân hàng']]){
 sheet(c,x,128,198,101,x===22?-.045:.035,'#443f33',()=>{
 c.fillStyle='#173834';c.fillRect(6,7,186,82);
 for(let j=0;j<3;j++)note(c,100+j*2,52-j*3,.98,-.05+j*.025,false);
 });text(c,title,x+99,270,29,'#fff7e3','center',206);
 }
 const t=sell?1-k:k;
 note(c,120+t*259,167-height*61,1.12+height*.38,(t-.5)*.19+height*.10,!sell);
 text(c,sell?'Ngân hàng bán ngoại tệ':'Ngân hàng mua ngoại tệ',250,326,37,sell?gold:blue,'center',465);
}
module.exports={spread,exchange};
