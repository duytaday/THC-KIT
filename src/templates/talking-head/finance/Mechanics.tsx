import React,{useLayoutEffect,useRef} from 'react';
import {View,bounds} from '../model';
import {rateSpread,exchange} from './mechanics-v1.cjs';

export function Mechanics({clip,frame}:View){
 const ref=useRef<HTMLCanvasElement>(null);
 useLayoutEffect(()=>{
   const c=ref.current?.getContext('2d');if(!c)return;
   c.save();c.scale(2,2);
   if(clip.id==='fin-rate-spread'){
     rateSpread(c,frame,{rates:[clip.props.valueA??0,clip.props.valueB??0],reveal:[0,Math.floor(clip.duration*.32),Math.floor(clip.duration*.60)]});
   }else exchange(c,frame,{sellAt:Math.min(30,Math.floor(clip.duration*.35))});
   c.restore();
 },[clip,frame]);
 return <div style={bounds(clip.props.position)}><div style={{background:'#0c2339',borderRadius:20,borderTop:'4px solid '+clip.props.accent,overflow:'hidden',color:'white'}}>
 <div style={{fontSize:40,padding:'16px 22px',fontWeight:700}}>{clip.props.text}</div>
 <canvas ref={ref} width={1000} height={710} style={{display:'block',width:'100%'}}/></div></div>;
}
