import React from 'react';
import {spring} from 'remotion';
import {View,bounds,surface} from '../model';
import {Spectrum} from './Spectrum';
export function Badge({clip,frame,source}:View) {
 const {text,detail,accent,position}=clip.props;
 const slide=spring({frame:Math.max(0,frame-5),fps:30,config:{damping:14,mass:.7}});
 return <div style={bounds(position)}><div style={{...surface,display:'inline-block',maxWidth:'100%',boxSizing:'border-box',borderLeft:'8px solid '+accent,transform:'translateX('+((slide-1)*110)+'px)',opacity:slide,fontSize:48,fontWeight:700}}>
 {text}{detail&&<div style={{color:accent,fontSize:33}}>{detail}</div>}
 {clip.id==='wave'&&source&&<Spectrum audioSrc={source} offsetFrames={clip.start} barColor={accent} numberOfSamples={32} freqRangeStartIndex={0} waveLinesToDisplay={24} mirrorWave/>}
 </div></div>;
}
