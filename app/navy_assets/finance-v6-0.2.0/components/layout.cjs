'use strict';
const path=require('path');
const {GlobalFonts,createCanvas}=require('@napi-rs/canvas');

const P={navy:'#07182e',white:'#f5f7fb',ice:'#89c8ff',muted:'#b4c4d8',line:'#355776',green:'#39ff88'};
function registerFonts(dir=path.join(__dirname,'../assets/fonts')){for(const [file,name]of [['Inter-Medium.ttf','InterMedium'],['Inter-ExtraBold.ttf','InterBold'],['PlayfairDisplay-SemiboldItalic.ttf','Playfair']])if(!GlobalFonts.registerFromPath(path.join(dir,file),name))throw Error('Missing font '+file)}
const clamp=x=>Math.max(0,Math.min(1,x)),ease=x=>1-(1-clamp(x))**3;
function createPainter(c,{palette=P}={}){const p=palette;return {
 text(s,x,y,size=32,color=p.white,kind='medium',max=630){c.font=kind==='italic'?`italic 600 ${size}px Playfair`:`${kind==='bold'?800:500} ${size}px ${kind==='bold'?'InterBold':'InterMedium'}`;const width=c.measureText(s).width;if(width>max)c.font=c.font.replace(size+'px',(size*max/width)+'px');c.textAlign='center';c.textBaseline='alphabetic';c.fillStyle=color;c.fillText(s.normalize('NFC'),x,y)},
 line(x,y,xx,yy,color=p.ice,w=2){c.beginPath();c.moveTo(x,y);c.lineTo(xx,yy);c.strokeStyle=color;c.lineWidth=w;c.lineCap='round';c.stroke()},
 scrim(top=650){let g=c.createLinearGradient(0,top,0,1280);g.addColorStop(0,'rgba(7,24,46,0)');g.addColorStop(.5,'rgba(7,24,46,.82)');g.addColorStop(1,p.navy);c.fillStyle=g;c.fillRect(0,top,720,1280-top)}
}}
function drawHeader(c,{lines=['HEADLINE','YOUR QUESTION?']}={}){let q=createPainter(c);c.fillStyle=P.navy;c.fillRect(0,0,720,215);q.text(lines[0],350,125,37,P.white,'bold',590);q.text(lines[1],350,180,42,P.ice,'bold',590);q.line(50,211,650,211,P.line,1.5)}
function drawBrollOverlay(t,{c,title,kicker='',caption='',actionStart=0}){let q=createPainter(c);q.scrim(620);let p=ease((t-actionStart)/.38);c.save();c.globalAlpha*=p;c.translate(0,(1-p)*18);q.text(kicker,350,810,27,P.white,'bold',590);q.text(title,350,900,94,P.ice,'italic',590);q.line(215,937,485,937);if(caption)q.text(caption,350,978,27,P.muted,'medium',590);c.restore()}
function arc(c,label,cx,cy,r,size){c.save();c.font=`800 ${size}px InterBold`;c.textAlign='center';c.fillStyle=P.white;let chars=[...label],ww=chars.map(x=>c.measureText(x).width),sum=ww.reduce((a,b)=>a+b,0),pos=0;for(let i=0;i<chars.length;i++){let a=Math.PI/2-(pos+ww[i]/2-sum/2)/r;c.save();c.translate(cx+r*Math.cos(a),cy+r*Math.sin(a));c.rotate(a-Math.PI/2);c.fillText(chars[i],0,0);c.restore();pos+=ww[i]}c.restore()}
function drawCTA(t,{c,start=0,question=['YOUR QUESTION','to the audience?'],action='BÌNH LUẬN',actionStart=start+2}){let q=createPainter(c);q.text(question[0],350,298,39,P.white,'bold',590);q.text(question[1],350,365,67,P.ice,'italic',590);if(t>=actionStart){arc(c,action,350,650,265,36);q.text(action==='THEO DÕI'?'để xem phần tiếp theo':'góc nhìn của bạn',350,974,28,P.muted);if(action==='THEO DÕI'){let age=t-actionStart;c.save();c.translate(102,826);c.rotate(.12*Math.sin(age*18)*Math.exp(-age*3));c.beginPath();c.moveTo(-15,16);c.quadraticCurveTo(-10,0,-10,-10);c.bezierCurveTo(-10,-29,10,-29,10,-10);c.quadraticCurveTo(10,0,15,16);c.closePath();c.strokeStyle=P.ice;c.lineWidth=3;c.stroke();q.line(-3,22,3,22);c.restore()}}}
function drawPresenterPopout(c,{source,matte,sourceWidth=512,sourceHeight=910,crop=[0,135,512,683],position=[157,680]}){
 if(!source||!matte||matte.length!==sourceWidth*sourceHeight)throw Error('Pop-out requires a matching grayscale matte for this source frame');
 const v=createCanvas(405,540),q=v.getContext('2d');q.drawImage(source,...crop,0,0,405,540);const im=q.getImageData(0,0,405,540);
 for(let y=0;y<540;y++)for(let x=0;x<405;x++){let a=255;if(y<180){let sx=Math.min(sourceWidth-1,Math.max(0,Math.floor(crop[0]+x*crop[2]/405))),sy=Math.min(sourceHeight-1,Math.max(0,Math.floor(crop[1]+y*crop[3]/540)));a=matte[sy*sourceWidth+sx]}else{let dx=Math.max(27-x,x-378,0),dy=Math.max(207-y,y-500,0);if(y>=527||(dx>0&&dy>0&&dx*dx+dy*dy>729))a=0}im.data[(y*405+x)*4+3]=a}
 q.putImageData(im,0,0);c.save();c.beginPath();c.roundRect(position[0]-2,position[1]+178,409,351,29);c.fillStyle='#15314d';c.fill();c.strokeStyle=P.line;c.lineWidth=1.5;c.stroke();c.drawImage(v,...position);c.restore();
}
function drawPresenterCircle(c,{source,crop,center=[350,650],radius=226}){if(!source||!crop)throw Error('Circle requires source image and explicit crop');c.save();c.beginPath();c.arc(...center,radius,0,Math.PI*2);c.clip();c.drawImage(source,...crop,center[0]-radius,center[1]-radius,radius*2,radius*2);c.restore();c.beginPath();c.arc(...center,radius+3,0,Math.PI*2);c.strokeStyle=P.ice;c.lineWidth=2;c.stroke()}
module.exports={registerFonts,createPainter,drawHeader,drawBrollOverlay,drawCTA,drawPresenterPopout,drawPresenterCircle,palette:P};
