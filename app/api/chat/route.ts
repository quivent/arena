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
  const abort = new AbortController();
  const timeout = setTimeout(() => abort.abort(), 360_000);
  const onAbort = () => abort.abort();
  req.signal.addEventListener('abort', onAbort, { once: true });
  let cancelled = false;
  const stream = new ReadableStream({
    async start(controller) {
      const emit = (event: Record<string, unknown>) => { if (!cancelled) controller.enqueue(encoder.encode(`${JSON.stringify(event)}\n`)); };
      const started = Date.now();
      emit({ type: 'activity', stage: 'queued', label: `${lane} request accepted` });
      let upstream: Response;
    try {
      upstream = await fetch(endpoint, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ model: 'governor', messages: body.messages, temperature: lane === 'qwen' ? 0.35 : 0, max_tokens: 2400, stream: true, arena_agentic: true }),
        signal: abort.signal,
      });
      emit({ type: 'activity', stage: 'connected', label: 'model gateway connected', elapsed_ms: Date.now() - started });
      if (!upstream.ok) throw new Error(`gateway returned ${upstream.status}`);
      if (!upstream.headers.get('content-type')?.includes('text/event-stream')) {
        const data = await upstream.json() as { choices?: Array<{message?:{content?:string}}>; governor?:unknown };
        const content = data?.choices?.[0]?.message?.content;
        if (typeof content !== 'string' || !content.trim()) throw new Error('gateway returned no model content');
        emit({ type: 'delta', content });
        emit({ type: 'done', elapsed_ms: Date.now() - started, governor: data?.governor || null });
      } else {
        if (!upstream.body) throw new Error('gateway stream unavailable');
        const reader = upstream.body.getReader(); const decoder = new TextDecoder();
        let buffer = ''; let completed = false; let contentSeen = false;
        try {
          while (!completed) {
            const { done, value } = await reader.read();
            buffer += decoder.decode(value, { stream: !done });
            // Normalize CRLF after concatenating, including a CR/LF split across reads.
            buffer = buffer.replaceAll('\r\n', '\n');
            let boundary: number;
            while ((boundary = buffer.indexOf('\n\n')) >= 0) {
              const frame = buffer.slice(0, boundary); buffer = buffer.slice(boundary + 2);
              const data = frame.split('\n').filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart()).join('\n');
              if (!data) continue;
              const event = JSON.parse(data);
              if (event.type === 'error') throw new Error(event.message || 'gateway stream failed');
              if (event.type === 'delta' && typeof event.content === 'string') contentSeen ||= Boolean(event.content.trim());
              if (event.type === 'done') {
                if (!contentSeen) throw new Error('gateway returned no model content');
                completed = true;
              }
              if (['activity', 'delta', 'done'].includes(event.type)) emit({ ...event, elapsed_ms: Date.now() - started });
              if (completed) break;
            }
            if (done) break;
          }
          if (!completed) throw new Error('gateway stream ended before completion');
        } finally { await reader.cancel(); }
      }
    } catch (error) {
      emit({ type: 'error', message: error instanceof Error ? error.message : 'gateway unavailable' });
    } finally {
      clearTimeout(timeout);
      req.signal.removeEventListener('abort', onAbort);
      activeRequests--;
      if (!cancelled) controller.close();
    }
    },
    cancel() { cancelled = true; abort.abort(); },
  });
  return new Response(stream, { headers: { 'content-type': 'application/x-ndjson; charset=utf-8', 'cache-control': 'no-cache, no-transform', 'x-accel-buffering': 'no' } });
}
