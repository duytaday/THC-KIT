import React from 'react';
import {Composition,registerRoot,useCurrentFrame} from 'remotion';
import './charts.js';
const {chart,scenes}=globalThis.financeCharts;
function Board({id}){const f=useCurrentFrame();return <div dangerouslySetInnerHTML={{__html:chart(id,f)}}/>}
function Root(){return <>{Object.entries(scenes).map(([id,[duration]])=><Composition key={id} id={id} component={Board} width={606} height={424} fps={30} durationInFrames={duration} defaultProps={{id}}/>)}</>}
registerRoot(Root);
