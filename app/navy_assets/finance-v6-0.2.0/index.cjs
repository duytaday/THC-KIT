'use strict';
const path=require('node:path');
const {GlobalFonts}=require('@napi-rs/canvas');
const intro=require('./components/intro.cjs');
const inflation=require('./components/inflation.cjs');
const spatial=require('./components/spatial.cjs');
const realReturn=require('./components/real-return.cjs');
const layout=require('./components/layout.cjs');
const transitions=require('./components/transitions.cjs');
const finance=require('./components/finance-workflow.cjs');
const palette=Object.freeze({navy:'#07182e',ice:'#89c8ff',white:'#f5f7fb',muted:'#b4c4d8',line:'#355776',gold:'#efd18b'});
const catalog=Object.freeze({
 brand_intro:{range:[0,5],minimumFrames:120,events:[["identity",.45,"paper"],["specialty_one",1.25,"tick"],["specialty_two",1.6,"tick"],["specialty_three",1.95,"landing"]]},
 chart_demo:{range:[0,6],minimumFrames:150,events:[["chart_start",.6,"paper"],["chart_result",3.4,"landing"]]},
 explain:{range:[0,5],minimumFrames:120,events:[["step_one",.4,"paper"],["step_two",1.55,"tick"],["step_three",2.7,"landing"]]},
 intro:{range:[0,143/30],minimumFrames:90,events:[['cash_settle',.36,'paper'],['clock_start',1.53,'tick'],['question',2.72,'landing']]},
 cash:{range:[143/30,9.8],minimumFrames:90,events:[['cash_settle',5.77,'paper'],['lock',6.94,'lock']]},
 inflation:{range:[437/30,32],minimumFrames:300,events:[['price',16.1,'paper'],['future_price',19.84,'landing'],['wallet',24.47,'paper'],['shortfall',29.7,'lock']]},
 purchasing_power:{range:[34,1174/30],minimumFrames:90,events:[['power_result',37.06,'basket']]},
 real_return:{range:[1304/30,48.2],minimumFrames:120,events:[['receipt',44,'paper'],['inspection',45.48,'lock'],['result',46.39,'basket']]},
 fact:{range:[0,4.5],minimumFrames:120,events:[['source_card',.6,'paper']]},
 broll:{range:[0,5],minimumFrames:60,events:[]},
 cta:{range:[48.2,1774/30],minimumFrames:120,events:[['comment',55.12,'tick'],['follow',56.2,'doorbell']]}
});
function registerFonts(){
 for(const [file,name] of [['Inter-Medium.ttf','InterMedium'],['Inter-ExtraBold.ttf','InterBold'],['PlayfairDisplay-SemiboldItalic.ttf','Playfair']]){
  if(!GlobalFonts.registerFromPath(path.join(__dirname,'assets/fonts',file),name))throw Error('FONT_MISSING: '+file);
 }
}
function createModel(p={}){
 const {principal=100,rate=.04,years=10}=p;
 if(!Number.isFinite(principal)||principal<=0||!Number.isFinite(rate)||rate<=0||rate>.3||!Number.isInteger(years)||years<2||years>30)throw Error('UNSUPPORTED_SCENARIO: positive VND millions; rate (0,.3]; integer years2..30');
 const fmt=(v,d=0)=>v.toLocaleString('vi-VN',{maximumFractionDigits:d,useGrouping:false});
 const priceAtYear=n=>principal*(1+rate)**n,futurePrice=priceAtYear(years);
 if(!Number.isFinite(futurePrice)||futurePrice>1e7)throw Error('SCENARIO_OVERFLOW');
 const target=futurePrice/3,decade=10**Math.floor(Math.log10(target)),step=Math.ceil(target/decade)*decade,scaleMax=step*3;
 return Object.freeze({principal,rate,years,priceAtYear,futurePrice,shortfall:futurePrice-principal,power:100/(1+rate)**years,scaleMax,ticks:[0,step,step*2,scaleMax],rateLabel:fmt(rate*100,2)+'%',fmt});
}
function pointsFor(scene){
 if(!scene||typeof scene.id!=='string'||!scene.id.trim())throw Error('SCENE_ID_REQUIRED');
 const spec=catalog[scene.component];if(!spec)throw Error('UNKNOWN_COMPONENT');
 if(!Number.isInteger(scene.durationFrames)||scene.durationFrames<spec.minimumFrames)throw Error('DURATION_TOO_SHORT');
 const points=scene.timeMap||[[0,spec.range[0]],[scene.durationFrames,spec.range[1]]];
 if(!Array.isArray(points)||points.length<2)throw Error('INVALID_TIME_MAP');
 for(let i=0;i<points.length;i++){
  const p=points[i];if(!Array.isArray(p)||p.length!==2||!Number.isInteger(p[0])||!Number.isFinite(p[1])||(i&&(p[0]<=points[i-1][0]||p[1]<=points[i-1][1])))throw Error('INVALID_TIME_MAP');
 }
 if(points[0][0]!==0||points.at(-1)[0]!==scene.durationFrames||Math.abs(points[0][1]-spec.range[0])>1e-7||Math.abs(points.at(-1)[1]-spec.range[1])>1e-7)throw Error('INVALID_TIME_MAP_ENDPOINT');
 return points;
}
function interpolate(points,value,x,y){
 let i=points.findIndex(p=>p[x]>=value);if(i<0)i=points.length-1;if(i===0)return points[0][y];
 const a=points[i-1],b=points[i];return a[y]+(b[y]-a[y])*(value-a[x])/(b[x]-a[x]);
}
function eventsFor(scene){
 const points=pointsFor(scene);
 return catalog[scene.component].events.map(([id,referenceTime,sound])=>({id:scene.id+':'+id,localFrame:Math.round(interpolate(points,referenceTime,1,0)),sound,asset:'assets/sfx/'+sound+'.wav'}));
}
function resolveCameraCrop(image, camera={}, progress=0, aspect=1){
 if(!image||!image.width||!image.height)throw Error('CAMERA_MEDIA_REQUIRED');
 const from=camera.fromZoom??1,to=camera.toZoom??from,center=camera.center||[.5,.5];
 if(![from,to,...center].every(Number.isFinite)||from<1||to<1||from>1.15||to>1.15||center.length!==2||center.some(v=>v<0||v>1))throw Error('INVALID_CAMERA_PROFILE');
 const u=Math.max(0,Math.min(1,progress)),zoom=from+(to-from)*(1-(1-u)**3),w=Math.min(image.width,image.height*aspect)/zoom,h=w/aspect;
 return [Math.max(0,Math.min(image.width-w,image.width*center[0]-w/2)),Math.max(0,Math.min(image.height-h,image.height*center[1]-h/2)),w,h];
}
function cropImage(c,im,crop,rect,circle=false){
 if(!im)throw Error('MEDIA_MISSING');
 const [x,y,w,h]=rect;
 const source=crop||[0,0,im.width,im.height];
 if(source.length!==4||!source.every(Number.isFinite)||source[0]<0||source[1]<0||source[2]<=0||source[3]<=0||source[0]+source[2]>im.width+1||source[1]+source[3]>im.height+1)throw Error('INVALID_CROP');
 c.save();c.beginPath();if(circle)c.arc(x+w/2,y+h/2,w/2,0,Math.PI*2);else c.roundRect(x,y,w,h,22);c.clip();
 const scale=Math.max(w/source[2],h/source[3]),dw=source[2]*scale,dh=source[3]*scale;
 c.drawImage(im,...source,x+(w-dw)/2,y+(h-dh)/2,dw,dh);c.restore();
}
function factScene(c,t,p){
 if(p.classification!=='HISTORICAL'||!p.evidenceId||!p.source||!p.period||!p.comparator||!p.displayValue||!p.metric)throw Error('FACT_EVIDENCE_REQUIRED');
 const q=layout.createPainter(c),ease=1-(1-Math.max(0,Math.min(1,t/.45)))**3;
 c.save();c.globalAlpha= ease;c.translate(0,18*(1-ease));
 c.fillStyle='#2c2e27';c.beginPath();c.roundRect(77,250,546,54,16);c.fill();q.text('THAM CHIẾU THỰC TẾ',350,288,28,palette.gold,'bold',520);
 q.text(p.period,350,376,45,palette.white,'bold',570);c.fillStyle='#102d46';c.beginPath();c.roundRect(65,420,570,342,28);c.fill();
 q.text(p.metric,350,486,32,palette.muted,'bold',530);q.text(p.displayValue,350,633,114,palette.ice,'bold',520);q.text(p.comparator,350,706,34,palette.white,'medium',530);
 q.text(p.source,350,824,27,palette.muted,'medium',570);q.text(p.sourceDate||'',350,865,25,palette.muted,'medium',570);q.text(p.note||'Số liệu lịch sử',350,924,25,palette.gold,'medium',570);c.restore();
}
function drawScene(c,scene,localFrame,assets={}){
 const points=pointsFor(scene),p={...(scene.props||{})};
 if(!Number.isInteger(localFrame)||localFrame<0||localFrame>=scene.durationFrames)throw Error('FRAME_OUT_OF_RANGE');
 if(!Array.isArray(scene.headline)||scene.headline.length!==2||scene.headline.some(x=>typeof x!=='string'||!x.trim()))throw Error('HEADLINE_REQUIRED');
 const t=interpolate(points,localFrame,0,1);
 if(p.camera&&!p.crop)p.crop=resolveCameraCrop(assets.presenter,p.camera,localFrame/(scene.durationFrames-1),scene.component==='cta'?1:720/1012);
 if(p.presenterCamera&&!p.presenterCrop)p.presenterCrop=resolveCameraCrop(assets.presenter,p.presenterCamera,localFrame/(scene.durationFrames-1),1);
 c.save();
 try{
 c.fillStyle=palette.navy;c.fillRect(0,0,720,1280);
 const g=c.createRadialGradient(550,200,0,550,200,900);g.addColorStop(0,'rgba(45,104,163,.24)');g.addColorStop(1,'rgba(7,24,46,0)');c.fillStyle=g;c.fillRect(0,0,720,1280);
 const model=['cash','inflation','purchasing_power'].includes(scene.component)?createModel(p.scenario):null;
 switch(scene.component){
  case'brand_intro':cropImage(c,assets.presenter,p.crop,[0,180,720,1012]);finance.brandIntro(c,t,p);break;
  case'chart_demo':finance.chartDemo(c,t,p,assets);break;
  case'explain':finance.explain(c,t,p);break;
  case'intro':cropImage(c,assets.presenter,p.crop,[0,180,720,1012]);intro(t,{c,props:p});break;
  case'cash':if(!assets.usd)throw Error('USD_TEXTURE_REQUIRED');spatial.drawCash(t,{c,images:assets,model});break;
  case'inflation':inflation(t,{c,images:assets,model});break;
  case'purchasing_power':if(!assets.goods)throw Error('GOODS_REQUIRED');spatial.drawBaskets(t,{c,images:assets,model});break;
  case'real_return':realReturn(t,{c});break;
  case'fact':factScene(c,t,p);break;
  case'broll':cropImage(c,assets.broll,p.crop,[50,310,580,545]);layout.createPainter(c).text(p.label||'',350,930,42,palette.white,'bold',570);break;
  case'cta':cropImage(c,assets.presenter,p.crop,[124,424,452,452],true);layout.drawCTA(t,{c,start:48.2,question:p.question||['BẠN NGHĨ SAO?','Chia sẻ góc nhìn của bạn'],action:t<56.2?'BÌNH LUẬN':'THEO DÕI',actionStart:t<56.2?55.12:56.2});break;
 }
 if(scene.presenter===true&&['inflation','purchasing_power','fact','real_return','explain'].includes(scene.component)){
  cropImage(c,assets.presenter,p.presenterCrop,[242,980,216,216],true);c.beginPath();c.arc(350,1088,109.5,0,Math.PI*2);c.strokeStyle=palette.ice;c.lineWidth=2;c.stroke();
 }
 layout.drawHeader(c,{lines:scene.headline});
 }finally{c.restore();}
 return {component:scene.component,localFrame,referencePhase:t};
}
function drawTransition(c,previous,next,frame,totalFrames,kind='panel'){
 if(!['panel','focus'].includes(kind)||!Number.isInteger(totalFrames)||totalFrames<2||frame<0||frame>=totalFrames)throw Error('INVALID_TRANSITION');
 return transitions.compose(c,previous,next,frame/30,{at:totalFrames/60,duration:totalFrames/30,kind});
}
module.exports={registerFonts,createModel,resolveCameraCrop,drawScene,drawHeader:layout.drawHeader,drawTransition,eventsFor,catalog,palette};
