'use strict';

const navy='#091b30', ice='#a4ddf6', cream='#f3eee2', gold='#f2c786';
function ease(frame,start,duration) {
  const t=Math.max(0,Math.min(1,(frame-start)/duration));
  return t*t*(3-2*t);
}
function title(c,words,x,y,size,color=cream,face='InterMedium') {
  c.font=size+'px '+face;c.textAlign='left';c.textBaseline='alphabetic';
  c.fillStyle=color;c.fillText(words,x,y,610);
}
function scrim(c,top,bottom) {
  const g=c.createLinearGradient(0,top,0,bottom);
  g.addColorStop(0,'rgba(9,27,48,0)');g.addColorStop(.65,'rgba(9,27,48,.93)');g.addColorStop(1,navy);
  c.fillStyle=g;c.fillRect(0,top,720,bottom-top);
}
function line(c,points,color,width) {
  c.beginPath();points.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y));
  c.strokeStyle=color;c.lineWidth=width;c.lineJoin='round';c.lineCap='round';c.stroke();
}
function draw(c,scene,f,assets,kit,camera,cues) {
  const p=scene.props;
  c.save();c.fillStyle=navy;c.fillRect(0,0,720,1280);
  if(scene.component==='intro'){
    const crop=kit.resolveCameraCrop(assets.presenter,camera,0,720/1012);
    c.drawImage(assets.presenter,...crop,0,180,720,1012);
    scrim(c,735,1192);
    const a=ease(f,2,13);
    c.save();c.globalAlpha=a;
    line(c,[[63,932],[63+70*a,932]],gold,3);
    title(c,p.name,63,987+(1-a)*10,31,ice,'InterBold');
    title(c,p.question,61,1080+(1-a)*18,63,cream,'Playfair');c.restore();
  }else if(scene.component==='broll'){
    const crop=kit.resolveCameraCrop(assets.broll,camera,0,720/760);
    c.drawImage(assets.broll,...crop,0,215,720,760);
    scrim(c,714,976);
    const a=ease(f,0,9);
    c.globalAlpha=a;line(c,[[62,950],[62+76*a,950]],gold,3);
    title(c,p.label,60,1031+(1-a)*12,55,cream,'Playfair');
  }else{
    const crop=kit.resolveCameraCrop(assets.presenter,camera,0,1);
    c.save();c.beginPath();c.arc(350,650,226,0,2*Math.PI);c.clip();
    c.drawImage(assets.presenter,...crop,124,424,452,452);c.restore();
    const q=require('./navy_assets/finance-v6-0.2.0/components/layout.cjs').createPainter(c);
    q.text(p.question[0],360,300,36,ice,'bold',610);
    q.text(p.question[1],360,375,65,cream,'italic',624);
    const comment=cues.find(e=>e.id.endsWith(':comment')).localFrame;
    const follow=cues.find(e=>e.id.endsWith(':follow')).localFrame;
    const actions=[['Bình luận',comment,54],['Theo dõi',follow,376]];
    for(const [name,onset,x] of actions){
      if(f<onset)continue;
      const a=ease(f,onset,9),y=939+(1-a)*12;
      c.save();c.globalAlpha=a;
      c.fillStyle='#15364d';c.beginPath();c.roundRect(x,y,290,99,18);c.fill();
      if(onset===comment){
        line(c,[[x+26,y+29],[x+64,y+29],[x+64,y+54],[x+46,y+54],[x+35,y+65],[x+35,y+54],[x+26,y+54],[x+26,y+29]],ice,3);
      }else{
        c.save();c.translate(x+47,y+48);c.rotate(.12*Math.sin((f-onset)*.48)*(1-ease(f,onset,22)));
        c.strokeStyle=gold;c.lineWidth=3;c.beginPath();c.moveTo(-17,11);c.quadraticCurveTo(-11,6,-11,-5);c.bezierCurveTo(-11,-26,11,-26,11,-5);c.quadraticCurveTo(11,6,17,11);c.closePath();c.stroke();
        line(c,[[-4,16],[4,16]],gold,3);c.restore();
      }
      title(c,name,x+85,y+63,37,cream,'InterBold');c.restore();
    }
  }
  c.restore();
}
module.exports={draw};
