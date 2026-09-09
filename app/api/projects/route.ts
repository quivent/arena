import { NextRequest, NextResponse } from "next/server";
import { randomBytes, timingSafeEqual } from "node:crypto";
import { mkdir, readFile, readdir, stat, unlink, writeFile } from "node:fs/promises";
import path from "node:path";
import { spawn } from "node:child_process";
import { arenaRoot, studioToken } from "../local-config";

const modes = new Set(["training", "debate", "consensus", "research", "algorithm", "tools", "protocol", "advancement"]);
const root = path.join(arenaRoot(), "hive", "projects");

async function authorized(req: NextRequest) {
  const expected=await studioToken(); const supplied=req.headers.get("authorization")?.replace(/^Bearer\s+/i,"");
  if (!expected||!supplied) return false; const a=Buffer.from(expected),b=Buffer.from(supplied); return a.length===b.length&&timingSafeEqual(a,b);
}
function sameOrigin(req: NextRequest) { const origin=req.headers.get("origin"); if(!origin)return true; try{return new URL(origin).host===req.headers.get("host");}catch{return false;} }

export async function GET() {
  await mkdir(root,{recursive:true}); const projects=[];
  for (const id of (await readdir(root)).sort().reverse()) try {
    const project=JSON.parse(await readFile(path.join(root,id,"project.json"),"utf8")); let latest=null;
    try { latest=JSON.parse(await readFile(path.join(root,id,"active.json"),"utf8")); } catch { try { latest=JSON.parse(await readFile(path.join(root,id,"latest.json"),"utf8")); } catch {} }
    projects.push({...project,latest});
  } catch {}
  return NextResponse.json({projects},{headers:{"cache-control":"no-store"}});
}

export async function POST(req: NextRequest) {
  if(!sameOrigin(req))return new NextResponse("cross-origin refused",{status:403});
  if(!(await authorized(req)))return new NextResponse("operator authorization required",{status:401});
  const body=await req.json() as {action?:unknown;title?:unknown;project_id?:unknown;mode?:unknown;objective?:unknown};
  await mkdir(root,{recursive:true});
  if(body.action==="create") {
    if(typeof body.title!=="string"||!body.title.trim()||body.title.length>120)return new NextResponse("title must contain 1-120 characters",{status:400});
    const id=randomBytes(12).toString("hex"); const project={schema:"council.arena-project/v1",id,title:body.title.trim(),created_at:new Date().toISOString()};
    const directory=path.join(root,id); await mkdir(directory,{recursive:false}); await writeFile(path.join(directory,"project.json"),JSON.stringify(project,null,2)+"\n",{flag:"wx",mode:0o600});
    return NextResponse.json(project,{status:201});
  }
  if(body.action==="run") {
    if(typeof body.project_id!=="string"||!/^[a-f0-9]{24}$/.test(body.project_id))return new NextResponse("invalid project id",{status:400});
    if(typeof body.mode!=="string"||!modes.has(body.mode))return new NextResponse("invalid workflow mode",{status:400});
    if(typeof body.objective!=="string"||!body.objective.trim()||body.objective.length>2000)return new NextResponse("objective must contain 1-2000 characters",{status:400});
    try { await readFile(path.join(root,body.project_id,"project.json")); } catch { return new NextResponse("project not found",{status:404}); }
    const activePath=path.join(root,body.project_id,"active.json");
    try {
      await writeFile(activePath,JSON.stringify({mode:body.mode,objective:body.objective.trim(),status:"queued",steps:0,content_verified:false,started_at:new Date().toISOString()})+"\n",{flag:"wx",mode:0o600});
    } catch {
      try { if(Date.now()-(await stat(activePath)).mtimeMs>20*60*1000) { await unlink(activePath); await writeFile(activePath,JSON.stringify({mode:body.mode,objective:body.objective.trim(),status:"queued",steps:0,content_verified:false,started_at:new Date().toISOString()})+"\n",{flag:"wx",mode:0o600}); } else return new NextResponse("project already has an active run",{status:409}); }
      catch { return new NextResponse("project already has an active run",{status:409}); }
    }
    const child=spawn("python3",[path.join(process.cwd(),"orchestrator","project_runner.py"),"--project",body.project_id,"--mode",body.mode,"--objective",body.objective.trim()],{cwd:process.cwd(),env:process.env,stdio:"ignore",detached:true});
    child.once("error",()=>{ void unlink(activePath).catch(()=>{}); }); child.unref();
    return NextResponse.json({accepted:true},{status:202});
  }
  return new NextResponse("action must be create or run",{status:400});
}
