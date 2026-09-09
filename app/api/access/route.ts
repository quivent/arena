import { NextRequest, NextResponse } from "next/server";
import { timingSafeEqual } from "node:crypto";
import { studioToken } from "../local-config";

const denied=()=>NextResponse.json({authorized:false},{status:401,headers:{"cache-control":"no-store"}});
export async function POST(req:NextRequest){
  const origin=req.headers.get("origin");
  if(origin){try{if(new URL(origin).host!==req.headers.get("host"))return denied();}catch{return denied();}}
  const expected=await studioToken();const supplied=req.headers.get("authorization")?.match(/^Bearer\s+(.+)$/i)?.[1]||"";
  if(!expected||!supplied)return denied();
  const a=Buffer.from(expected),b=Buffer.from(supplied);const authorized=a.length===b.length&&timingSafeEqual(a,b);
  return authorized?NextResponse.json({authorized:true},{headers:{"cache-control":"no-store"}}):denied();
}
