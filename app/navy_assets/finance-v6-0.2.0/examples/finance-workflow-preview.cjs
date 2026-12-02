'use strict';
const fs=require('node:fs'),path=require('node:path'),{createCanvas}=require('@napi-rs/canvas'),kit=require('../index.cjs');kit.registerFonts();
const person=createCanvas(512,910),p=person.getContext('2d');p.fillStyle='#203b52';p.fillRect(0,0,512,910);p.fillStyle='#527899';p.beginPath();p.arc(256,330,115,0,7);p.fill();p.fillRect(100,470,312,440);
const illustration=createCanvas(700,500),g=illustration.getContext('2d');g.fillStyle='#193b55';g.fillRect(0,0,700,500);g.strokeStyle='#89c8ff';g.lineWidth=8;g.beginPath();g.moveTo(50,400);g.lineTo(220,200);g.lineTo(390,300);g.lineTo(640,100);g.stroke();
const headline=['TÀI CHÍNH CÙNG','DƯƠNG QUANTECHCAP'];
const scenes=[
 {id:'brand',component:'brand_intro',headline,durationFrames:150,props:{name:'DƯƠNG QUANTECHCAP',role:'CEO QUỸ QUANTECHCAP',specialties:['ĐẦU TƯ','QUANT TRADING','QUANT FINANCE'],camera:{fromZoom:1,toZoom:1.055,center:[.5,.4]}}},
 {id:'demo',component:'chart_demo',headline,durationFrames:180,props:{classification:'HYPOTHETICAL',title:'Biến động trong ví dụ',unit:'điểm',points:[{label:'Mốc 1',value:100},{label:'Mốc 2',value:115},{label:'Mốc 3',value:105},{label:'Mốc 4',value:125}],imageKeys:['illustration'],imageCaption:'Đồ họa ví dụ'}},
 {id:'broll',component:'broll',headline,durationFrames:90,props:{label:'Slot footage phù hợp với ý nói'}},
 {id:'explain',component:'explain',headline,durationFrames:150,props:{title:'Giải thích cách đọc ví dụ',steps:[{title:'1. Xác định dữ liệu',detail:'Đây là chuỗi điểm giả định'},{title:'2. Theo dõi biến động',detail:'Chuỗi có cả tăng và giảm'},{title:'3. Đọc đúng giới hạn',detail:'Không suy ra lợi nhuận tương lai'}]}},
 {id:'cta',component:'cta',headline,durationFrames:328,props:{question:['BẠN MUỐN HIỂU THÊM ĐIỀU GÌ?','Để lại câu hỏi của bạn'],camera:{fromZoom:1,toZoom:1.04,center:[.5,.4]}}}
];
const out=path.join(__dirname,'../preview'),sheet=createCanvas(1440,532),c=sheet.getContext('2d');c.fillStyle='#07182e';c.fillRect(0,0,1440,532);const frames=[120,150,60,130,300];
scenes.forEach((s,i)=>{const cv=createCanvas(720,1280);kit.drawScene(cv.getContext('2d'),s,frames[i],{presenter:person,illustration,broll:illustration});fs.writeFileSync(path.join(out,'workflow-'+s.id+'.png'),cv.toBuffer('image/png'));c.drawImage(cv,i*288,20,288,512);c.fillStyle='white';c.font='14px InterMedium';c.fillText(s.component,i*288+8,15);});
fs.writeFileSync(path.join(out,'finance-workflow-contact.png'),sheet.toBuffer('image/png'));fs.writeFileSync(path.join(__dirname,'finance-episode.example.json'),JSON.stringify({kind:'SYNTHETIC_PREVIEW_ONLY',template:'thc-qtc-finance-v6@0.2.0',scenes},null,2));console.log('Finance workflow previews rendered using synthetic inputs.');
