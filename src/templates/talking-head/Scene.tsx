import React from 'react';
import {AbsoluteFill,Sequence,useCurrentFrame} from 'remotion';
import {catalog,Plan,Clip} from './model';
import {Headline} from './hooks/Headline';
import {Mechanics} from './finance/Mechanics';
import {Finance} from './finance/Finance';
import {Words} from './captions/Words';
import {Badge} from './badges/Badge';
import {Callout} from './callouts/Callout';
import {PortraitSource} from './layouts/Framing';
const groups=new Map(catalog.map(item=>[item.id,item.group]));
export function Scene(plan:Plan) {
 const frame=useCurrentFrame();
 const visible=(clip:Clip)=>frame>=clip.start&&frame<clip.start+clip.duration;
 const layout=plan.clips.filter(c=>groups.get(c.id)==='layouts'&&visible(c)).at(-1);
 return <AbsoluteFill style={{fontFamily:'Arial,sans-serif',overflow:'hidden'}}>
 <PortraitSource source={plan.source} poster={plan.poster} layout={layout} illustration={plan.images?.[layout?.props.assetId??'']}/>
 {plan.clips.map((clip,i)=>{const group=groups.get(clip.id);
 const Component=group==='hooks'?Headline:group==='captions'?Words:group==='badges'?Badge:group==='callouts'?(clip.id==='fin-rate-spread'||clip.id==='fin-dealer-flow'?Mechanics:clip.id.startsWith('fin-')?Finance:Callout):null;
 return Component&&<Sequence key={i} from={clip.start} durationInFrames={clip.duration}><Component clip={clip} frame={frame-clip.start} source={plan.source}/></Sequence>})}</AbsoluteFill>;
}
