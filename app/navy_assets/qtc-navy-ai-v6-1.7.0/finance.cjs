'use strict';
const lib=require('../../../src/templates/talking-head/finance/paths.json');
const {Path2D}=require(require.resolve('@napi-rs/canvas',{paths:[require.resolve('../finance-v6-0.2.0/index.cjs')]}));
const {createRequire}=require('node:module');
const {shapeCandlestick}=createRequire(require.resolve('../../../src/templates/package.json'))('@d3fc/d3fc-shape');
const icons=Object.fromEntries(Object.entries(lib).map(([key,paths])=>[key,paths.map(d=>new Path2D(d))]));
function drawFinance(c,clip,n,{box,text,ice,gold,white,navy}){
 const p=clip.props, id=clip.id, k=1-(1-Math.min(1,(n+1)/14))**3;
 const icon=(key,x,y,size,color)=>{
   c.save();c.translate(x-size/2,y-size/2);c.scale(size/24,size/24);
   c.strokeStyle=color;c.lineWidth=1.7;c.lineCap='round';c.lineJoin='round';
   for(const path of icons[key])c.stroke(path);
   c.restore();
 };
 box(c,53,320,495,331,20,'#102c44');
 if(id==='fin-candles'){
   const bars=JSON.parse(p.series),low=Math.min(...bars.map(v=>v[3])),high=Math.max(...bars.map(v=>v[2]));
   const y=v=>527-(v-low)*155/(high-low||1);
   const shape=shapeCandlestick().context(c).width(Math.min(26,315/bars.length));
   for(const [i,[,o,h,l,close]] of bars.slice(0,Math.ceil(k*bars.length)).entries()){
     c.beginPath();shape([{date:86+422*i/(bars.length-1),open:y(o),high:y(h),low:y(l),close:y(close)}]);
     c.fillStyle=c.strokeStyle=close>=o?ice:gold;c.lineWidth=2;c.fill();c.stroke();
   }
   text(c,p.text+' · '+low+' – '+high,301,585,37,white,true,455);
   text(c,p.sourceLabel,301,627,24,ice,false,450);
 }else if(id==='bars'){
   const max=Math.max(p.valueA,p.valueB,1);
   for(const [i,lab,val] of [[0,p.labelA,p.valueA],[1,p.labelB,p.valueB]]){
     const y=406+i*123,col=i?gold:ice;
     text(c,lab,183,y,43,white,true,228);text(c,val+'%',462,y,59,col,true,147);
     box(c,82,y+18,437,22,10,'#243f55');if(val>0)box(c,82,y+18,Math.max(2,437*val/max*(i?k:1)),22,10,col);
   }
 }else if(id==='number'){
   text(c,p.text,300,419,44,white,true,450);text(c,p.value+p.unit,300,556,100,ice,true,435);
 }else if(id==='fin-arrows-exchange'){
   const labels=p.text.includes('/')?p.text.split('/'):['BÁN','MUA'];
   for(const [i,x] of [153,448].entries()){
     box(c,x-77,395,154,112,16,i?'#263d4b':'#183c58');icon('coins',x,434,52,i?gold:ice);text(c,labels[i],x,489,30,white,true,134);
   }
   icon('arrows-exchange',299,454,69*k+12,ice);text(c,p.text,301,594,51,white,true,451);
 }else if(id.startsWith('fin-')&&icons[id.slice(4)]){
   const color=id==='fin-shield'?gold:ice;
   icon(id.slice(4),300,455+(1-k)*14,138,color);
   text(c,p.text,301,597,52,white,true,450);
 }else throw Error('Unsupported native finance card '+id);
}
module.exports={drawFinance};
