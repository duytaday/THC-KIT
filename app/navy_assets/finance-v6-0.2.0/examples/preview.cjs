'use strict';
const fs=require('node:fs'),path=require('node:path');
const {createCanvas}=require('@napi-rs/canvas');
const kit=require('../index.cjs');kit.registerFonts();
// Deliberately synthetic fixture: not a photo, screenshot or financial evidence.
const goods=createCanvas(830,780),g=goods.getContext('2d');g.fillStyle='#193b55';g.fillRect(0,0,830,780);g.fillStyle='#89c8ff';for(let i=0;i<4;i++)g.fillRect(90+i*155,200,110,200);g.fillStyle='white';g.font='40px InterMedium';g.fillText('TÀI SẢN KIỂM THỬ',135,500);
const person=createCanvas(512,910),p=person.getContext('2d');p.fillStyle='#203b52';p.fillRect(0,0,512,910);p.fillStyle='#527899';p.beginPath();p.arc(256,330,115,0,7);p.fill();p.fillRect(100,470,312,440);
const headline=['TEMPLATE QTC NAVY','NỘI DUNG THEO TỪNG TẬP'];
const list=[
 {id:'intro',component:'intro',headline,durationFrames:143,props:{amountLabel:'80 triệu đồng',horizonLabel:'7 NĂM',endLabel:'7 NĂM SAU',name:'TÊN CREATOR',role:'CHỨC DANH',question:'Sức mua thay đổi thế nào?'}},
 {id:'inflation',component:'inflation',headline,durationFrames:600,props:{scenario:{principal:80,rate:.06,years:7}}},
 {id:'power',component:'purchasing_power',headline,durationFrames:154,props:{scenario:{principal:80,rate:.06,years:7}}},
 {id:'return',component:'real_return',headline,durationFrames:142,props:{}},
 {id:'cta',component:'cta',headline,durationFrames:328,props:{question:['BẠN CÓ CÂU HỎI NÀO?','Để lại bình luận nhé']}}
];
const frames=[100,560,143,125,300],sheet=createCanvas(5*288,532),s=sheet.getContext('2d');s.fillStyle='#07182e';s.fillRect(0,0,1440,532);
const root=path.join(__dirname,'../preview');fs.mkdirSync(root,{recursive:true});
for(let i=0;i<list.length;i++){const cv=createCanvas(720,1280);kit.drawScene(cv.getContext('2d'),list[i],frames[i],{goods,presenter:person});fs.writeFileSync(path.join(root,list[i].id+'.png'),cv.toBuffer('image/png'));s.drawImage(cv,i*288,20,288,512);s.fillStyle='white';s.font='14px InterMedium';s.fillText(list[i].component,i*288+8,15);}
fs.writeFileSync(path.join(root,'template-contact.png'),sheet.toBuffer('image/png'));
fs.writeFileSync(path.join(__dirname,'episode.example.json'),JSON.stringify({template:'thc-qtc-finance-v6@0.2.0',kind:'SYNTHETIC_DEVELOPMENT_EXAMPLE',fps:30,canvas:[720,1280],scenes:list},null,2));
fs.writeFileSync(path.join(root,'cue-example.json'),JSON.stringify(list.flatMap(kit.eventsFor),null,2));
console.log('Rendered five synthetic component previews. Not a finished talking-head video.');
