import React from 'react';
import {View,bounds,surface} from '../model';
export function Callout({clip,frame}:View) {
 const p=clip.props,k=Math.min(1,frame/10), data=[[p.labelA,p.valueA],[p.labelB,p.valueB]] as const;
 return <div style={bounds(p.position)}><div style={{...surface,fontSize:48,maxWidth:710,lineHeight:1.18,opacity:k,transform:'translateY('+((1-k)*18)+'px)',borderLeft:'7px solid '+p.accent}}>
 {clip.id==='bullet'?p.text.split('\n').filter(Boolean).map((t,i)=><div key={i} style={{opacity:frame>=i*5?1:0,margin:'6px 0'}}><b style={{color:p.accent}}>{i+1}. </b>{t}</div>):<div style={{fontFamily:clip.id==='quote'?'Georgia,serif':undefined}}>{clip.id==='quote'?'“'+p.text+'”':p.text}</div>}
 {clip.id==='number'&&<b style={{color:p.accent,fontSize:80}}>{p.value} {p.unit}</b>}
 {clip.id==='bars'&&data.map(([label,value],i)=><div key={i} style={{fontSize:33,marginTop:14}}>{label} · {value} {p.unit}<div style={{height:12,background:'#344457',marginTop:6}}><div style={{height:'100%',background:p.accent,width:(100*(value??0)/Math.max(1,p.valueA??0,p.valueB??0)*k)+'%'}}/></div></div>)}
 </div></div>;
}
