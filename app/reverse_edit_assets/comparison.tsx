import React from 'react';
import {AbsoluteFill, Composition, Easing, interpolate, registerRoot, useCurrentFrame} from 'remotion';

export type Payload = {
  title: string;
  left: {label: string; value: number};
  right: {label: string; value: number};
  unit: string;
  sourceLabel: string;
  revealFrame: number;
};

const tokens = {
  background: '#141719', surface: '#1e2327', border: '#344047',
  text: '#f3f2e9', muted: '#bbc3c7', accent: '#ffa159', neutral: '#83939a',
};

const edge = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'} as const;
const format = (n: number) => n.toLocaleString('vi-VN', {maximumFractionDigits: 2});

function Comparison({title, left, right, unit, sourceLabel, revealFrame}: Payload) {
  const frame = useCurrentFrame();
  const intro = interpolate(frame, [0, 8], [0, 1], {...edge, easing: Easing.out(Easing.cubic)});
  const reveal = interpolate(frame, [revealFrame, revealFrame+8], [0, 1], {...edge, easing: Easing.out(Easing.cubic)});
  const outro = interpolate(frame, [113, 119], [1, 0], edge);
  const max = Math.max(left.value, right.value);
  const barHeight = (value: number) => 410 * value / max;

  return (
    <AbsoluteFill style={{backgroundColor: tokens.background, color: tokens.text, fontFamily: 'Arial, sans-serif'}}>
      <div style={{position:'absolute',inset:0,backgroundImage:'radial-gradient(ellipse at 55% 15%, #242c2e 0%, transparent 59%)'}}/>
      <div style={{position:'absolute',left:94,right:116,top:196,bottom:472, opacity:outro*intro, transform:'translateY('+21*(1-intro)+'px)'}}>
        <div style={{height:7,width:78,background:tokens.accent}}/>
        <h1 data-qa="title" style={{fontSize:78,margin:'37px 0 38px',lineHeight:1.08,letterSpacing:'-0.04em',overflowWrap:'anywhere'}}>{title}</h1>
        <div style={{height:620,display:'flex',justifyContent:'space-evenly',alignItems:'end',border:'1px solid '+tokens.border,
                     borderRadius:28,background:tokens.surface,padding:'38px 46px',boxSizing:'border-box',gap:36}}>
          {[left,right].map((point,i) => {
            const progress = i===0 ? intro : reveal;
            return (
              <div key={i} style={{width:'50%',textAlign:'center',minWidth:0,color:i===0?tokens.text:tokens.accent}}>
                <div data-qa={'value-'+i} style={{height:80,fontSize:56,fontWeight:700,opacity:progress,whiteSpace:'nowrap'}}>{format(point.value)} <span style={{fontSize:34}}>{unit}</span></div>
                <div style={{height:barHeight(point.value)*progress,background:i===0?tokens.neutral:tokens.accent,
                  margin:'0 25px',borderRadius:'13px 13px 0 0'}}/>
                <div data-qa={'label-'+i} style={{fontSize:34,color:tokens.muted,borderTop:'1px solid '+tokens.border,paddingTop:22,height:94,
                  lineHeight:1.16,boxSizing:'border-box',overflowWrap:'anywhere',opacity:i===0?1:progress}}>{point.label}</div>
              </div>
            );
          })}
        </div>
        <div data-qa="source" style={{fontSize:32,color:tokens.muted,marginTop:28,lineHeight:1.27,overflowWrap:'anywhere'}}>{sourceLabel}</div>
      </div>
    </AbsoluteFill>
  );
}

const example: Payload = {
  title: 'So sánh minh họa', left: {label:'Mốc A', value:20},
  right:{label:'Mốc B', value:30}, unit:'đơn vị',
  sourceLabel:'Dữ liệu minh họa', revealFrame:52,
};

function Root() {
  return <Composition id="SourceComparison" component={Comparison} defaultProps={example} durationInFrames={120} fps={30} width={1080} height={1920}/>;
}
registerRoot(Root);


