import {bundle} from '@remotion/bundler';
import {renderMedia,selectComposition} from '@remotion/renderer';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {existsSync} from 'node:fs';
const dest=path.resolve(process.argv[2]);
const serveUrl=await bundle({entryPoint:fileURLToPath(new URL('./v11.tsx',import.meta.url)),publicDir:path.resolve(process.argv[3]),enableCaching:false});
const browserExecutable=process.env.THC_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
for(const id of ['Identity','Expenses']){
  const outputLocation=path.join(dest,id+'.mov');
  if(existsSync(outputLocation))throw Error('Output already exists: '+outputLocation);
  const opts={serveUrl,browserExecutable,logLevel:'error'};
  const composition=await selectComposition({...opts,id});
  await renderMedia({...opts,composition,outputLocation,codec:'prores',proResProfile:'4444',pixelFormat:'yuva444p10le',imageFormat:'png',muted:true,concurrency:2});
}



