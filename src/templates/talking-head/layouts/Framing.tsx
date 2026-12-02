import React from 'react';
import {AbsoluteFill,Img,OffthreadVideo,useCurrentFrame} from 'remotion';
import {View,safe} from '../model';
// A single continuous source clock is shared by normal, PiP, split and zoom shots.
export function PortraitSource({source,layout,illustration,poster}:{source:string;poster?:string;layout?:View['clip'];illustration?:string}) {
 const frame=useCurrentFrame(), id=layout?.id, p=layout?.props;
 const atTop=p?.position==='top', middle=p?.position==='middle';
 const local=frame-(layout?.start??0);
 const length=Math.max(0,p?.transitionFrames??9);
 const phase=length===0?1:Math.max(0,Math.min(1,local/length,((layout?.duration??0)-1-local)/length));
 const ramp=phase*phase*(3-2*phase);
 const mix=(a:number,b:number)=>a+(b-a)*ramp;
 let box:React.CSSProperties={inset:0};
 if(id==='pip')box={width:mix(1080,310),height:mix(1920,310),right:mix(0,safe.right),top:mix(0,atTop?safe.top:middle?805:1230),borderRadius:(50*ramp)+'%',border:(5*ramp)+'px solid '+p!.accent};
 if(id==='split')box={width:'100%',height:mix(100,51)+'%',top:mix(0,atTop?49:middle?24.5:0)+'%'};
 const videoStyle:React.CSSProperties={width:'100%',height:'100%',objectFit:'cover',objectPosition:'50% 40%',transform:id==='zoom'?'scale('+(1+ramp*((p?.scale??1.16)-1))+')':undefined,transformOrigin:'50% '+(atTop?'30%':middle?'50%':'70%')};
 return <AbsoluteFill style={{background:'#102538'}}>
 {illustration&&(id==='split'||id==='pip')&&<Img src={illustration} style={{width:'100%',height:'100%',objectFit:'contain'}}/>}
 {p&&p.text&&id!=='zoom'&&<div style={{position:'absolute',left:safe.left,right:safe.right,top:id==='pip'?(atTop?'55%':'22%'):atTop?'18%':middle?'12%':'64%',color:p.accent,fontSize:60,fontWeight:740,overflowWrap:'anywhere'}}>{p.text}</div>}
 <div style={{position:'absolute',overflow:'hidden',boxSizing:'border-box',...box}}>
 {source?<OffthreadVideo src={source} style={videoStyle}/>:poster?<Img src={poster} style={videoStyle}/>:<div style={{...videoStyle,background:"radial-gradient(ellipse at 50% 42%, #4c6673, #142536 55%)"}}/>}
 </div>
 {id==='zoom'&&p?.text&&<div style={{position:'absolute',left:safe.left,right:safe.right,top:atTop?safe.top:middle?890:1410,color:p.accent,opacity:ramp,fontSize:55,fontWeight:700,textShadow:'0 2px 8px black'}}>{p.text}</div>}</AbsoluteFill>;
}
