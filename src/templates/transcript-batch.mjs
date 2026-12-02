import {execFileSync,spawnSync} from 'node:child_process';
import {build} from 'esbuild';
import {readFile,writeFile,mkdir,mkdtemp,rm} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const here=path.dirname(fileURLToPath(import.meta.url));
const [manifestPath,output]=process.argv.slice(2);
if(!manifestPath||!output)throw Error('Usage: node transcript-batch.mjs episodes.json output-dir');
const base=path.dirname(path.resolve(manifestPath));
const rows=JSON.parse(await readFile(manifestPath,'utf8'));
if(!Array.isArray(rows)||!rows.length)throw Error('Expected an array of episodes');
const ids=new Set();
for(const row of rows){
 if(typeof row.id!=='string'||!/^[a-zA-Z0-9_-]{1,80}$/.test(row.id)||ids.has(row.id.toLowerCase()))throw Error('Missing, invalid or duplicate episode ID');
 ids.add(row.id.toLowerCase());
}
const result=await build({entryPoints:[path.join(here,'talking-head/map.ts')],bundle:true,write:false,format:'esm',platform:'node'});
const {autoMap,readTranscript}=await import('data:text/javascript;base64,'+Buffer.from(result.outputFiles[0].contents).toString('base64'));
await mkdir(output,{recursive:true});
const tmp=await mkdtemp(path.join(tmpdir(),'thc-transcript-'));
try{
 for(const row of rows){
  try{
   const video=path.resolve(base,row.recording), dest=path.resolve(output,row.id+'.mp4');
   if(existsSync(dest))throw Error('Output already exists');
   const probe=JSON.parse(execFileSync('ffprobe',['-v','error','-select_streams','v:0','-show_entries','stream=duration:format=duration','-of','json',video],{encoding:'utf8'}));
   const frames=Math.round(Number(probe.streams[0].duration??probe.format.duration)*30);
   const cues=readTranscript(await readFile(path.resolve(base,row.transcript),'utf8'));
   const clips=autoMap(cues,frames);
   const plan=path.join(tmp,row.id+'.json');await writeFile(plan,JSON.stringify({frames,clips}));
   const run=spawnSync(process.execPath,[path.join(here,'batch.mjs'),'render',plan,video,dest],{stdio:'inherit',cwd:here});
   if(run.status!==0)throw Error('Renderer failed');
   console.log(row.id,dest);
  }catch(e){console.error(row.id,e.message);process.exitCode=1}
 }
}finally{await rm(tmp,{recursive:true,force:true})}
