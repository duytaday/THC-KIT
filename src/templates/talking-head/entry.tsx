import React from 'react';
import {registerRoot,Composition,staticFile} from 'remotion';
import {Scene} from './Scene';
import {Plan} from './model';
const defaults:Plan={source:'',frames:150,clips:[]};
const Export=(props:Plan)=><Scene {...props} source={staticFile(props.source)} images={Object.fromEntries(Object.entries(props.images??{}).map(([k,v])=>[k,staticFile(v)]))}/>;
registerRoot(()=> <Composition id="TalkingHead" component={Export} width={1080} height={1920} fps={30} durationInFrames={150} defaultProps={defaults} calculateMetadata={({props})=>({durationInFrames:props.frames})}/>);
