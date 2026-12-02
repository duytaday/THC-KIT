import React from 'react';
import {View,bounds} from '../model';
// Local token windows follow template-tiktok Page. Pop uses OpenChatCut's Bubble Pop treatment.
export function Words({clip,frame}:View) {
  const {text,accent,position}=clip.props;
  const tokens=text.trim().split(/\s+/);
  const words=clip.words ?? tokens.map((text,i)=>({text,start:i*clip.duration/tokens.length,end:(i+1)*clip.duration/tokens.length}));
  let active=words.findIndex(w=>w.start<=frame&&frame<w.end);
  const lastStarted=words.filter(w=>w.start<=frame).length-1;
  const page=Math.floor(Math.max(0,lastStarted)/4)*4;
  return <div style={{...bounds(position),textAlign:'center',color:'white',fontSize:63,fontWeight:850,lineHeight:1.3,textShadow:'0 3px 5px #090d15',WebkitTextStroke:'1px #101623',paintOrder:'stroke fill'}}>
    {words.slice(page,page+4).map((w,i)=>{const n=i+page,on=n===active;
      return <React.Fragment key={n}><span style={{display:'inline-block',maxWidth:'100%',overflowWrap:'anywhere',color:(on||clip.id==='karaoke'&&n<=lastStarted)?accent:undefined,transform:on&&clip.id==='pop'?'scale(1.13)':'none'}}>{w.text}</span>{' '}</React.Fragment>})}
  </div>;
}
