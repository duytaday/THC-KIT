import {catalog,Clip,Word} from './model';
export type Cue={text:string;start:number;end:number;words?:{text:string;start:number;end:number}[]};
const frame=(seconds:number)=>Math.round(seconds*30);
const time=(stamp:string)=>stamp.replace(',','.').split(':').reduce((n,x)=>n*60+Number(x),0);
export function readTranscript(raw:string):Cue[] {
 const s=raw.trim().replace(/^\uFEFF/,'');
 let cues:Cue[];
 if(s.startsWith('[')||s.startsWith('{')){
   const j=JSON.parse(s);cues=Array.isArray(j)?j:j.segments;
 } else {
   cues=s.split(/\r?\n\s*\r?\n/).filter(b=>b.includes('-->')).map(b=>{
     const lines=b.trim().split(/\r?\n/);const i=lines.findIndex(line=>line.includes('-->'));
     const [start,end]=lines[i].split(/\s*-->\s*/);return {start:time(start),end:time(end.trim().split(/\s/)[0]),text:lines.slice(i+1).join(' ')};
   });
 }
 if(!Array.isArray(cues)||!cues.length)throw Error('Cần SRT hoặc JSON có timestamp.');
 let previous=0;
 return cues.map(c=>{
   if(!Number.isFinite(c.start)||!Number.isFinite(c.end)||c.end<=c.start||c.start<previous||!c.text?.trim())throw Error('Kiểm tra thứ tự, chữ và mốc transcript.');
   previous=c.end;
   let last=c.start;
   const words=c.words?.map(w=>{
      const t=w.text??(w as any).word;
      if(!t?.trim()||!Number.isFinite(w.start)||!Number.isFinite(w.end)||w.start<last-.005||w.end<=w.start||w.end>c.end+.005)throw Error('Mốc từng từ ngoài câu.');
      last=w.end;return {text:t.trim(),start:w.start,end:w.end};
   });
   return {...c,words};
 });
}
export function autoMap(cues:Cue[],frames:number):Clip[] {
 const clips:Clip[]=[];
 function add(id:string,start:number,duration:number,text:string,words?:Word[]){
   const item=catalog.find(x=>x.id===id)!;
   duration=Math.min(duration,frames-start);
   if(duration>0)clips.push({id,start,duration,props:{...item.defaultProps,text},...(words?{words}: {})});
 }
 const spoken=cues.filter(c=>frame(c.start)<frames);
 if(!spoken.length)throw Error('Transcript nằm ngoài thời lượng bản quay.');
 add('headline',0,90,spoken[0].text.split(/\s+/).slice(0,12).join(' '));
 let next=135;
 for(const c of spoken){
   const start=frame(c.start),end=frame(c.end);
   const words=c.words?.length?c.words.map(w=>({text:w.text,start:frame(w.start)-start,end:frame(w.end)-start})):undefined;
   const limit=Math.min(end,frames)-start;
   const clipped=words?.map(w=>({...w,end:Math.min(limit,w.end)})).filter(w=>w.end>w.start);
   add('highlight',start,end-start,c.text,clipped?.length?clipped:undefined);
   while(next<end&&next<frames){
     const at=Math.max(start,next);
     if(at>=end)break;
     const num=c.text.match(/[-+]?\d+(?:[.,]\d+)?\s*(?:%|triệu|tỷ|năm|đồng)?/u);
     const phrase=(num?.[0]??c.text.match(/(?:quan trọng|lạm phát|đầu tư|sức mua|chi phí|doanh thu|kết quả|rủi ro)/iu)?.[0]??c.text.split(/\s+/).slice(0,7).join(' ')).trim();
     add('focus',at,Math.min(85,frames-at),phrase);
     next=at+135;
   }
 }
 return clips;
}
