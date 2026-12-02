import React from 'react';
import {AbsoluteFill, Composition, OffthreadVideo, registerRoot, staticFile, useCurrentFrame, interpolate, Easing} from 'remotion';

const sky = '#9bd6ff';
const ink = '#081f36';
const motion = (frame:number, start:number, length:number) =>
  interpolate(frame, [start,start+length], [0,1], {extrapolateLeft:'clamp',extrapolateRight:'clamp',easing:Easing.out(Easing.cubic)});
const fonts = "@font-face{font-family:Editorial;src:url('"+staticFile('PlayfairDisplay-SemiboldItalic.ttf')+"')}@font-face{font-family:Inter;src:url('"+staticFile('Inter-ExtraBold.ttf')+"')}";

function Portrait({start,position}:{start:number,position:string}){
  return <OffthreadVideo muted src={staticFile('presenter.mp4')} startFrom={start} style={{width:'100%',height:'100%',objectFit:'cover',objectPosition:position}}/>;
}
function Intro(){
  const frame=useCurrentFrame();
  const title=motion(frame,11,18);
  return <AbsoluteFill style={{background:ink,color:'white',fontFamily:'Inter',overflow:'hidden'}}>
    <style>{fonts}</style>
    <AbsoluteFill style={{transform:'scale('+(1+.035*motion(frame,0,140))+')'}}><Portrait start={0} position="center 48%"/></AbsoluteFill>
    <AbsoluteFill style={{background:'linear-gradient(0deg,#071d34 0%,rgba(7,29,52,.76) 11%,transparent 36%)'}}/>
    <div style={{position:'absolute',left:55,bottom:26,opacity:title,transform:'translateY('+((1-title)*18)+'px)'}}>
      <div style={{font:'64px Editorial',color:sky,lineHeight:1.04}}>Dương</div>
      <div style={{fontSize:20,letterSpacing:3}}>QUANTECHCAP</div>
      <div style={{width:160*motion(frame,20,22),height:2,background:sky,marginTop:9}}/>
    </div>
    <svg width="64" height="90" viewBox="0 0 64 90" style={{position:'absolute',right:168,top:26,opacity:motion(frame,25,14)}} aria-label="Tăng trưởng">
      <rect x="1" y="1" width="62" height="70" rx="13" fill={ink} stroke={sky}/>
      {[0,1,2].map((v)=>{const h=(12+v*9)*motion(frame,28+v*5,15);return <rect key={v} x={13+v*14} y={55-h} width="8" height={h} rx="2" fill={sky}/>})}
    </svg>
  </AbsoluteFill>
}
function Cta(){
  const frame=useCurrentFrame();
  const arrive=motion(frame,0,18), follow=frame>=240;
  const action=motion(frame,follow?240:208,12);
  return <AbsoluteFill style={{background:'radial-gradient(ellipse at 45% 35%,#13334f,#071c31 68%)',fontFamily:'Inter',color:'white',alignItems:'center',paddingRight:86,boxSizing:'border-box'}}>
    <style>{fonts}</style>
    <div style={{marginTop:24,textAlign:'center',opacity:arrive,fontSize:29}}>NGÂN HÀNG ĐẦU TƯ<div style={{font:'51px Editorial',color:sky}}>vào đâu?</div></div>
    <div style={{position:'absolute',top:161,left:123,width:381,height:381,overflow:'hidden',borderRadius:'50%',border:'3px solid '+sky,transform:'scale('+(.92+arrive*.08)+')',opacity:arrive}}>
      <Portrait start={1561} position="36% 47%"/>
    </div>
    {frame>=208 && <div style={{position:'absolute',top:553,textAlign:'center',opacity:action,transform:'translateY('+((1-action)*10)+'px)',fontSize:34,color:sky}}>{follow?'Theo dõi':'Bình luận'}<div style={{font:'22px Arial',marginTop:4,color:'white'}}>{follow?'để xem phần tiếp theo':'góc nhìn của bạn'}</div></div>}
  </AbsoluteFill>
}
registerRoot(()=> <><Composition id="Intro" width={720} height={672} fps={30} durationInFrames={143} component={Intro}/><Composition id="CTA" width={720} height={672} fps={30} durationInFrames={328} component={Cta}/></>);

