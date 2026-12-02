'use strict';
const path=require('node:path');
const app=path.resolve(__dirname,'../..');
const root=path.join(app,'navy_assets/finance-v6-0.2.0');
const kit=require(root);
const painter=require(path.join(root,'components/layout.cjs')).createPainter;
const original=kit.drawScene;
kit.drawScene=function(c,scene,n,assets){
  original(c,scene,n,assets);
  if(!scene.props.plate) return;
  const p=painter(c), k=kit.palette;
  const ease=x=>1-Math.pow(1-Math.min(1,Math.max(0,x)),3);
  const box=(x,y,w,h,color,r=14)=>{c.fillStyle=color;c.beginPath();c.roundRect(x,y,w,h,r);c.fill()};
  c.save();
  c.fillStyle=k.navy;c.fillRect(0,215,720,749);
  const fade=c.createRadialGradient(350,400,10,350,505,460);
  fade.addColorStop(0,'#133551');fade.addColorStop(1,k.navy);c.fillStyle=fade;c.fillRect(0,215,720,749);
  if(scene.props.plate==='receipt'){
    const m=kit.createModel(scene.props.scenario);
    const value=Math.round(m.principal*m.power/100),fmt=x=>x.toLocaleString('vi-VN');
    p.text('CÙNG SỐ TIỀN SAU '+m.years+' NĂM',350,300,30,k.muted,'bold');
    p.text('Sức mua còn lại',350,387,55,k.white,'italic');
    box(75,435,550,440,'#102b43',22);
    p.text('SỐ DƯ DANH NGHĨA',350,494,25,k.muted,'bold');
    const nominal=m.principal>=1000 ? fmt(m.principal/1000)+' tỷ đồng' : fmt(m.principal)+' triệu đồng';
    p.text(nominal,350,561,48,k.white,'bold');
    box(120,591,460,16,'#344c62',8);box(120,591,460,16,k.white,8);
    p.text('QUY VỀ GIÁ HÔM NAY',350,678,25,k.muted,'bold');
    const reveal=ease(n/16);c.save();c.globalAlpha=reveal;
    p.text('≈ '+fmt(value)+' triệu đồng',350,749+12*(1-reveal),57,k.ice,'bold');
    c.restore();box(120,783,460,16,'#344c62',8);box(120,783,Math.max(2,460*reveal*m.power/100),16,k.ice,4);
    p.text('Lạm phát giả định '+m.rateLabel+'/năm',350,919,27,k.muted);
  }else{
    p.text('QUẢN LÝ TÀI SẢN',350,291,27,k.muted,'bold');
    p.text('Bảo vệ sức mua',350,381,57,k.white,'italic');
    const x=350,y=607;
    c.strokeStyle=k.ice;c.lineWidth=6;c.lineJoin='round';
    const progress=ease(n/22);c.save();c.translate(x,y);c.scale(.90+.10*progress,.90+.10*progress);
    c.beginPath();c.moveTo(0,-120);c.quadraticCurveTo(63,-90,105,-87);c.lineTo(101,-3);
    c.quadraticCurveTo(95,70,0,132);c.quadraticCurveTo(-95,70,-101,-3);c.lineTo(-105,-87);c.quadraticCurveTo(-63,-90,0,-120);c.closePath();c.fillStyle='#143b56';c.fill();c.stroke();
    p.text('₫',0,46,107,k.white,'bold');c.restore();
    c.save();c.globalAlpha=ease((n-20)/18);p.text('Giữ giá trị theo thời gian',350,840,36,k.ice,'bold');c.restore();
  }
  c.restore();
};
require(path.join(app,'finance_v6_bridge.cjs'));