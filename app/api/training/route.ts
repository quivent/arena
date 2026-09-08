import { NextRequest, NextResponse } from "next/server";
import { spawn, type ChildProcess } from "node:child_process";
import { access } from "node:fs/promises";
import { closeSync, openSync } from "node:fs";
import path from "node:path";
import { timingSafeEqual } from "node:crypto";

let active: ChildProcess | null = null;
let lastRunId: string | null = null;
let lastExitCode: number | null = null;
const stateRoot = process.env.COUNCIL_TRAINING_DIR || "/home/ubuntu/.council/training-studio";

function sameOrigin(req: NextRequest) {
  const origin = req.headers.get("origin");
  if (!origin) return true;
  try { return new URL(origin).host === req.headers.get("host"); } catch { return false; }
}

function authorized(req: NextRequest) {
  const expected = process.env.HIVE_STUDIO_TOKEN;
  const supplied = req.headers.get("authorization")?.replace(/^Bearer\s+/i, "");
  if (!expected || !supplied) return false;
  const left = Buffer.from(expected);
  const right = Buffer.from(supplied);
  return left.length === right.length && timingSafeEqual(left, right);
}

async function preflight() {
  try {
    const probes = await Promise.all([
      fetch(process.env.GEMMA_HEALTH_URL || "http://127.0.0.1:8000/v1/models", { signal: AbortSignal.timeout(1_500) }),
      fetch(process.env.QWEN_HEALTH_URL || "http://127.0.0.1:8001/v1/models", { signal: AbortSignal.timeout(1_500) }),
      access(stateRoot).then(() => true),
    ]);
    return probes[0].ok && probes[1].ok && probes[2] === true;
  } catch { return false; }
}

export async function GET() {
  return NextResponse.json({ running: active !== null, run_id: lastRunId, exit_code: lastExitCode });
}

export async function POST(req: NextRequest) {
  if (!sameOrigin(req)) return new NextResponse("cross-origin training requests are refused", { status: 403 });
  if (!process.env.HIVE_STUDIO_TOKEN) return new NextResponse("training control is not configured", { status: 503 });
  if (!authorized(req)) return new NextResponse("training authorization required", { status: 401 });
  if (active) return NextResponse.json({ running: true, run_id: lastRunId }, { status: 409 });
  if (!(await preflight())) return new NextResponse("training control unavailable: gateways or Council state failed preflight", { status: 503 });
  const body = (await req.json()) as { mission?: unknown; cycles?: unknown };
  if (typeof body.mission !== "string" || !body.mission.trim() || body.mission.length > 1_200) return new NextResponse("mission must contain 1–1200 characters", { status: 400 });
  if (!Number.isInteger(body.cycles) || Number(body.cycles) < 1 || Number(body.cycles) > 12) return new NextResponse("cycles must be an integer from 1–12", { status: 400 });
  const runId = `studio-${new Date().toISOString().replaceAll(/[-:.]/g, "").replace("Z", "Z")}`;
  const runner = path.join(process.cwd(), "orchestrator", "training_runner.py");
  lastRunId = runId;
  lastExitCode = null;
  const logFd = openSync(path.join(stateRoot, "studio-runner.log"), "a");
  active = spawn("python3", [runner, "--cycles", String(body.cycles), "--run-id", runId, "--mission", body.mission.trim()], {
    cwd: process.cwd(),
    env: process.env,
    stdio: ["ignore", logFd, logFd],
  });
  closeSync(logFd);
  active.once("exit", (code) => { lastExitCode = code; active = null; });
  active.once("error", () => { lastExitCode = 127; active = null; });
  return NextResponse.json({ running: true, run_id: runId }, { status: 202 });
}
