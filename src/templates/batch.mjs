import {execFileSync} from 'node:child_process';
import {bundle} from '@remotion/bundler';
import {renderMedia,selectComposition} from '@remotion/renderer';
import {build} from 'esbuild';
import {mkdtemp,link,copyFile,rm,readFile,mkdir,writeFile,stat} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {existsSync} from 'node:fs';
const root=path.dirname(fileURLToPath(import.meta.url));
const source=path.join(root,'talking-head');
const args=process.argv.slice(2);
const entry=path.join(source,'entry.tsx');
const dist=path.join(root,'../../app/ui/talking-head.js');
const chrome=process.env.THC_CHROME || ['C:/Program Files/Google/Chrome/Application/chrome.exe','/usr/bin/google-chrome','/usr/bin/chromium','/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'].find(existsSync);
async function run(){
 if(args[0]==='build'){
   await build({entryPoints:[path.join(source,'Library.tsx')],bundle:true,outfile:dist,minify:true,jsx:'automatic',define:{'process.env.NODE_ENV':'"production"'}});
   return;
 }
 if(args[0]!=='render'||args.length!==4)throw Error('node batch.mjs render plan.json recording.mp4 output.mp4');
 const [,planFile,recording,dest]=args;
 if(existsSync(dest))throw Error('Output exists: '+dest);
 const props=JSON.parse(await readFile(planFile,'utf8'));
 if(!Number.isSafeInteger(props.frames)||props.frames<1||!Array.isArray(props.clips))throw Error('Invalid frame plan');
 const tmp=await mkdtemp(path.join(tmpdir(),'thc-portrait-'));
 try{
   const dir=await bundle({entryPoint:entry,outDir:path.join(tmp,'site'),publicDir:null,enableCaching:false});
   const name='recording'+path.extname(recording);
   await mkdir(path.join(dir,'public'),{recursive:true});
   const media=path.join(dir,'public',name);
   const probe=JSON.parse(execFileSync('ffprobe',['-v','error','-select_streams','v:0','-show_entries','stream=index,avg_frame_rate,r_frame_rate:stream_side_data=rotation','-of','json',recording],{encoding:'utf8'}));
   const stream=probe.streams[0];
   const rotated=stream.side_data_list?.some(item=>Number(item.rotation)%360);
   if(path.extname(recording).toLowerCase()==='.mp4' && (rotated || stream.index!==0 || stream.avg_frame_rate!==stream.r_frame_rate)){
     // Phone recordings can start with audio and use a display rotation or variable timestamps.
     // Decode in display orientation and give the compositor a video-first, frame-seekable proxy.
     execFileSync('ffmpeg',['-nostdin','-hide_banner','-loglevel','error','-i',recording,
       '-map','0:v:0','-map','0:a:0?','-vf','fps=30,setsar=1','-c:v','libx264','-preset','veryfast',
       '-crf','15','-g','15','-bf','0','-pix_fmt','yuv420p','-c:a','copy',
       '-movflags','+faststart','-f','mp4',media],{stdio:['ignore','ignore','pipe']});
   }else{
     try{await link(path.resolve(recording),media)}catch{await copyFile(recording,media)}
   }
   const inputProps={frames:props.frames,clips:props.clips,source:name};
   inputProps.images={};
   for(const [key,file] of Object.entries(props.images??{})){
      const ext=path.extname(file).toLowerCase();
      if(!['.jpg','.jpeg','.png'].includes(ext))throw Error('Unsupported illustration');
      const asset='image-'+Object.keys(inputProps.images).length+ext;
      await copyFile(file,path.join(dir,'public',asset));inputProps.images[key]=asset;
   }
   const options={serveUrl:dir,inputProps,browserExecutable:chrome,logLevel:'error'};
   const composition=await selectComposition({...options,id:'TalkingHead'});
   await mkdir(path.dirname(path.resolve(dest)),{recursive:true});
   const partial=path.join(tmp,'result.mp4');
   await renderMedia({...options,composition,codec:'h264',pixelFormat:'yuv420p',concurrency:2,outputLocation:partial});
   await copyFile(partial,dest,1);
 }finally{await rm(tmp,{recursive:true,force:true})}
}
run().catch(e=>{console.error(e);process.exitCode=1});
