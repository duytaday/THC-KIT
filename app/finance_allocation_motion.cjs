'use strict';

const gold = '#f0c785';
const pale = '#f3efdf';
const dark = '#132f47';
const line = '#537591';

function progress(frame, start, duration) {
  return Math.min(1, Math.max(0, (frame - start) / duration));
}
function ease(n) { return n * n * (3 - 2 * n); }
function stroke(ctx, points, color, width = 3) {
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.beginPath();
  points.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
  ctx.stroke();
}
function dot(ctx, x, y, r, color) {
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fill();
}
function box(ctx, x, y, w, h, r, color) {
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, r);
  ctx.fill();
}
function text(ctx, value, x, y, size, color, face = 'InterMedium') {
  ctx.font = size + 'px ' + face;
  ctx.fillStyle = color;
  ctx.textAlign = 'center';
  ctx.fillText(value, x, y);
}
function note(ctx, x, y, scale, tilt) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(tilt);
  ctx.scale(scale, scale);
  box(ctx, -59, -31, 118, 62, 8, pale);
  ctx.strokeStyle = '#657c75';
  ctx.lineWidth = 1.6;
  ctx.strokeRect(-51,-24,102,48);
  dot(ctx, 0, 0, 18, '#426b64');
  text(ctx, '₫', 0, 8, 23, pale);
  for (const sign of [-1,1]) {
    for (let i=0;i<3;i++) stroke(ctx, [[sign*(33+i*4),-10],[sign*(29+i*4),10]], '#8b9e8e', 1.5);
  }
  ctx.restore();
}
const destinations = [
  ['deposit', 'Tiền gửi'], ['stock', 'Cổ phiếu'], ['bond', 'Trái phiếu'], ['property', 'Bất động sản']
];
function icon(ctx, key, x, y, color) {
  ctx.save();ctx.translate(x, y);
  const path = pts => stroke(ctx, pts, color, 3);
  if (key === 'deposit') {
    path([[-25,-8],[0,-24],[25,-8],[-25,-8]]);
    for (const p of [-14,0,14]) path([[p,-3],[p,14]]);
    path([[-23,19],[23,19]]);
  } else if (key === 'stock') {
    for (const [a,b,c,d] of [[-15,-4,17,0],[0,-17,8,-10],[15,-24,-2,-18]]) {
      path([[a,b],[a,c]]);box(ctx,a-4,d,8,11,2,color);
    }
  } else if (key === 'bond') {
    path([[-22,-20],[20,-20],[20,15],[-22,15],[-22,-20]]);
    path([[-15,-10],[12,-10]]);path([[-15,-2],[-2,-2]]);
    dot(ctx,8,8,6,color);path([[5,13],[3,21],[9,18],[14,21],[12,13]]);
  } else {
    path([[-26,-2],[0,-24],[26,-2]]);path([[-18,-5],[-18,20],[18,20],[18,-5]]);
    path([[-5,20],[-5,5],[5,5],[5,20]]);
  }
  ctx.restore();
}
function branch(ctx, x, reveal, color) {
  const point = t => [360+(x-360)*ease(t),506+165*t];
  const pts = [];
  for(let j=0;j<=24;j++) pts.push(point(reveal*j/24));
  stroke(ctx, pts, color, 3);
  if(reveal<1) dot(ctx,...point(reveal),6,gold);
}
module.exports = function drawAllocation(ctx, scene, frame, palette) {
  const cues = scene.props.allocationFrames;
  const {navy,ice,muted,white} = palette;
  const dispatch = ease(progress(frame,cues.allocate-10,23));
  const compare = ease(progress(frame,cues.return-7,17));
  ctx.save();
  ctx.beginPath();ctx.rect(0,215,720,759);ctx.clip();
  const bg = ctx.createRadialGradient(360,560,18,360,560,450);
  bg.addColorStop(0,'#13334e');bg.addColorStop(1,navy);
  ctx.fillStyle=bg;ctx.fillRect(0,215,720,759);
  ctx.lineJoin='round';ctx.lineCap='round';
  ctx.save();
  ctx.globalAlpha=1-compare;
  text(ctx,'Phân bổ vốn',360,320,51,white,'Playfair');
  // Three banknotes fan out and settle into the shared origin of the branches.
  for(let i=0;i<3;i++) {
    const settle=ease(progress(frame,4+i*18,49));
    const fan=(1-dispatch)*(1+.085*Math.sin(frame/26));
    const x=360+(i-1)*61*fan+(1-settle)*(i-1)*50;
    const y=480+(1-dispatch)*(87+(i===1?-13:8))-(1-settle)*60;
    note(ctx,x,y,1.03+.34*fan,(i-1)*.19*fan);
  }
  if(dispatch>0) {
    ctx.save();ctx.globalAlpha=dispatch*(1-compare);
    text(ctx,'Nguồn vốn',360,425,24,muted);
    ctx.restore();
  }
  for(let i=0;i<destinations.length;i++) {
    const [key,name]=destinations[i], x=108+i*168;
    const show=ease(progress(frame,cues[key],12));
    if(show===0) continue;
    branch(ctx,x,show,ice);
    ctx.save();ctx.globalAlpha*=show;ctx.translate(0,9*(1-show));
    dot(ctx,x,712,37,dark);icon(ctx,key,x,712,ice);
    text(ctx,name,x,795,25,white);
    ctx.restore();
  }
  ctx.restore();
  if(compare>0) {
    ctx.save();ctx.globalAlpha=compare;
    text(ctx,'Đặc điểm từng kênh',360,320,47,white,'Playfair');
    const columns=[[143,'Lợi nhuận',cues.return],[360,'Rủi ro',cues.risk],[577,'Thanh khoản',cues.liquidity]];
    columns.forEach(([cx,name,start],index)=>{
      const t=progress(frame,start,14);
      if(t===0) return;
      ctx.save();ctx.globalAlpha*=Math.min(1,t*2.4);
      const cy=560;
      dot(ctx,cx,cy,76,dark);
      if(index===0) {
        const points=[[-42,25],[-20,17],[-2,20],[21,-6],[43,-23]];
        const path=[[cx-42,cy+25]];
        const count=t*4;
        for(let k=0;k<4;k++) {
          const a=points[k],b=points[k+1],u=Math.max(0,Math.min(1,count-k));
          if (u>0) path.push([cx+a[0]+(b[0]-a[0])*u,cy+a[1]+(b[1]-a[1])*u]);
        }
        stroke(ctx,path,ice,4);dot(ctx,...path[path.length-1],5,gold);
      } else if(index===1) {
        const spread=29*ease(t);
        for(const sign of [-1,1]) stroke(ctx,[[cx-40,cy],[cx-6,cy],[cx+42,cy+sign*spread]],sign<0?ice:gold,4);
      } else {
        const u=ease(t);
        ctx.save();ctx.translate(cx-28*u,cy);ctx.scale(.64,.64);icon(ctx,'property',0,0,ice);ctx.restore();
        stroke(ctx,[[cx-7,cy],[cx+12,cy]],muted,2);
        dot(ctx,cx+31,cy,19*u,gold);
        if(u>.6) text(ctx,'₫',cx+31,cy+6,17,dark);
      }
      text(ctx,name,cx,704,27,white);
      ctx.restore();
    });
    ctx.restore();
  }
  ctx.restore();
};