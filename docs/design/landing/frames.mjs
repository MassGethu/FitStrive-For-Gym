// Renders the landing page's scroll films from scene.js as numbered WebP frames; pack.py then packs them.
// Run it from a folder with three and playwright-core installed (p = phone shape):
//   node <here>/frames.mjs 80 frames plates:56 plates:44:p register:84 register:60:p cards:60 cards:44:p climb:140 climb:100:p
import {createRequire} from 'module'; import http from 'http'; import fs from 'fs'; import path from 'path';
const {chromium}=createRequire(process.cwd()+'/')('playwright-core'); // from the folder you run it in
const D=import.meta.dirname, M={'.js':'text/javascript','.css':'text/css','.html':'text/html','.png':'image/png','.jpg':'image/jpeg','.woff2':'font/woff2'};
const [passes,OUT,...rest]=process.argv.slice(2), only=rest[0].startsWith('only=')?rest.shift().slice(5):'';
const srv=http.createServer((q,r)=>{const u=decodeURIComponent(q.url.split('?')[0]); if(q.method=='POST'){const f=path.join(OUT,u.replace('/save/','')); fs.mkdirSync(path.dirname(f),{recursive:true}); const c=[]; q.on('data',d=>c.push(d)); q.on('end',()=>{fs.writeFileSync(f,Buffer.concat(c)); r.end()}); return;}
 const f=u.startsWith('/node_modules')?'.'+u:D+u; fs.readFile(f,(e,b)=>{r.writeHead(e?404:200,{'content-type':M[path.extname(f)]||'text/plain'});r.end(b)})}).listen(8773,'127.0.0.1');
const base=process.env.HOME+'/Library/Caches/ms-playwright/chromium-1255/chrome-mac-arm64/',app=fs.readdirSync(base).find(x=>x.endsWith('.app'))+'/Contents/MacOS/';
const b=await chromium.launch({executablePath:base+app+fs.readdirSync(base+app)[0],args:['--headless=new','--use-angle=metal','--enable-gpu']});
await Promise.all(rest.map(async j=>{const [s,n,p]=j.split(':'),t=Date.now(); const c=await b.newContext({viewport:p?{width:390,height:844}:{width:1440,height:900},deviceScaleFactor:p?1.75:1}),g=await c.newPage(); g.on('pageerror',e=>console.log(j,e.message)); g.on('console',m=>m.type()=='error'&&!/404/.test(m.text())&&console.log(j,m.text().slice(0,400)));
 await g.goto(`http://127.0.0.1:8773/scene.html?s=${s}&f=film${p||''}&n=${passes}&frames=${n}${only?'&only='+only:''}`); try{await g.waitForFunction("document.title=='done'",null,{timeout:90000}); console.log(j,Date.now()-t,'ms')}catch(e){console.log(j,'FAILED',e.message.slice(0,80))}}));
await b.close(); srv.close();
