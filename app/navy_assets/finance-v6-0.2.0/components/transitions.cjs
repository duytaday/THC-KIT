'use strict';
const clamp=v=>Math.min(1,Math.max(0,v));
const smooth=q=>q*q*q*(q*(q*6-15)+10);

function compose(c,previous,next,t,e){
 const u=clamp((t-(e.at-e.duration/2))/e.duration),q=smooth(u);
 c.save();c.beginPath();c.rect(0,215,720,1065);c.clip();
 c.fillStyle='#07182e';c.fillRect(0,215,720,1065);
 if(e.kind==='panel'){
  // Outgoing plane drifts only 12px; incoming reveal has an eased 18px settle.
  // No full-frame white flash, random zoom spin, or translucent doubled text.
  c.drawImage(previous,-12*q,0,720,1280);
  const edge=800-900*q,slant=60;
  c.save();c.beginPath();c.moveTo(edge+slant,215);c.lineTo(760,215);c.lineTo(760,1280);c.lineTo(edge-slant,1280);c.closePath();c.clip();
  c.drawImage(next,18*(1-q),0,720,1280);c.restore();
  if(q>.03&&q<.97){
   c.save();c.globalAlpha=.22*Math.sin(Math.PI*q);c.strokeStyle='#89c8ff';c.lineWidth=1.5;
   c.beginPath();c.moveTo(edge+slant,215);c.lineTo(edge-slant,1280);c.stroke();c.restore();
  }
 }else{
  // A single visible scene at every frame prevents doubled presenter faces/titles.
  // Switch at the softest point, then settle to a sharp incoming composition.
  const pulse=Math.sin(Math.PI*u)**2,z=1+.018*pulse,source=t<e.at?previous:next;
  c.save();c.globalAlpha=1-.12*pulse;c.filter=`blur(${(8*pulse).toFixed(3)}px)`;
  c.translate(350,650);c.scale(z,z);c.drawImage(source,-350,-650);c.restore();
 }
 c.restore();return {progress:q,kind:e.kind};
}
module.exports={compose};
