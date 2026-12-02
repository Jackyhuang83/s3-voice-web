// Use upstream locked Acorn and TraceMapping only. Never rebuild Open WebUI.
// Examine the exact existing release in a temporary directory; output only a
// hash-pinned replacement manifest and one changed JS chunk, no source maps.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const [build,out,dependencies] = process.argv.slice(2);
if (!build || !out || !dependencies) throw Error('ARGUMENTS');
const req = createRequire(path.join(path.resolve(dependencies),'package.json'));
const acorn = req('acorn');
const {TraceMap,originalPositionFor,sourceContentFor} = req('@jridgewell/trace-mapping');
const hash = b => crypto.createHash('sha256').update(b).digest('hex');
const fail = code => {throw Error(code);};
const walkFiles = function*(dir) {
  for (const e of fs.readdirSync(dir,{withFileTypes:true})) {
    const p=path.join(dir,e.name);
    if (e.isSymbolicLink()) fail('SYMLINK');
    if (e.isDirectory()) yield* walkFiles(p);
    else if (e.isFile() && e.name.endsWith('.js')) yield p;
  }
};
const walk = function*(node) {
  if (!node || typeof node!=='object') return;
  if (typeof node.type==='string') yield node;
  for (const v of Object.values(node)) {
    if (Array.isArray(v)) {for (const item of v) yield* walk(item);}
    else if (v && typeof v==='object' && typeof v.type==='string') yield* walk(v);
  }
};
const isSetVoice = n => n.type==='CallExpression' &&
  n.callee.type==='MemberExpression' && !n.callee.computed &&
  n.callee.property.name==='set' && n.arguments.length===1 &&
  n.arguments[0].type==='Literal' && n.arguments[0].value==='voice';
const matches=[];
for (const p of walkFiles(path.join(build,'_app','immutable'))) {
  const source=fs.readFileSync(p,'utf8');
  if (!/\.set\(["']voice["']\)/.test(source)) continue;
  const mapPath=p+'.map';
  if (!fs.existsSync(mapPath)) continue;
  const raw=JSON.parse(fs.readFileSync(mapPath,'utf8'));
  if (!raw.sources?.some(x=>/(?:^|\/)MessageInput\.svelte$/.test(x))) continue;
  const map=new TraceMap(raw);
  const ast=acorn.parse(source,{ecmaVersion:'latest',sourceType:'module',locations:true});
  for (const n of walk(ast)) {
    if (!isSetVoice(n)) continue;
    // Trace the actual call/callee/property/argument, not a guessed minifier
    // symbol name. Only the existing native Voice button is authorized.
    const mapped=[n,n.callee,n.callee.property,n.arguments[0]].map(a=>
      originalPositionFor(map,{line:a.loc.start.line,column:a.loc.start.column}));
    const valid=mapped.filter(a=>{
      if (!a.source || !/(?:^|\/)MessageInput\.svelte$/.test(a.source) || !a.line) return false;
      const original=sourceContentFor(map,a.source,true);
      if (!original) return false;
      const lines=original.split('\n');
      const begin=lines.findIndex(x=>x.includes("<!-- {$i18n.t('Call')} -->"));
      const end=lines.findIndex((x,i)=>i>begin && x.includes('aria-label={callActive'));
      return begin>=0 && end>begin && a.line>begin && a.line<=end &&
        /showTabs\.set\('voice'\)/.test(lines[a.line-1]||'');
    });
    if (valid.length) matches.push({p,source,n});
  }
}
console.log('P3_NATIVE_VOICE_MAPPED_CALLS='+matches.length);
if (matches.length!==2 || matches[0].p!==matches[1].p) fail('VOICE_BUTTON_SOURCE_MAP_NOT_UNIQUE');
const {p,source}=matches[0];
const nodes=matches.map(x=>x.n).sort((a,b)=>b.start-a.start);
let updated=source;
for (const n of nodes) updated=updated.slice(0,n.start)+'window.location.assign("/webui/")'+updated.slice(n.end);
acorn.parse(updated,{ecmaVersion:'latest',sourceType:'module'});
const rel=path.relative(build,p);
if (!/^_app\/immutable\/(?:chunks|nodes)\/[A-Za-z0-9_.-]+\.js$/.test(rel)) fail('CHUNK_PATH');
fs.mkdirSync(out,{recursive:false,mode:0o700});
fs.writeFileSync(path.join(out,'voice-button.js'),updated,{flag:'wx'});
const manifest={path:rel,old_sha256:hash(source),new_sha256:hash(updated),
  edits:nodes.map(n=>({start:n.start,end:n.end,old:source.slice(n.start,n.end)})),
  replacement:'window.location.assign("/webui/")'};
fs.writeFileSync(path.join(out,'manifest.json'),JSON.stringify(manifest,null,2),{flag:'wx'});
console.log('P3_NATIVE_VOICE_SINGLE_CHUNK_CANDIDATE_PASS');
