import {catalog, Clip, Fields} from '../model';
import type {Cue} from '../map';

export type Candle = [number, number, number, number, number]; // time, open, high, low, close
export type MarketData = {pair:string; source:string; candles:Candle[]};
export function validMarket(m:MarketData|undefined) {
 return !!m && /^[A-Z]{3}\/[A-Z]{3}$/.test(m.pair) && m.pair.slice(0,3)!==m.pair.slice(4) && typeof m.source==='string' && !!m.source.trim() && m.source.length<=140 && Array.isArray(m.candles) &&
   m.candles.length>=2 && m.candles.length<=32 && JSON.stringify(m.candles).length<=2000 && m.candles.every((b,i)=>Array.isArray(b)&&b.length===5&&b.every(Number.isFinite)&&
     b[3]>0 && b[3]<=Math.min(b[1],b[4]) && b[2]>=Math.max(b[1],b[4]) && (!i||b[0]>m.candles[i-1][0]));
}
const vocabulary: [string,string][] = [
 ['ngoại hối|ngoại tệ|tỷ giá|forex|foreign exchange','arrows-exchange'],['thanh toán thẻ|thanh toán như thẻ|thẻ tín dụng|credit card','credit-card'],
 ['dự phòng rủi ro|dự phòng|rủi ro tín dụng','shield'],['nhân sự|nhân viên','users'],['chi phí|vận hành','receipt'],
 ['lãi suất','percentage'],['thu nhập lãi|thu lãi','coins'],['hoạt động cho vay|ngân hàng|cho vay','building-bank'],['đầu tư|investment','chart-line']
];
const norm=(s:string)=>s.toLowerCase().normalize('NFC').replace(/^[“"‘(]+|[,;:.!?”"’)]+$/gu,'');
const rules=vocabulary.flatMap(([terms,icon])=>terms.split('|').map(term=>({words:term.split(' '),icon})));
const items=new Map(catalog.map(c=>[c.id,c]));
export function handpick(cues:Cue[],frames:number):Clip[] {
 const tokens=cues.flatMap((c,ci)=>{
   const parts=c.text.trim().split(/\s+/);
   const words=c.words?.length?c.words:parts.map((text,i)=>({text,start:c.start+(c.end-c.start)*i/parts.length}));
   return words.map(w=>({text:norm(w.text),at:w.start,ci}));
 });
 const result:Clip[]=[];
 function pick(id:string,at:number,fields:Partial<Fields>={},duration=85){
   const start=Math.round(at*30), item=items.get(id)!;
   if(start<0||start>=frames)return;
   const prev=result.at(-1);
   if(prev && prev.start+prev.duration>start){
     if(prev.id===id && prev.props.text===(fields.text??item.defaultProps.text) && id.startsWith('fin-'))return;
     prev.duration=start-prev.start;
     if(!prev.duration)result.pop();
   }
   result.push({id,start,duration:Math.min(duration,frames-start),props:{...item.defaultProps,...fields}});
 }
 let previous:{kind:string;rate:number;at:number}|undefined;
 for(let i=0;i<tokens.length;i++){
   const t=tokens[i], raw=t.text;
   const pair=raw.match(/^(eur|usd|jpy|gbp|vnd|chf|aud|cad|nzd|cny)\/(eur|usd|jpy|gbp|vnd|chf|aud|cad|nzd|cny)$/i);
   if(pair && pair[1]!==pair[2]){
     const name=raw.toUpperCase(), m=cues[t.ci].market;
     if(validMarket(m)&&m!.pair===name)pick('fin-candles',t.at,{text:name,series:JSON.stringify(m!.candles),sourceLabel:m!.source});
     else pick('fin-arrows-exchange',t.at,{text:name});
     continue;
   }
   if(/^\d+(?:[,.]\d+)?%?$/.test(raw) && (raw.endsWith('%')||tokens[i+1]?.text==='%')){
     const rate=Number(raw.replace('%','').replace(',','.'));
     if(!Number.isFinite(rate))continue;
     // Attribute a rate only to a nearby explicit role. A spoken difference is a separate fact.
     const context=tokens.slice(Math.max(0,i-9),i).filter(w=>t.at-w.at<=4).map(w=>w.text).join(' ');
     const roles=[...context.matchAll(/huy động|cho vay|chênh(?: lệch)?|ăn tranh/g)];
     const role=roles.at(-1)?.[0],kind=role==='cho vay'?'Cho vay':role==='huy động'?'Huy động':'';
     if(kind && previous && previous.kind!==kind && t.at-previous.at<=9){
       pick('bars',t.at,{text:'Hai mức lãi suất',labelA:previous.kind,valueA:previous.rate,labelB:kind,valueB:rate,unit:'%'},125);
     }else if(kind || !result.length || result.at(-1)!.id!=='bars' || result.at(-1)!.start+result.at(-1)!.duration<=t.at*30){
       pick('number',t.at,{text:kind||'Tỷ lệ được nhắc',value:rate,unit:'%'});
     }
     previous=kind?{kind,rate,at:t.at}:undefined;
     continue;
   }
   const match=rules.find(r=>r.words.every((w,j)=>tokens[i+j]?.text===w && tokens[i+j].at-t.at<=2));
   if(!match && ['sức mua','lạm phát','doanh thu','kết quả','quan trọng'].some(term=>term===raw+' '+tokens[i+1]?.text)){
     const phrase=raw+' '+tokens[i+1].text;
     pick('focus',t.at,{text:phrase});i++;continue;
   }
   if(match){
     // Retain a chart long enough to read when filler words repeat the same rate concept.
     const prev=result.at(-1);
     if(!(prev?.id==='bars' && match.icon==='percentage' && prev.start+prev.duration>t.at*30))
       pick('fin-'+match.icon,t.at,{text:match.words.join(' ').replace(/^./u,c=>c.toLocaleUpperCase('vi'))});
     i+=match.words.length-1;
   }
 }
 // Omit flashes where a broader concept is immediately refined by the speaker.
 return result.filter(c=>c.duration>=15);
}
