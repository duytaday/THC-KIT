import React from 'react';
import {spring} from 'remotion';
import {View,bounds} from '../model';
export function Headline({clip,frame}:View) {
  const {text,accent,position}=clip.props;
  const words=text.split(/\s+/);
  return <div style={bounds(position)}><div style={{fontSize:72,fontWeight:840,lineHeight:1.08,color:'white',textShadow:'0 4px 12px #061322',borderLeft:'9px solid '+accent,paddingLeft:24,overflowWrap:'anywhere'}}>
    {words.map((word,i)=>{const k=spring({frame:Math.max(0,frame-(clip.id==='kinetic'?2*i:0)),fps:30,config:{damping:18}});
      return <React.Fragment key={i}><span style={{display:'inline-block',opacity:k,transform:'translateY('+((1-k)*24)+'px)',color:i===words.length-1?accent:undefined}}>{word}</span>{' '}</React.Fragment>})}
  </div></div>;
}
