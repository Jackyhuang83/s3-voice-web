// Read-only diagnostic for a failed Gitleaks scan of an official frontend build.
// Input report is already redacted. No matched value, source text, or report
// is emitted, copied, or uploaded. Never changes the security gate result.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const {createRequire} = require("node:module");
const {execFileSync} = require("node:child_process");

function main() {
  const [report, candidate, checkout] = process.argv.slice(2);
  const root = fs.realpathSync(candidate);
  const official = fs.realpathSync(checkout);
  const requireOfficial = createRequire(path.join(official, "package.json"));
  const {TraceMap, originalPositionFor, sourceContentFor} = requireOfficial("@jridgewell/trace-mapping");
  const lock = JSON.parse(fs.readFileSync(path.join(official,"package-lock.json"),"utf8"));
  const tracked = new Set(execFileSync("git",["-C",official,"ls-files","-z"],{encoding:"utf8"}).split("\0"));
  const findings = JSON.parse(fs.readFileSync(report,"utf8"));
  function inside(base, file) {
    const rel = path.relative(base,file);
    return rel && !rel.startsWith("..") && !path.isAbsolute(rel) ? rel.split(path.sep).join("/") : null;
  }
  // SvelteKit copies client output from .svelte-kit/output/client to build.
  // Source map relative paths still refer to their original output location.
  function sourceInfo(mapFile, source, sourceRoot, embedded, line, column) {
    if (typeof source!=="string") return;
    const rel=inside(root,mapFile);
    if (!rel || !rel.startsWith("build/")) return;
    const normalized=source.replaceAll("\\","/").replace(/^\0/,"");
    const options=new Set();
    for(const base of ["build",".svelte-kit/output/client",".svelte-kit/output/prerendered/pages"]){
      options.add(path.resolve(path.dirname(path.join(official,base,rel.slice(6))),sourceRoot||"",normalized));
    }
    // Resolve Rollup's public virtualized paths against the locked checkout.
    const n=normalized.lastIndexOf("/node_modules/");
    if(n>=0) options.add(path.join(official,normalized.slice(n+1)));
    if(normalized.startsWith("node_modules/")) options.add(path.join(official,normalized));
    const s=normalized.lastIndexOf("/src/");
    if(s>=0) options.add(path.join(official,normalized.slice(s+1)));
    if(normalized.startsWith("src/")) options.add(path.join(official,normalized));
    let reported=0;
    for(const src of options){
      const publicRel=inside(official,src);
      if (!publicRel || !/^[A-Za-z0-9@_./+-]{1,240}$/.test(publicRel) || !fs.existsSync(src) || !fs.statSync(src).isFile()) continue;
      if (!inside(official,fs.realpathSync(src))) continue;
      let kind="tracked", pkg=null, version=null;
      if (publicRel.startsWith("node_modules/")) {
        const segments=publicRel.split("/");
        const pkgPath=segments[1]?.startsWith("@") ? segments.slice(0,3).join("/") : segments.slice(0,2).join("/");
        const entry=lock.packages?.[pkgPath];
        if (!entry || !/^[0-9A-Za-z.+-]{1,48}$/.test(entry.version||"")) continue;
        kind="locked-dependency"; pkg=pkgPath.slice("node_modules/".length); version=entry.version;
      } else if (!tracked.has(publicRel)) continue;
      const exact=typeof embedded==="string" && fs.readFileSync(src,"utf8")===embedded;
      const record={kind,source:publicRel,line:Number.isInteger(line)?line:0,
        column:Number.isInteger(column)?column:0,embeddedSourceIdentical:exact};
      if(pkg){record.package=pkg;record.version=version;}
      console.log("GDGS_FRONTEND_PUBLIC_SOURCE="+JSON.stringify(record));
      reported++;
    }
    if(!reported) console.log("GDGS_FRONTEND_SOURCE_PATH_UNRESOLVED");
  }
  // Scanner locations are byte-oriented; JavaScript offsets are UTF-16.
  function byteColumnToIndex(line,column){
    return Buffer.from(line,"utf8").subarray(0,Math.max(0,Number(column)-1)).toString("utf8").length;
  }
  const cache = new Map();
  function readMap(file) {
    if(!cache.has(file)){
      const raw=fs.readFileSync(file,"utf8");
      const data=JSON.parse(raw);
      cache.set(file,{raw,data,trace:new TraceMap(data)});
    }
    return cache.get(file);
  }
  for (const hit of findings) {
    if (hit.RuleID!=="generic-api-key" || typeof hit.File!=="string") continue;
    const file=path.resolve(path.isAbsolute(hit.File)?hit.File:path.join(root,hit.File));
    if (!inside(root,file) || !fs.existsSync(file) || !inside(root,fs.realpathSync(file))) continue;
    const rel=inside(root,file);
    if (!rel.startsWith("build/") || !/\.(?:js|mjs|map)$/.test(rel)) continue;
    // Filenames can be user-controlled. Only print official build-style paths.
    if (/^build\/[A-Za-z0-9_./@+-]{1,200}\.(?:js|mjs|map)$/.test(rel)) {
      console.log("GDGS_FRONTEND_PUBLIC_BUILD_FILE="+rel+" line="+Number(hit.StartLine)+" column="+Number(hit.StartColumn));
    }
    try {
      if (rel.endsWith(".map")) {
        const {raw,data}=readMap(file);
        // Locate the JSON string containing the hit, without emitting it.
        if (hit.StartLine!==1) continue;
        const at=byteColumnToIndex(raw,hit.StartColumn);
        const tokens=/"(?:[^"\\]|\\.)*"/g;
        let token;
        while((token=tokens.exec(raw))){
          if (token.index>at) break;
          if(token.index<=at && token.index+token[0].length>at) {
            const val=JSON.parse(token[0]);
            const indexes=(data.sourcesContent||[]).flatMap((v,i)=>v===val?[i]:[]);
            const field=val===data.mappings?"mappings":indexes.length?"sourcesContent":
              (data.names||[]).includes(val)?"names":(data.sources||[]).includes(val)?"sources":"other";
            console.log("GDGS_FRONTEND_MAP_FIELD="+field);
            for(const i of indexes){
              // Decode a complete string prefix only; no raw values in output.
              let count=0;
              const prefix=token[0].slice(1,Math.max(1,at-token.index));
              for(const part of prefix.matchAll(/\\n/g)) count++;
              sourceInfo(file,data.sources[i],data.sourceRoot,val,count+1,0);
            }
            break;
          }
        }
      } else {
        const mapFile=file+".map";
        if (!fs.existsSync(mapFile)) {
          console.log("GDGS_FRONTEND_MAP_MISSING");
          continue;
        }
        const {data,trace}=readMap(mapFile);
        const generated=fs.readFileSync(file,"utf8").split("\n")[Number(hit.StartLine)-1]||"";
        const start=byteColumnToIndex(generated,hit.StartColumn);
        const end=Math.max(start,byteColumnToIndex(generated,hit.EndColumn));
        const seen=new Set();
        for(const column of [start,Math.floor((start+end)/2),end]){
          const pos=originalPositionFor(trace,{line:Number(hit.StartLine),column});
          if(!pos.source){console.log("GDGS_FRONTEND_MAP_POSITION_UNMAPPED");continue;}
          const id=JSON.stringify(pos);
          if(seen.has(id))continue;
          seen.add(id);
          sourceInfo(mapFile,pos.source,data.sourceRoot,sourceContentFor(trace,pos.source,true),pos.line,pos.column);
        }
      }
    } catch { console.log("GDGS_FRONTEND_PUBLIC_SOURCE_UNRESOLVED"); }
  }
}
try {main();} catch { console.log("GDGS_FRONTEND_SOURCE_DIAGNOSTIC_UNAVAILABLE"); process.exitCode=1; }
