import { NextRequest, NextResponse } from "next/server";
import { timingSafeEqual } from "node:crypto";
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import { spawn } from "node:child_process";
import path from "node:path";
import { arenaRoot, studioToken } from "../local-config";

const root=path.join(arenaRoot(),"hive","discourse");
const defaults={frequency:"manual",depth:"standard",breadth:"balanced",models:"both",formation:"dialectic",agentic:"off",paused:false,last_run_at:null,next_due:null};
const allowed={frequency:new Set(["manual","15_minutes","hourly","six_hours","daily"]),depth:new Set(["brief","standard","deep"]),breadth:new Set(["focused","balanced","expansive"]),models:new Set(["qwen","gemma","both"]),formation:new Set(["solo","dialectic","parallel","relay","council"]),agentic:new Set(["off","governed"])};
async function load<T>(file:string,fallback:T):Promise<T>{try{return JSON.parse(await readFile(file,"utf8"));}catch{return fallback;}}
async function atomic(file:string,value:unknown){const temporary=file+`.${process.pid}.tmp`;await writeFile(temporary,JSON.stringify(value,null,2)+"\n",{mode:0o600});await rename(temporary,file);}
function sameOrigin(req:NextRequest){const origin=req.headers.get("origin");if(!origin)return true;try{return new URL(origin).host===req.headers.get("host");}catch{return false;}}
async function authorized(req:NextRequest){const expected=await studioToken(),supplied=req.headers.get("authorization")?.replace(/^Bearer\s+/i,"");if(!expected||!supplied)return false;const a=Buffer.from(expected),b=Buffer.from(supplied);return a.length===b.length&&timingSafeEqual(a,b);}
function launch(action:"generate"|"run-next"){const child=spawn("python3",[path.join(process.cwd(),"orchestrator","discourse_runner.py"),"--action",action],{cwd:process.cwd(),env:process.env,detached:true,stdio:"ignore"});child.unref();}

export async function GET(){await mkdir(path.join(root,"runs"),{recursive:true,mode:0o700});const config={...defaults,...await load(path.join(root,"config.json"),{})};const queue=await load<unknown[]>(path.join(root,"queue.json"),[]);return NextResponse.json({config,queue},{headers:{"cache-control":"no-store"}});}
export async function POST(req:NextRequest){
  if(!sameOrigin(req))return new NextResponse("cross-origin refused",{status:403});if(!(await authorized(req)))return new NextResponse("operator authorization required",{status:401});
  await mkdir(path.join(root,"runs"),{recursive:true,mode:0o700});const body=await req.json() as Record<string,unknown>;
  if(body.action==="configure"){
    const current={...defaults,...await load(path.join(root,"config.json"),{})};
    for(const key of Object.keys(allowed) as Array<keyof typeof allowed>){if(body[key]!==undefined){if(typeof body[key]!=="string"||!allowed[key].has(body[key] as string))return new NextResponse(`invalid ${key}`,{status:400});current[key]=body[key] as never;}}
    if(body.paused!==undefined){if(typeof body.paused!=="boolean")return new NextResponse("paused must be boolean",{status:400});current.paused=body.paused;}
    if(current.models!=="both"&&!["solo","parallel"].includes(current.formation))return new NextResponse("single-model usage supports solo or parallel formation",{status:400});
    await atomic(path.join(root,"config.json"),current);return NextResponse.json({config:current});
  }
  if(body.action==="generate"){launch("generate");return NextResponse.json({accepted:true},{status:202});}
  if(body.action==="run-next"){launch("run-next");return NextResponse.json({accepted:true},{status:202});}
  return new NextResponse("invalid action",{status:400});
}
