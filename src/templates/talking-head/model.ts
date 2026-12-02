import catalog from './catalog.json';
export {catalog};
export type Fields = {text:string; accent:string; position:string; detail?:string; series?:string; sourceLabel?:string; assetId?:string; transitionFrames?:number; scale?:number; unit?:string; value?:number; labelA?:string; labelB?:string; valueA?:number; valueB?:number};
export type Word = {text:string; start:number; end:number};
export type Clip = {id:string; start:number; duration:number; props:Fields; words?:Word[]};
export type Plan = {source:string; frames:number; clips:Clip[]; poster?:string; images?:Record<string,string>};
export type View = {clip:Clip; frame:number; source:string; illustration?:string};
export const safe = {left:80,right:176,top:188,bottom:360};
export const surface = {background:'rgba(10,24,39,.92)',color:'#fff',borderRadius:26,padding:'25px 32px',overflowWrap:'anywhere'} as const;
export function bounds(position:string) {
  return {position:'absolute' as const,left:safe.left,right:safe.right,...(position==='top'?{top:safe.top}:position==='bottom'?{bottom:safe.bottom}:{top:'50%',transform:'translateY(-50%)'})};
}
