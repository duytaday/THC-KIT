import React from 'react';
import {AbsoluteFill,Composition,registerRoot,staticFile,useCurrentFrame,interpolate,Easing} from 'remotion';

const ice='#9ad7ff', mint='#9eeacc', gold='#f1c984', navy='#081e34';
const appear=(f:number,start:number,len=9)=>interpolate(f,[start,start+len],[0,1],{extrapolateLeft:'clamp',extrapolateRight:'clamp',easing:Easing.out(Easing.cubic)});
const fontStyle="@font-face{font-family:Display;src:url('"+staticFile('PlayfairDisplay-SemiboldItalic.ttf')+"')}@font-face{font-family:Inter;src:url('"+staticFile('Inter-ExtraBold.ttf')+"')}@font-face{font-family:Book;src:url('"+staticFile('Inter-Medium.ttf')+"')}";
function Icon({type,progress=1}:{type:string,progress?:number}){
 const shared={stroke:'currentColor',strokeWidth:2.6,fill:'none',strokeLinecap:'round' as const,strokeLinejoin:'round' as const};
 return <svg viewBox="0 0 80 60" width="100%" height="100%" {...shared}>
 {type==='cash' && <g><rect x="7" y="18" width="57" height="31" rx="4"/><path d="M16 11H70V40"/><ellipse cx="36" cy="33" rx="8" ry="10"/><path d="M14 33h6m32 0h5"/></g>}
 {type==='quant' && [0,1,2,3].map((i)=><g key={i} transform={'translate('+(13+i*16)+' '+(14-i*2+Math.sin(i)*7)+')'}><path d="M0 0v37"/><rect x="-4" y={7+i} width="8" height={9+progress*6} fill={i%2?navy:ice}/></g>)}
 {type==='math' && <g><path d="M29 12H12l12 17-12 17h17M38 38c7 0 8-19 15-19s6 12 15 12"/><path d="M38 46h30"/></g>}
 {type==='staff' && [0,1,2].map((i)=><g key={i} transform={'translate('+i*22+' '+(i===1?0:6)+')'}><circle cx="17" cy="17" r="7"/><path d="M5 42v-4q0-12 12-12t12 12v4"/></g>)}
 {type==='ops' && <g><path d="M8 19h27v14h15M47 19l7-6m-7 6 8 5"/><rect x="4" y="7" width="20" height="16" rx="3"/><rect x="48" y="6" width="24" height="19" rx="3"/><rect x="46" y="34" width="26" height="18" rx="3"/><circle cx={29+progress*13} cy="33" r="3" fill="currentColor"/></g>}
 {type==='risk' && <g><path d="M39 5l22 8v13q0 16-22 28-22-12-22-28V13z"/><path d="M29 28l7 7 14-16"/></g>}
 </svg>
}
function Identity(){
 const f=useCurrentFrame(), p=appear(f,11,18);
 return <AbsoluteFill style={{overflow:'hidden',background:'transparent',color:'white',fontFamily:'Inter'}}>
 <style>{fontStyle}</style>
 <AbsoluteFill style={{background:'linear-gradient(0deg,#071d34 0%,rgba(7,27,49,.94) 13%, transparent 39%)'}}/>
 <div style={{position:'absolute',left:54,bottom:13,opacity:p,transform:'translateY('+((1-p)*18)+'px)'}}>
 <div style={{color:ice,font:'56px Display',lineHeight:1.02}}>Dương</div><div style={{fontSize:26}}>CEO của QuanTechCap</div>
 <div style={{font:'21px Book',color:'#c8e4f5',marginTop:5,opacity:appear(f,23)}}>Quant Trading · Finance</div></div>
 {['cash','quant','math'].map((x,i)=><div key={x} style={{position:'absolute',left:486,top:29+i*78,width:64,height:60,padding:5,boxSizing:'border-box',background:navy,border:'1px solid #77aaca',borderRadius:12,color:[mint,ice,gold][i],opacity:appear(f,9+i*9),transform:'translateX('+((1-appear(f,9+i*9))*14)+'px)'}}><Icon type={x} progress={appear(f,15+i*9)}/></div>)}
 </AbsoluteFill>
}
const rows=[{id:'staff',label:'Nhân sự',detail:'Lương nhân viên',color:ice,at:87},{id:'ops',label:'Vận hành',detail:'Hệ thống và xử lý giao dịch',color:mint,at:107},{id:'risk',label:'Dự phòng rủi ro',detail:'Dự phòng tổn thất tín dụng',color:gold,at:130}];
function Expense({item,f}:{item:typeof rows[number],f:number}){
 const a=appear(f,item.at,6);
 return <div style={{height:102,display:'flex',alignItems:'center',gap:18,borderBottom:'1px solid #31506a',color:a>0?item.color:'#89a3b5'}}>
 <div style={{width:77,height:58,opacity:.4+a*.6,transform:'scale('+(.9+.1*a)+')'}}><Icon type={item.id} progress={a}/></div>
 <div><div style={{fontSize:32}}>{item.label}</div><div style={{font:'22px Book',color:'white',opacity:a}}>{item.detail}</div></div></div>
}
function Expenses(){
 const f=useCurrentFrame();
 return <AbsoluteFill style={{background:'radial-gradient(ellipse at 35% 20%,#123953,#071e34 72%)',color:'white',fontFamily:'Inter'}}><style>{fontStyle}</style>
 <div style={{position:'absolute',left:52,top:18,width:502}}><div style={{color:ice,font:'19px Book',letterSpacing:2}}>CHI PHÍ NGÂN HÀNG</div><div style={{font:'46px Display',marginBottom:5}}>Từ thu lãi đến lãi ròng</div>{rows.map(item=><Expense key={item.id} item={item} f={f}/>)}</div>
 <div style={{position:'absolute',top:436,left:180,width:247,height:221,overflow:'hidden',borderRadius:16,border:'2px solid #345774'}}></div></AbsoluteFill>
}
registerRoot(()=> <><Composition id="Identity" component={Identity} width={720} height={672} fps={30} durationInFrames={143}/><Composition id="Expenses" component={Expenses} width={720} height={672} fps={30} durationInFrames={166}/></>);


