import React,{useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {Player,PlayerRef,Thumbnail} from '@remotion/player';
import {Scene} from './Scene';
import {catalog,Clip,Fields} from './model';
import {autoMap,readTranscript} from './map';

type Host={id:string;name:string;kind:string;duration:number};
type Workspace={key:string;assets:Record<string,Host>;jobs:Record<string,{archived?:boolean}>;portrait_tracks?:Record<string,{revision:number;clips:Clip[]}>};
type Item=typeof catalog[number];
const labels:Record<string,string>={text:'Nội dung',accent:'Màu nhấn',position:'Vị trí',detail:'Chức danh',scale:'Mức zoom',transitionFrames:'Chuyển mềm (frame)',value:'Giá trị',assetId:'Ảnh minh họa',unit:'Đơn vị',valueA:'Giá trị A',valueB:'Giá trị B',labelA:'Nhãn A',labelB:'Nhãn B',series:'Nến OHLC [thời gian, mở, cao, thấp, đóng]',sourceLabel:'Nguồn giá'};
const groups=['hooks','captions','badges','layouts','callouts'];
const blank=(item:Item):Clip=>({id:item.id,start:0,duration:item.durationInFrames,props:{...item.defaultProps}});
function Library(){
 const [ws,setWs]=useState<Workspace>(),[host,setHost]=useState(''),[tab,setTab]=useState('hooks');
 const [draft,setDraft]=useState<Clip>(blank(catalog[0])),[clips,setClips]=useState<Clip[]>([]),[index,edit]=useState<number|null>(null);
 const [revision,version]=useState(0),[dirty,changed]=useState(false),[busy,setBusy]=useState(false),[status,tell]=useState(''),[job,setJob]=useState('');
 const [transcript,setTranscript]=useState(''),[audition,preview]=useState(false);
 const player=useRef<PlayerRef>(null);
 useEffect(()=>{fetch('/api/state').then(r=>r.json()).then((s:Workspace)=>{setWs(s);const id=Object.values(s.assets).find(a=>a.kind==='host'&&!s.jobs[a.id]?.archived)?.id;if(id)open(id,s)}).catch(e=>tell(e.message))},[]);
 useEffect(()=>{if(!job)return;let live=true;
   const timer=setInterval(async()=>{try{const response=await fetch('/api/portrait/jobs/'+job);const j=await response.json();if(!live)return;tell(j.message);if(j.done){setJob('');setBusy(false)}}catch(e){if(live)tell(String(e))}},1200);
   return ()=>{live=false;clearInterval(timer)}},[job]);
 function open(id:string,s:Workspace){const track=s.portrait_tracks?.[id];setHost(id);setClips(track?.clips??[]);version(track?.revision??0);edit(null);preview(false);setTranscript('');changed(false);tell('');player.current?.seekTo(0)}
 const frames=Math.max(1,Math.round((ws?.assets[host]?.duration??5)*30));
 const display=[...clips];
 if(audition){if(index===null)display.push(draft);else display[index]=draft}
 function select(item:Item){const start=Math.min(frames-1,player.current?.getCurrentFrame()??0);setDraft({...blank(item),start,duration:Math.min(frames-start,item.durationInFrames)});edit(null);preview(true);player.current?.seekTo(Math.min(frames-1,start+12))}
 function apply(){if(draft.duration<=0||draft.start+draft.duration>frames){tell('Đoạn vượt quá thời lượng bản quay.');return}setClips(display);changed(true);preview(false);edit(null);tell('Đã chèn vào timeline.')}
 async function request(url:string,body:object){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-Cutroom-Key':ws!.key},body:JSON.stringify(body)});const j=await r.json();if(!r.ok)throw Error(j.error??'Lỗi lưu workspace');return j}
 async function save(render:boolean){setBusy(true);
 try{const data=await request('/api/portrait/save',{host,revision,clips});version(data.revision);setWs({...ws!,portrait_tracks:{...ws!.portrait_tracks,[host]:{revision:data.revision,clips}}});changed(false);
 if(render){const j=await request('/api/portrait/render',{host,revision:data.revision});setJob(j.id);tell('Đang dựng MP4…')}else tell('Đã lưu timeline.')}catch(e){tell(String(e));setBusy(false);return}if(!render)setBusy(false)}
 function mapScript(){try{const cues=readTranscript(transcript);const mapped=autoMap(cues,frames);
 if(clips.length&&!window.confirm('Thay các lớp hiện tại bằng kết quả từ transcript?'))return;
 setClips(mapped);changed(true);edit(null);preview(false);player.current?.seekTo(0);
 tell(cues.every(c=>c.words?.length)?'Đã dùng mốc từng từ.':'Mốc từng từ được ước tính trong câu.')}catch(e){tell(String(e))}}
 return <section className="th-lib"><h2>Component Talking Head</h2>
 <label>Bản quay <select value={host} disabled={busy} onChange={e=>{if(!dirty||confirm('Bỏ các thay đổi chưa lưu?'))open(e.target.value,ws!)}}>
 {!host&&<option value="">Chọn bản quay</option>}{Object.values(ws?.assets??{}).filter(a=>a.kind==='host'&&!ws?.jobs[a.id]?.archived).map(a=><option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
 <div className="th-columns"><div><div className="th-tabs" aria-label="Nhóm component">{groups.map(g=><button type="button" key={g} aria-pressed={g===tab} onClick={()=>setTab(g)}>{g[0].toUpperCase()+g.slice(1)}</button>)}</div>
 <div className="th-cards">{catalog.filter(x=>x.group===tab).map(x=><button aria-label={x.title} type="button" key={x.id} onClick={()=>select(x)} aria-pressed={draft.id===x.id&&audition}><Thumbnail component={Scene} inputProps={{source:'',poster:host?'/assets/'+host+'/thumb':undefined,frames:x.durationInFrames,clips:[blank(x)]}} frameToDisplay={Math.min(30,x.durationInFrames-1)} durationInFrames={x.durationInFrames} fps={30} compositionWidth={1080} compositionHeight={1920} style={{width:72,height:128,margin:'0 auto .4rem',pointerEvents:'none'}}/>{x.title}</button>)}</div>
 {audition&&<fieldset><legend>{catalog.find(x=>x.id===draft.id)?.title}</legend>{Object.entries(draft.props).map(([key,val])=><label key={key}>{labels[key]??key}
 {key==='assetId'?<select aria-label={labels[key]} value={val} onChange={e=>setDraft({...draft,props:{...draft.props,assetId:e.target.value}})}><option value="">Dùng thẻ nội dung</option>{Object.values(ws?.assets??{}).filter(a=>a.kind==='graphic').map(a=><option key={a.id} value={a.id}>{a.name}</option>)}</select>:key==='position'?<select aria-label={labels[key]} value={val} onChange={e=>setDraft({...draft,props:{...draft.props,position:e.target.value}})}><option value="top">Trên</option><option value="middle">Giữa</option><option value="bottom">Dưới</option></select>:key==='text'?<textarea aria-label={labels[key]} value={val} maxLength={400} onChange={e=>setDraft({...draft,words:undefined,props:{...draft.props,text:e.target.value}})}/>:<input aria-label={labels[key]} type={key==='accent'?'color':typeof val==='number'?'number':'text'} value={val} step="any" onChange={e=>setDraft({...draft,props:{...draft.props,[key]:typeof val==='number'?Number(e.target.value):e.target.value}})}/>}</label>)}
 <label>Bắt đầu (frame)<input type="number" min={0} max={frames-1} value={draft.start} onChange={e=>{const start=Math.min(frames-1,Math.max(0,Math.round(Number(e.target.value))));setDraft({...draft,start});player.current?.seekTo(start)}}/></label>
 <label>Thời lượng (frame)<input type="number" min={1} max={frames-draft.start} value={draft.duration} onChange={e=>setDraft({...draft,duration:Math.round(Number(e.target.value))})}/></label>
 <button disabled={!host||busy} onClick={apply}>{index===null?'Chèn vào overlay':'Cập nhật lớp'}</button> <button onClick={()=>{preview(false);edit(null)}}>Hủy</button></fieldset>}
 <label>Transcript (.srt, .json)<input key={host} type="file" accept=".srt,.json" onChange={async e=>{const f=e.currentTarget.files?.[0];if(f)setTranscript(await f.text())}}/></label>
 <button disabled={!host||!transcript||busy} onClick={mapScript}>Auto-Map theo transcript</button></div>
 <div><Player key={host} ref={player} component={Scene} inputProps={{source:host?'/assets/'+host+'/media':'',frames,clips:display,images:Object.fromEntries(Object.values(ws?.assets??{}).filter(a=>a.kind==="graphic").map(a=>[a.id,"/assets/"+a.id+"/media"]))}} durationInFrames={frames} compositionWidth={1080} compositionHeight={1920} fps={30} controls style={{width:'100%',maxWidth:320,aspectRatio:'9/16',background:'#102538'}}/></div></div>
 <h3>Timeline overlay</h3><ol className="th-track">{clips.map((c,i)=><li key={i}><button disabled={busy} onClick={()=>{setDraft(c);edit(i);preview(true);player.current?.seekTo(c.start)}}>{(c.start/30).toFixed(2)} s · {catalog.find(x=>x.id===c.id)?.title}</button><button aria-label={'Bỏ lớp '+(i+1)} disabled={busy} onClick={()=>{setClips(clips.filter((_,n)=>i!==n));changed(true);preview(false);edit(null)}}>×</button></li>)}</ol>
 <button disabled={!host||busy||audition||!dirty} onClick={()=>save(false)}>Lưu timeline</button> <button disabled={!host||busy||audition||!clips.length} onClick={()=>save(true)}>Xuất MP4 dọc</button> <a href="/?tab=exports">Outputs</a>
 <p role="status">{status}</p></section>
}
const mount=document.getElementById('talkingHeadLibrary');
if(mount)createRoot(mount).render(<Library/>);

