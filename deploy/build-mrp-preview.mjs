import fs from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
import {createHash} from 'node:crypto';
const require=createRequire(import.meta.url);
const modules=process.env.MRP_NODE_MODULES||'D:/workspace/qoder/saiflow-monorepo/node_modules/.pnpm';
const ts=require(path.join(modules,'typescript@5.9.3/node_modules/typescript'));
const input=process.argv[2]||'C:/Users/fengjiang/.qoder/projects/D--workspace-qoder-odoo/canvases/erp-product-review.canvas.tsx';
const output=path.resolve(process.argv[3]||'temp/mrp-preview-dist');
const source=await fs.readFile(input,'utf8');
const compiled=ts.transpileModule(source,{fileName:input,reportDiagnostics:true,compilerOptions:{target:ts.ScriptTarget.ES2020,module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.React,noEmitHelpers:false,removeComments:true,sourceMap:false}});
if(compiled.diagnostics?.length)throw Error(ts.formatDiagnosticsWithColorAndContext(compiled.diagnostics,{getCanonicalFileName:f=>f,getCurrentDirectory:()=>process.cwd(),getNewLine:()=> '\n'}));
const tokens={bg:{editor:'#f4f7fc',elevated:'#ffffff',sidebar:'#071d42'},fill:{quaternary:'#edf3fb'},stroke:{tertiary:'#dbe5f3'},text:{primary:'#0b2447',secondary:'#536d8e',tertiary:'#7890ad',onAccent:'#ffffff'},status:{success:'#0759d8',successBg:'#edf5ff',successBorder:'#c7ddff',warning:'#a46912',warningBg:'#fff5de',danger:'#cc4451',dangerBg:'#fff0f2',info:'#0759d8',infoBg:'#eaf3ff'}};
const app=`(function(React,ReactDOM){'use strict';
const exports={};
const tokens=${JSON.stringify(tokens)};
function require(name){if(name!=='qoder/canvas')throw Error('Unsupported module: '+name);return {useCanvasState:(_key,initial)=>React.useState(initial),useHostTheme:()=>({tokens})};}
${compiled.outputText}
ReactDOM.createRoot(document.getElementById('root')).render(React.createElement(exports.default));
})(window.React,window.ReactDOM);\n`;
const hash=createHash('sha256').update(app).digest('hex').slice(0,16);
const appFile=`app.${hash}.js`;
await fs.mkdir(output,{recursive:true});
await fs.writeFile(path.join(output,appFile),app);
await fs.copyFile(path.join(modules,'react@18.3.1/node_modules/react/umd/react.production.min.js'),path.join(output,'react-18.3.1.min.js'));
await fs.copyFile(path.join(modules,'react-dom@18.3.1_react@18.3.1/node_modules/react-dom/umd/react-dom.production.min.js'),path.join(output,'react-dom-18.3.1.min.js'));
await fs.writeFile(path.join(output,'index.html'),`<!doctype html>
<html lang="th"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow,noarchive"><meta name="description" content="ต้นแบบ AIBABA ERP สำหรับสาธิตด้วยข้อมูลตัวอย่าง ไม่เชื่อมต่อระบบธุรกิจจริง"><title>AIBABA ERP · ต้นแบบสำหรับสาธิต</title><link rel="icon" href="data:,"><style>html,body{margin:0}body{background:#f4f7fc}#root{width:100%;margin:auto}</style><script defer src="/react-18.3.1.min.js"></script><script defer src="/react-dom-18.3.1.min.js"></script><script defer src="/${appFile}"></script></head><body><div id="root"></div><noscript>โปรดเปิด JavaScript เพื่อดูต้นแบบ ERP</noscript></body></html>\n`);
await fs.writeFile(path.join(output,'robots.txt'),'User-agent: *\nDisallow: /\n');
const license=await fs.readFile(path.join(modules,'react@18.3.1/node_modules/react/LICENSE'),'utf8');
await fs.writeFile(path.join(output,'third-party-licenses.txt'),'React 18.3.1 / ReactDOM 18.3.1\n\n'+license);
console.log(JSON.stringify({output,appFile,files:['index.html',appFile,'react-18.3.1.min.js','react-dom-18.3.1.min.js','robots.txt','third-party-licenses.txt'],bytes:Buffer.byteLength(app)},null,2));
