import { NextResponse } from "next/server";
import { access } from "node:fs/promises";

async function reachable(url: string) {
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(1_500) });
    return response.ok;
  } catch {
    return false;
  }
}

export async function GET() {
  const stateRoot = process.env.COUNCIL_TRAINING_DIR || "/home/ubuntu/.council/training-studio";
  const [gemma, qwen, council] = await Promise.all([
    reachable(process.env.GEMMA_HEALTH_URL || "http://127.0.0.1:8000/v1/models"),
    reachable(process.env.QWEN_HEALTH_URL || "http://127.0.0.1:8001/v1/models"),
    access(stateRoot).then(() => true).catch(() => false),
  ]);
  const authorized = Boolean(process.env.HIVE_STUDIO_TOKEN);
  const control = gemma && qwen && council && authorized;
  return NextResponse.json(
    { control, gemma, qwen, council, authorized, identity: control ? "local-origin" : "unverified-or-offline" },
    { status: control ? 200 : 503, headers: { "cache-control": "no-store" } },
  );
}
