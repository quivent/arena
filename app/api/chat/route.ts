import { NextRequest, NextResponse } from 'next/server';
import { timingSafeEqual } from 'node:crypto';
import { directChatEnabled, studioToken } from '../local-config';

let activeRequests = 0;
const maxConcurrentRequests = 2;

export async function POST(req: NextRequest) {
  if (!directChatEnabled()) return new NextResponse("direct chat is disabled; use the durable training endpoint", { status: 403 });
  const expected = await studioToken();
  const supplied = req.headers.get('authorization')?.replace(/^Bearer\s+/i, '');
  if (!expected || !supplied) return new NextResponse('operator authorization required', { status: 401 });
  const expectedBytes = Buffer.from(expected); const suppliedBytes = Buffer.from(supplied);
  if (expectedBytes.length !== suppliedBytes.length || !timingSafeEqual(expectedBytes, suppliedBytes)) return new NextResponse('operator authorization required', { status: 401 });
  const origin = req.headers.get('origin');
  const host = req.headers.get('host');
  if (origin) {
    try {
      if (new URL(origin).host !== host) return new NextResponse('cross-origin training requests are refused', { status: 403 });
    } catch {
      return new NextResponse('invalid origin', { status: 400 });
    }
  }
  if (activeRequests >= maxConcurrentRequests) return new NextResponse('training capacity is busy', { status: 429, headers: { 'retry-after': '10' } });
  const body = (await req.json()) as { lane?: string; messages?: unknown[] };
    if (body.lane !== 'qwen' && body.lane !== 'gemma') return new NextResponse('lane must be qwen or gemma', { status: 400 });
    if (!Array.isArray(body.messages) || body.messages.length < 1 || body.messages.length > 40) return new NextResponse('messages must contain 1–40 turns', { status: 400 });
    const encoded = JSON.stringify(body.messages);
    if (encoded.length > 120_000) return new NextResponse('training context exceeds 120 KB', { status: 413 });
  const lane = body.lane;
    const endpoint = lane === 'qwen'
      ? (process.env.QWEN_GATEWAY || 'http://127.0.0.1:8001/v1/chat/completions')
      : (process.env.GEMMA_GATEWAY || 'http://127.0.0.1:8000/v1/chat/completions');
  activeRequests++;
  const encoder = new TextEncoder();
  const stream = new ReadableStream({
    async start(controller) {
      const emit = (event: Record<string, unknown>) => controller.enqueue(encoder.encode(`${JSON.stringify(event)}\n`));
      const started = Date.now();
      emit({ type: 'activity', stage: 'queued', label: `${lane} request accepted` });
      const heartbeat = setInterval(() => emit({ type: 'activity', stage: 'inference', label: `${lane} is reasoning`, elapsed_ms: Date.now() - started }), 3000);
      let upstream: Response;
    try {
      upstream = await fetch(endpoint, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ model: 'governor', messages: body.messages, temperature: lane === 'qwen' ? 0.35 : 0, max_tokens: 2400, stream: false, arena_agentic: true }),
        signal: AbortSignal.timeout(360_000),
      });
      emit({ type: 'activity', stage: 'connected', label: 'model gateway connected', elapsed_ms: Date.now() - started });
      const text = await upstream.text();
      if (!upstream.ok) throw new Error(text.slice(0, 4_000) || `gateway returned ${upstream.status}`);
      const data = JSON.parse(text);
      const content = data?.choices?.[0]?.message?.content;
      if (typeof content !== 'string' || !content.trim()) throw new Error('gateway returned no model content');
      clearInterval(heartbeat);
      emit({ type: 'activity', stage: 'responding', label: 'response streaming', elapsed_ms: Date.now() - started });
      for (const part of content.match(/[\s\S]{1,48}/g) || []) {
        emit({ type: 'delta', content: part });
        await new Promise((resolve) => setTimeout(resolve, 8));
      }
      emit({ type: 'done', elapsed_ms: Date.now() - started, governor: data?.governor || null });
    } catch (error) {
      clearInterval(heartbeat);
      emit({ type: 'error', message: error instanceof Error ? error.message : 'gateway unavailable' });
    } finally {
      activeRequests--;
      controller.close();
    }
    },
  });
  return new Response(stream, { headers: { 'content-type': 'application/x-ndjson; charset=utf-8', 'cache-control': 'no-cache, no-transform', 'x-accel-buffering': 'no' } });
}
