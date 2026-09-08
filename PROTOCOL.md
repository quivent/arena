# Arena Protocol v2

Status: implemented in `orchestrator/training_runner.py`.

## Purpose

Produce measured capability improvement between an Architect (Qwen) and a
Governor (Gemma) without treating persuasive prose, model confidence, or a
single successful sample as evidence.

## Cycle contract

Each cycle has one state transition:

`HYPOTHESIS → EXERCISE → ARTIFACT → VERIFY → CRITIQUE → SCORE → MEMORY → MUTATE`

1. **Hypothesis** — a falsifiable prediction tied to the current weakest
   dimension.
2. **Exercise** — one bounded, distinct task with an explicit tool contract.
3. **Artifact** — the complete claimed output, never a description of omitted
   work.
4. **Verify** — deterministic checks establish whether required literals and
   byte-level evidence exist. Failure forces the measured score to zero.
5. **Critique** — Gemma returns all four rubric dimensions and one smallest
   justified mutation.
6. **Score** — correctness, transfer, self-repair, and evidence quality must
   each be numeric and within 0–100. Missing or malformed dimensions force zero.
7. **Memory** — an eligible lesson is provisional. Promotion requires a later,
   distinct scenario to pass deterministic verification with a measured score
   of at least 90. Rejected and provisional candidates remain auditable but do
   not enter promoted memory.
8. **Mutate** — only the smallest repair supported by the preceding evidence is
   carried into the next distinct scenario.

## Convergence

Success requires both:

- a four-score window containing three consecutive non-regressing transitions
  and a real gain from the window baseline; and
- a robust tail whose final three scores are all at least 95.

A model-emitted `STOP` is advisory. It cannot override these gates. A flat
high-scoring sequence is robust but is not growth.

## Failure semantics

- Missing artifact or deterministic evidence: score 0.
- Malformed/incomplete rubric: score 0.
- Tool/runtime failure: recorded as a failure, never converted to success.
- Two runtime failures: stop the bounded run for repair.
- Duplicate concurrent run: rejected by the Council process lock.
- Origin or gateway preflight failure: no run starts.
- Unverified infrastructure identity: no deployment occurs.

## Durable evidence

The canonical root is `~/.council/training-studio`:

- `runs/<run-id>/events.jsonl` — append-only run events;
- `runs/<run-id>/cycle-NN.json` — artifact, hash, verifier result, critique,
  dimensions, latency, score delta, and memory decision;
- `runs/<run-id>/summary.json` — trajectory and convergence result;
- `promoted-lessons.jsonl` — admitted evidence-backed memory only;
- `memory-candidates.jsonl` — provisional lessons awaiting transfer evidence;
- `hour-report.json` — aggregate metrics using protocol schema v2;
- `studio-runner.log` — durable process output and failures.

The Studio dashboard may serve a labeled historical snapshot when Council is
unavailable, but snapshot mode disables control and cannot claim live health.
Each run records a content-hash manifest and replication receipt. A same-disk
copy is not independent and cannot set `durable: true`; without a verified
second device or mounted object-store volume, the run remains explicitly local.

## Access and resource policy

- Gemma and Qwen stay isolated behind loopback gateways 8000 and 8001.
- Raw model/application ports are never public.
- Public users may inspect evidence but require the operator token to spend GPU
  time.
- Direct browser chat is disabled by default.
- The runner is singleton-locked and bounded to 1–12 cycles per request.
- The deployment gate pins an independently verified SSH host fingerprint.
