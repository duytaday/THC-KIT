'use strict';
// Original projected-geometry illustration. Monetary numbers remain screen-space
// labels in VND. USD props are illustrative and never define the narrated balance.
const P={navy:'#07182e',ice:'#89c8ff',white:'#f5f7fb',muted:'#b4c4d8',line:'#355776',green:'#65d8b7'};
const clamp=x=>Math.max(0,Math.min(1,x)),ease=x=>1-(1-clamp(x))**3,mix=(a,b,u)=>a+(b-a)*u;
function painter(c){
 const font=(z,k)=>k==='italic'?`italic 600 ${z}px Playfair`:`${k==='bold'?800:500} ${z}px ${k==='bold'?'InterBold':'InterMedium'}`;
 return {
 text(s,x,y,z=28,col=P.white,k='medium',max=580,align='center'){s=String(s).normalize('NFC');c.font=font(z,k);let w=c.measureText(s).width;if(w>max)c.font=font(z*max/w,k);c.fillStyle=col;c.textAlign=align;c.textBaseline='alphabetic';c.fillText(s,x,y)},
 box(x,y,w,h,r,fill,stroke){c.beginPath();c.roundRect(x,y,w,h,r);if(fill){c.fillStyle=fill;c.fill()}if(stroke){c.strokeStyle=stroke;c.lineWidth=1.4;c.stroke()}},
 line(x,y,xx,yy,col=P.ice,width=2){c.beginPath();c.moveTo(x,y);c.lineTo(xx,yy);c.strokeStyle=col;c.lineWidth=width;c.lineCap='round';c.stroke()},
 alpha(a,fn){if(a<=0)return;c.save();c.globalAlpha*=clamp(a);fn();c.restore()}
 };
}
function projection({azimuth,elevation,cx=340,cy=646,scale=1.15,distance=1100}){
 const ca=Math.cos(azimuth),sa=Math.sin(azimuth),ce=Math.cos(elevation),se=Math.sin(elevation);
 return p=>{let [x,y,z]=p;const rx=ca*x-sa*z, depth=ce*(sa*x+ca*z)+se*y, ry=se*(sa*x+ca*z)-ce*y,k=distance/(distance-depth)*scale;return {x:cx+rx*k,y:cy+ry*k,depth};};
}
// Perspective-correct planar texture approximation. Each small world-space cell
// is projected separately; no flat screen-space dollar sticker is used.
function texturedTriangle(c,im,src,dst){
 const [s0,s1,s2]=src,[d0,d1,d2]=dst;
 const den=s0.x*(s1.y-s2.y)+s1.x*(s2.y-s0.y)+s2.x*(s0.y-s1.y);
 if(Math.abs(den)<1e-9)return;
 const coeff=k=>[(d0[k]*(s1.y-s2.y)+d1[k]*(s2.y-s0.y)+d2[k]*(s0.y-s1.y))/den,(d0[k]*(s2.x-s1.x)+d1[k]*(s0.x-s2.x)+d2[k]*(s1.x-s0.x))/den,(d0[k]*(s1.x*s2.y-s2.x*s1.y)+d1[k]*(s2.x*s0.y-s0.x*s2.y)+d2[k]*(s0.x*s1.y-s1.x*s0.y))/den];
 const [a,cc,e]=coeff('x'),[b,d,f]=coeff('y');
 // Tiny outward clip expansion hides subpixel seams without touching source art.
 const center={x:(d0.x+d1.x+d2.x)/3,y:(d0.y+d1.y+d2.y)/3};
 c.save();c.beginPath();dst.forEach((p,i)=>{const dx=p.x-center.x,dy=p.y-center.y,L=Math.hypot(dx,dy)||1;const x=p.x+dx/L*.24,y=p.y+dy/L*.24;i?c.lineTo(x,y):c.moveTo(x,y)});c.closePath();c.clip();c.transform(a,b,cc,d,e,f);c.drawImage(im,0,0);c.restore();
}
function drawTexturedQuad(c,im,quad,project){
 const nx=12,ny=5,world=(u,v)=>quad[0].map((a,k)=>a*(1-u)*(1-v)+quad[1][k]*u*(1-v)+quad[2][k]*u*v+quad[3][k]*(1-u)*v);
 c.save();c.beginPath();quad.map(project).forEach((p,i)=>i?c.lineTo(p.x,p.y):c.moveTo(p.x,p.y));c.closePath();c.clip();c.imageSmoothingEnabled=true;c.imageSmoothingQuality='high';
 for(let j=0;j<ny;j++)for(let i=0;i<nx;i++){
  const uv=[[i/nx,j/ny],[(i+1)/nx,j/ny],[(i+1)/nx,(j+1)/ny],[i/nx,(j+1)/ny]];
  const src=uv.map(([u,v])=>({x:u*im.width,y:v*im.height})),dst=uv.map(([u,v])=>project(world(u,v)));
  for(const ix of [[0,1,2],[0,2,3]])texturedTriangle(c,im,ix.map(k=>src[k]),ix.map(k=>dst[k]));
 }
 c.restore();
}
function drawWorld(c,project,faces,lines=[]){
 const polys=faces.map(f=>({...f,p:f.points.map(project)}));
 polys.sort((a,b)=>a.p.reduce((s,p)=>s+p.depth,0)/a.p.length-b.p.reduce((s,p)=>s+p.depth,0)/b.p.length);
 for(const f of polys){c.save();c.globalAlpha*=f.alpha??1;c.beginPath();f.p.forEach((p,i)=>i?c.lineTo(p.x,p.y):c.moveTo(p.x,p.y));c.closePath();if(typeof f.fill==='string'&&/^#[0-9a-f]{6}$/i.test(f.fill)){const xs=f.p.map(p=>p.x),ys=f.p.map(p=>p.y);let g=c.createLinearGradient(Math.min(...xs),Math.min(...ys),Math.max(...xs)+1,Math.max(...ys)+1);const tint=n=>'#'+[1,3,5].map(i=>Math.max(0,Math.min(255,parseInt(f.fill.slice(i,i+2),16)+n)).toString(16).padStart(2,'0')).join('');g.addColorStop(0,tint(9));g.addColorStop(.46,f.fill);g.addColorStop(1,tint(-7));c.fillStyle=g}else c.fillStyle=f.fill;c.fill();if(f.texture){drawTexturedQuad(c,f.texture,f.points,project);c.beginPath();f.p.forEach((p,i)=>i?c.lineTo(p.x,p.y):c.moveTo(p.x,p.y));c.closePath();let sheen=c.createLinearGradient(f.p[0].x,f.p[0].y,f.p[2].x,f.p[2].y);sheen.addColorStop(0,'rgba(224,245,255,.08)');sheen.addColorStop(.4,'rgba(0,0,0,0)');sheen.addColorStop(1,'rgba(0,18,30,.12)');c.fillStyle=sheen;c.fill()}if(f.stroke){c.strokeStyle=f.stroke;c.lineWidth=f.width||1;c.stroke()}c.restore()}
 for(const l of lines){const a=project(l.a),b=project(l.b);c.beginPath();c.moveTo(a.x,a.y);c.lineTo(b.x,b.y);c.lineWidth=l.width||1;c.strokeStyle=l.color||'#82aaa7';c.stroke()}
}
function cuboid(faces,x,y,z,w,h,d,colors,stroke=null){
 const x0=x-w/2,x1=x+w/2,y0=y,y1=y+h,z0=z-d/2,z1=z+d/2;
 faces.push({points:[[x0,y1,z0],[x1,y1,z0],[x1,y1,z1],[x0,y1,z1]],fill:colors[0],stroke});
 faces.push({points:[[x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1]],fill:colors[1],stroke});
 faces.push({points:[[x1,y0,z0],[x1,y0,z1],[x1,y1,z1],[x1,y1,z0]],fill:colors[2],stroke});
 faces.push({points:[[x0,y0,z0],[x0,y0,z1],[x0,y1,z1],[x0,y1,z0]],fill:colors[3]||colors[2],stroke});
 faces.push({points:[[x0,y0,z0],[x1,y0,z0],[x1,y1,z0],[x0,y1,z0]],fill:colors[3]||colors[1],stroke});
}
function noteBundle(faces,lines,x,z,y,w=155,d=64,h=26,texture){
 const first=faces.length;
 cuboid(faces,x,y,z,w,h,d,['#d8dfcf','#a1b3ad','#6d827d','#c1c9b8'],'#99aaa1');
 if(texture)faces[first].texture=texture;
 // The engraving belongs to the official front texture; paper edges below are
 // purely material detail and are never counted as a denomination total.
 for(let k=1;k<8;k++)lines.push({a:[x-w/2,y+k*h/8,z+d/2+.3],b:[x+w/2,y+k*h/8,z+d/2+.3],color:k%2?'#c7d0bd':'#8b9e95',width:.7});
 if(!texture){
  // Deterministic safe fallback for catalog previews without the asset loaded.
  const oy=y+h+1.2,ring=[];for(let i=0;i<36;i++){let a=i/36*Math.PI*2;ring.push([x+Math.cos(a)*27,oy,z+Math.sin(a)*17])}
  faces.push({points:ring,fill:'#afccc4',stroke:'#82aaa6',width:1});
 }
}
function clock(c,x,y,r,progress){const p=painter(c);c.save();c.shadowBlur=16;c.shadowColor='rgba(137,200,255,.18)';let g=c.createRadialGradient(x-r*.3,y-r*.35,2,x,y,r);g.addColorStop(0,'#244963');g.addColorStop(1,'#091d33');c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.fillStyle=g;c.fill();c.shadowBlur=0;c.strokeStyle='#7896ab';c.lineWidth=2;c.stroke();c.beginPath();c.arc(x,y,r-6,0,Math.PI*2);c.strokeStyle='#2f526c';c.lineWidth=1;c.stroke();for(let i=0;i<12;i++){let a=i/12*Math.PI*2-Math.PI/2;p.line(x+Math.cos(a)*(r-12),y+Math.sin(a)*(r-12),x+Math.cos(a)*(r-7),y+Math.sin(a)*(r-7),'#95b2c5',1.2)}let a=-Math.PI/2+progress*.9;p.line(x,y,x+Math.cos(a)*r*.6,y+Math.sin(a)*r*.6,P.ice,2);let b=.55+progress*.13;p.line(x,y,x+Math.cos(b)*r*.36,y+Math.sin(b)*r*.36,P.white,3);c.beginPath();c.arc(x,y,3.5,0,Math.PI*2);c.fillStyle=P.white;c.fill();c.restore();}
function lockGlyph(c,x,y,size,color=P.ice){const p=painter(c);p.box(x-size*.32,y,size*.64,size*.48,4,null,color);c.beginPath();c.moveTo(x-size*.2,y);c.lineTo(x-size*.2,y-size*.18);c.quadraticCurveTo(x,y-size*.53,x+size*.2,y-size*.18);c.lineTo(x+size*.2,y);c.strokeStyle=color;c.lineWidth=2;c.stroke();}
function smooth(x){x=clamp(x);return x*x*(3-2*x)}
function polygon(c,points,fill,stroke,width=1){c.beginPath();points.forEach((p,i)=>i?c.lineTo(p.x,p.y):c.moveTo(p.x,p.y));c.closePath();if(fill){c.fillStyle=fill;c.fill()}if(stroke){c.strokeStyle=stroke;c.lineWidth=width;c.stroke()}}
function lidGeometry(c,project,close){
 const angle=mix(.68,0,smooth(close)),back=-106,top=46;
 const frontZ=back+212*Math.cos(angle),frontY=top+212*Math.sin(angle);
 const q=[[-200,top,back],[200,top,back],[200,frontY,frontZ],[-200,frontY,frontZ]].map(project);
 polygon(c,q,'rgba(117,190,221,.045)','rgba(147,207,232,.66)',1.5);
 const inset=[[-190,top+.5,back+6],[190,top+.5,back+6],[190,frontY-5*Math.sin(angle),frontZ-5*Math.cos(angle)],[-190,frontY-5*Math.sin(angle),frontZ-5*Math.cos(angle)]].map(project);
 polygon(c,inset,null,'rgba(220,242,250,.19)',.7);
 // A single thin reflection establishes the glass plane while keeping bills legible.
 const q1=project([-126,top+212*.13*Math.sin(angle),back+212*.13*Math.cos(angle)]),q2=project([-37,top+212*.81*Math.sin(angle),back+212*.81*Math.cos(angle)]);
 const p=painter(c);p.line(q1.x,q1.y,q2.x,q2.y,'rgba(198,231,248,.13)',8);
 for(const x of [-155,155]){const h=project([x,top,back]);p.box(h.x-10,h.y-3,20,6,2,'#628ba5','#8fb6ce')}
}
function lockingGlyph(c,x,y,close){
 const p=painter(c),u=smooth(close),rise=mix(-9,0,u),glow=Math.sin(clamp(close)*Math.PI)*.25;
 c.save();c.shadowColor=`rgba(137,200,255,${.12+glow})`;c.shadowBlur=16*glow;
 p.box(x-12,y,24,21,5,'#173d55',P.ice);c.beginPath();c.moveTo(x-7,y);c.lineTo(x-7,y-8+rise);c.quadraticCurveTo(x,y-21+rise,x+7,y-8+rise);c.lineTo(x+7,y+rise);c.strokeStyle=P.ice;c.lineWidth=2;c.stroke();
 c.beginPath();c.arc(x,y+8,2,0,Math.PI*2);c.fillStyle=P.ice;c.fill();p.line(x,y+9,x,y+13,P.ice,1.6);c.restore();
}
function drawCash(t,{c,images={},model}){
 if(t<143/30||t>=9.8)return false;
 const p=painter(c),start=143/30,q=ease((t-start)/.26),cam=smooth((t-6.95)/.60),lid=clamp((t-6.14)/.54),locked=clamp((t-6.72)/.22);
 const project=projection({azimuth:mix(.42,-.10,cam),elevation:mix(.55,1.13,cam),cy:mix(668,682,cam),scale:mix(1.17,1.10,cam)});
 c.save();
 p.alpha(q,()=>{p.text('VÍ DỤ GIẢ ĐỊNH',340,278,25,P.muted,'bold');
  p.box(100,307,480,113,20,'#102b43',P.line);p.text('SỐ TIỀN BAN ĐẦU',340,341,24,P.muted,'medium');p.text(`${model.fmt(model.principal)} triệu đồng`,340,396,48,P.white,'bold',430);
 });
 // Cash is deposited, not value-counted. Three visible props never equal the VND ledger.
 c.save();c.translate(340,756);c.scale(1,.3);let sh=c.createRadialGradient(0,0,10,0,0,285);sh.addColorStop(0,'rgba(0,6,18,.8)');sh.addColorStop(1,'rgba(0,6,18,0)');c.fillStyle=sh;c.fillRect(-300,-300,600,600);c.restore();
 const faces=[];cuboid(faces,0,-14,0,426,16,235,['#143954','#0a1e34','#0d2940','#173750'],'#345e78');cuboid(faces,0,2,0,400,7,212,['#0b2034','#173a53','#112c43','#173a53'],'#2c4c64');
 // Thin case rails give the hinged lid an actual physical attachment.
 cuboid(faces,0,9,-106,400,37,6,['#31546b','#16364f','#102b43','#1a3c55'],'#557b94');
 for(const x of [-200,200]){cuboid(faces,x,40,0,6,6,212,['#31546b','#16364f','#102b43','#1a3c55'],'#557b94');for(const z of [-106,106])cuboid(faces,x,9,z,6,37,6,['#31546b','#16364f','#102b43','#1a3c55'],'#557b94')} 
 const entries=[{x:-104,z:-34,delay:4.91,shift:-48},{x:76,z:-40,delay:5.10,shift:52},{x:-15,z:56,delay:5.29,shift:16}];
 p.alpha(q,()=>{
  drawWorld(c,project,faces,[]);
  const settled=entries.map(a=>{const u=ease((t-a.delay)/.48);return {...a,x:a.x+a.shift*(1-u),z:a.z+80*(1-u),y:12+(1-u)*95,alpha:ease((t-a.delay)/.17)}}).sort((a,b)=>project([a.x,a.y,a.z]).depth-project([b.x,b.y,b.z]).depth);
  for(const b of settled)p.alpha(b.alpha,()=>{const bf=[],bl=[];noteBundle(bf,bl,b.x,b.z,b.y,155,155*433/1055,26,images.usd);drawWorld(c,project,bf,bl)});
  const front=[];cuboid(front,0,40,106,400,6,6,['#31546b','#16364f','#102b43','#1a3c55'],'#557b94');drawWorld(c,project,front,[]);lidGeometry(c,project,lid);
  const lock=project([0,40,116]);p.alpha(ease((t-6.58)/.18),()=>lockingGlyph(c,lock.x,lock.y,locked));
 });
 // Clock begins only after deposit/lock, so its motion communicates elapsed time.
 p.alpha(ease((t-6.85)/.24),()=>{clock(c,575,466,37,smooth((t-7.0)/1.45)*4.8)});
 if(t<7.82){p.alpha(ease((t-5.76)/.24),()=>{p.text('Đã cất giữ tiền mặt.',340,890,36,P.white,'bold');p.text('Số tiền được ghi nhận không đổi.',340,939,25,P.muted)})}
 else p.alpha(ease((t-7.82)/.25),()=>{p.box(84,840,512,56,18,'#102b43',P.line);p.text('Không gửi ngân hàng',340,878,27,P.white,'bold',470);p.text('Không sinh lãi.',340,942,36,P.ice,'bold')});
 c.restore();return true;
}
const fmt=(value,digits=1)=>value.toFixed(digits).replace('.',',');
function drawBaskets(t,{c,images,model}){
 if(t<34||t>=1174/30)return false;
 const im=images.goods;if(!im)return false;
 const p=painter(c),q=ease((t-34)/.24),reveal=smooth((t-37.06)/.46),cost=mix(model.principal,model.futurePrice,reveal),power=model.principal/cost*100;
 c.save();c.globalAlpha*=q;
 // The hypothetical scenario label persists whenever any monetary metric is shown.
 p.text(`TRONG VÍ DỤ ${model.rateLabel}/NĂM`,340,278,25,P.muted,'bold');
 p.text(`${model.fmt(model.principal)} triệu vẫn còn`,340,350,43,P.white,'bold',560);
 p.text(`Giả định sau ${model.years} năm`,340,393,25,P.muted);
 // One genuine source photo stays unchanged; no fabricated before/after item counts.
 p.box(50,425,580,202,18,'#102b43',P.line);
 c.save();c.beginPath();c.roundRect(50,425,205,202,18);c.clip();const k=Math.max(205/im.width,202/im.height),w=im.width*k,h=im.height*k;c.drawImage(im,50+(205-w)/2,425+(202-h)/2,w,h);c.restore();
 p.text('Chi phí giả định',442,465,25,P.muted,'medium',325);
 p.text((reveal===0?model.fmt(model.principal):fmt(cost,2))+' triệu',442,530,41,P.white,'bold',330);
 p.text(t<37.06?'Ban đầu':`Sau ${model.years} năm`,442,581,25,P.ice,'bold',320);
 // Both values share an identical zero-to-100% axis. The full gray track is the
 // initial purchasing power; the ice fill is the same cash divided by price level.
 p.box(50,656,580,290,20,'#0d263f',P.line);
 p.text('Sức mua so với ban đầu',340,696,26,P.muted,'medium',530);
 p.text(reveal===0?'100%':'≈ '+fmt(power)+'%',340,785,72,P.ice,'bold',520);
 const bx=80,by=813,bw=520,bh=22;p.box(bx,by,bw,bh,9,'#2c4257');p.box(bx,by,bw*power/100,bh,9,P.ice);
 p.line(bx,841,bx,851,P.line,1.5);p.line(bx+bw,841,bx+bw,851,P.line,1.5);
 p.text('0%',bx,879,24,P.muted,'medium',80,'left');p.text('100%',bx+bw,879,24,P.muted,'medium',100,'right');
 p.text(reveal>=.999?`100% ÷ ${model.fmt(1+model.rate,3)}^${model.years} ≈ ${fmt(model.power)}%`:'Ban đầu = 100% sức mua',340,926,25,P.muted,'medium',520);
 c.restore();return true;
}
module.exports={drawCash,drawBaskets,projection,drawWorld,drawTexturedQuad};
