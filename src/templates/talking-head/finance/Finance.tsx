import React from 'react';
import {shapeCandlestick} from '@d3fc/d3fc-shape';
import paths from './paths.json';
import {validMarket,Candle} from './handpick';
import {View,bounds,surface} from '../model';

export function Finance({clip,frame}:View){
 const p=clip.props, id=clip.id.slice(4), phase=Math.min(1,(frame+1)/12);
 let candles:Candle[]=[];
 if(id==='candles'){try{const data=JSON.parse(p.series||'[]');if(validMarket({pair:p.text,source:p.sourceLabel||'',candles:data}))candles=data;}catch{/* Inspector may contain a partial edit. */}}
 const high=Math.max(...candles.map(c=>c[2])),low=Math.min(...candles.map(c=>c[3]));
 const y=(price:number)=>140-(price-low)*120/(high-low||1);
 const shape=shapeCandlestick().width(Math.min(25,320/(candles.length||1)));
 const icon=paths[id as keyof typeof paths];
 return <div style={bounds(p.position)}><div style={{...surface,opacity:phase,borderLeft:'6px solid '+p.accent}}>
 {icon&&<svg viewBox="0 0 24 24" width={115} height={115} fill="none" stroke={p.accent} strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" style={{transform:'translateX('+((1-phase)*(id==='arrows-exchange'?-24:8))+'px)'}}>{icon.map((d,i)=><path key={i} d={d}/>)}</svg>}
 <div style={{fontSize:57,fontWeight:720}}>{p.text}</div>
 {id==='candles'&&(candles.length?<><svg viewBox="0 0 440 160" width="100%">{candles.slice(0,Math.ceil(candles.length*phase)).map(([time,o,h,l,c],i)=><path key={time} fill={c>=o?p.accent:'#ffb773'} stroke={c>=o?p.accent:'#ffb773'} strokeWidth="2" d={shape([{date:20+i*398/(candles.length-1),open:y(o),close:y(c),high:y(h),low:y(l)}])}/>)}</svg><div style={{fontSize:28}}>{low} – {high} · {p.sourceLabel}</div></>:<div style={{fontSize:30}}>Chọn cặp tiền và nhập dữ liệu OHLC có nguồn.</div>)}
 </div></div>;
}
