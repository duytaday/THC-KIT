const path=require('node:path'),fs=require('node:fs');
const tpl=process.env.THC_REMOTION_TEMPLATE||path.resolve(__dirname,'..');
const installed=require('node:module').createRequire(path.resolve(tpl,'package.json'));
const {bundle}=installed('@remotion/bundler'),{renderMedia,selectComposition}=installed('@remotion/renderer');
async function main(){const out=path.resolve(process.argv[2]);fs.mkdirSync(out,{recursive:true});
 const serveUrl=await bundle({entryPoint:path.join(__dirname,'Root.jsx'),enableCaching:false,webpackOverride(c){c.resolve.modules=[path.join(tpl,'node_modules'),...(c.resolve.modules || ["node_modules"])];return c}});
 const options={serveUrl,browserExecutable:process.env.THC_CHROME||'C:/Program Files/Google/Chrome/Application/chrome.exe',logLevel:'error'};
 for(const id of process.argv.slice(3)){const outputLocation=path.join(out,id+'.mp4');const comp=await selectComposition({...options,id});
 await renderMedia({...options,composition:comp,codec:'h264',crf:15,muted:true,concurrency:3,outputLocation});console.log(id,comp.durationInFrames)}}
main().catch(e=>{console.error(e);process.exitCode=1});

