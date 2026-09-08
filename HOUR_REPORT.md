# Arena — supervised evolution report

Window started: 2026-09-08 21:11 UTC

## Measured result

- 60 scored cycles across 11 durable runs before origin loss
- Score range: 0–100; mean: 90.28
- 48 cycles scored at least 95
- 3 honest zero-score cycles exposed invalid repeated tool calls
- 2 timeouts were recorded as failures, never promoted as success
- Median complete cycle latency: 12,143 ms
- Strict stable-growth run: `tool-use-autonomy-20260908T214945Z`
- Strict run trajectory: `98, 100, 96, 98, 100, 100`
- 59 distinct evidence-backed lesson records

## Demonstrated evolution

1. Repeated shell calls without `cmd` scored 0.
2. Exact tool contracts produced recovery from 0 to 90.
3. Full-artifact prompt carryover was replaced by hash-linked compact lessons.
4. A claimed-but-omitted evidence ledger scored 84.
5. Requiring the literal ledger improved the identical task class to 100.
6. A misspelled service name scored 70.
7. Subsequent public-route and cross-layer tests scored 100.
8. Temporal, missing-sample, contradictory-signal, malformed-JSON, negative-port, TLS, and cross-gateway transfer curricula were completed.

## Product and orchestration improvements

- Standalone Arena package and production service
- Separate Gemma/Qwen gateway routing through 8000 and 8001
- Evidence runner with bounded scenarios, strict dimensions, compact memory transfer, honest failure handling, and robust convergence rules
- Durable per-cycle artifacts, hashes, append-only events, promoted lessons, and aggregate reports under `.council/training-studio`
- Studio run-summary API
- Same-origin request enforcement and two-request concurrency ceiling
- Public application remained behind Caddy; raw ports remained private

## Containment incident

After 11 clean stability samples, the origin became unreachable. When SSH returned, all host keys differed from the verified H200 identity. HTTPS remained unavailable. The public DNS A record was removed rather than accepting the unverified host. The original known-host keys remain intact.

Do not reconnect or redeploy until the infrastructure provider independently confirms the new H200 address or fingerprints.
