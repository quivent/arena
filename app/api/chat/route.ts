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
  activeRequests++;
  try {
    const body = (await req.json()) as { lane?: string; messages?: unknown[] };
    if (body.lane !== 'qwen' && body.lane !== 'gemma') return new NextResponse('lane must be qwen or gemma', { status: 400 });
    if (!Array.isArray(body.messages) || body.messages.length < 1 || body.messages.length > 40) return new NextResponse('messages must contain 1–40 turns', { status: 400 });
    const encoded = JSON.stringify(body.messages);
    if (encoded.length > 120_000) return new NextResponse('training context exceeds 120 KB', { status: 413 });
    const lane = body.lane;
    const endpoint = lane === 'qwen'
      ? (process.env.QWEN_GATEWAY || 'http://127.0.0.1:8001/v1/chat/completions')
      : (process.env.GEMMA_GATEWAY || 'http://127.0.0.1:8000/v1/chat/completions');
    let upstream: Response;
    try {
      upstream = await fetch(endpoint, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ model: 'governor', messages: body.messages, temperature: lane === 'qwen' ? 0.35 : 0, max_tokens: 2400, stream: false }),
        signal: AbortSignal.timeout(360_000),
      });
    } catch (error) {
      const timedOut = error instanceof Error && error.name === 'TimeoutError';
      return new NextResponse(timedOut ? 'gateway timed out' : 'gateway unavailable', { status: timedOut ? 504 : 503 });
    }
    const text = await upstream.text();
    if (!upstream.ok) return new NextResponse(text.slice(0, 4_000), { status: upstream.status });
    const data = JSON.parse(text);
    const content = data?.choices?.[0]?.message?.content;
    if (typeof content !== 'string' || !content.trim()) return new NextResponse('gateway returned no model content', { status: 502 });
    return NextResponse.json({ content, governor: data?.governor || null });
  } finally {
    activeRequests--;
  }
}
