import {bundle} from '@remotion/bundler';
import {renderMedia,selectComposition} from '@remotion/renderer';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {existsSync} from 'node:fs';
const dest=path.resolve(process.argv[2]);
const serveUrl=await bundle({entryPoint:fileURLToPath(new URL('./bookends.tsx',import.meta.url)),publicDir:path.join(dest,'public'),enableCaching:false});
const browserExecutable=process.env.THC_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
for(const id of ['Intro','CTA']){
  const outputLocation=path.join(dest,id+'.mp4');
  if(existsSync(outputLocation))throw Error('Output already exists: '+outputLocation);
  const opts={serveUrl,browserExecutable,logLevel:'error'};
  const composition=await selectComposition({...opts,id});
  await renderMedia({...opts,composition,outputLocation,codec:'h264',muted:true,concurrency:3,crf:16});
}

