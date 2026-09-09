# Arena

Evidence-governed Gemma/Qwen training studio. Qwen executes bounded exercises,
Gemma critiques and scores them, and only evidence-backed lessons are preserved
under `~/.council/training-studio`.

A constrained Director selects the next capability from a bounded evidence
window. It can choose curriculum but cannot score artifacts, override the
deterministic verifier, promote memory, or stop a run. Set `DIRECTOR_GATEWAY`
and `DIRECTOR_MODEL` to add an OpenAI-compatible advisory model; unavailable or
invalid advice is recorded and falls back to a replayable deterministic choice.
The local launcher uses Qwen for this bounded advisory pass by default; its
choice is restricted to the Director's deterministic shortlist and it gains no
scoring, memory-promotion, verification, or stopping authority.

## Start locally

From any directory:

```sh
make -C ~/arena
```

Or, from the repository itself, simply run `make`. It installs missing npm
dependencies and starts Arena at `http://127.0.0.1:3460`. Use
`make PORT=4567` for another port; `make test`, `make build`, and `make lint`
run the corresponding checks.

## Local Arena — 128 GB Apple silicon

On an M-series Mac with at least 96 GB unified memory, one command starts the
complete private stack:

```sh
make local
```

To keep that stack attached to the Arena CLI and supervised by launchd across
terminal exits and crashes, install/start the persistent runner instead:

```sh
./arena runner start
./arena runner status
./arena runner logs
./arena runner restart
./arena runner stop
```

The runner admits Gemma and Qwen serially through the host-wide MLX memory
authority, warms each model before considering it resident, and stops the whole
stack if any child fails. A memory-policy refusal leaves the runner safely idle
instead of entering a launchd crash loop.

The first launch creates a project-local Python environment and downloads the
models through the resumable Hugging Face cache. Defaults are:

- Qwen architect: `mlx-community/Qwen3.8-27B-4bit`
- Gemma governor: `mlx-community/gemma-4-31B-it-qat-OptiQ-4bit`
- Qwen native MTP drafter: `mlx-community/Qwen3.8-27B-MTP-4bit`
- Gemma assistant drafter: `google/gemma-4-31B-it-qat-q4_0-unquantized-assistant`
- Raw MLX servers: loopback ports 8100 and 8101
- Allowlisted tool gateways: loopback ports 8000 and 8001
- Arena web app: `http://127.0.0.1:3460`
- Arena / Hive project work: `~/.arena/hive/projects`
- Council governor training, evaluations, candidate lessons, and promoted memory: `~/.council/arena`

Research, debate, consensus, algorithm specifications, and their hash-chained
proof receipts stay together under Arena / Hive. Governor training stays in
Council. Cross-links use stable IDs; neither tree writes through paths into the
other.

The two runtimes are deliberately isolated. Qwen uses MLX-VLM 0.6.8 for its
native MTP head; Gemma uses MLX-OptiQ 0.5.6 for Google's matching assistant
drafter. Each gateway executes one bounded training request at a time.
Override model IDs with `ARENA_QWEN_MODEL` or `ARENA_GEMMA_MODEL`.
Set `ARENA_REPLICA_DIR` to a directory on a genuinely separate mounted volume;
same-device copies are recorded but do not qualify a run as durable.

The local gateway never exposes a port beyond `127.0.0.1` and executes only the
six exact verification commands defined by the local curriculum. All other
model-proposed shell calls are refused.

## Local verification

```sh
npm ci
npm run build
npm run dev -- --hostname 127.0.0.1 --port 3460
```

When Council data is unavailable, `/api/runs` serves the packaged evidence
snapshot and the UI visibly disables model control. It must never describe a
snapshot as a live service.

## Deployment identity gate

Deployment is fail-closed after a host-key change. Obtain the H200 ED25519
fingerprint through an independent provider console or trusted provisioning
record, then run:

```sh
HIVE_EXPECTED_ED25519_SHA256='SHA256:...' scripts/deploy_verified.sh
```

The script scans the presented key, compares it byte-for-byte, pins that key for
both rsync and SSH, builds remotely, restarts the service, and checks the private
application endpoint. It never edits the user's global `known_hosts` file. It
also refuses to run a non-resumable package-manager install: dependencies must
already be provisioned through the workspace's resumable artifact workflow.

Raw model and application ports stay bound to loopback. Public HTTPS is restored
only after the origin identity and service are verified.

`/api/chat` is disabled unless `STUDIO_DIRECT_CHAT_ENABLED=1`; normal Studio
runs use `/api/training`, which preflights both gateways and holds an OS-level
Council lock. This prevents browser chat traffic or a server reload from creating
competing GPU workloads. Runner stdout/stderr is appended to
`~/.arena/logs/runner.log`. The persistent runner exposes the model tunnel only
after every local service is healthy and removes it before shutdown.

Public visitors can inspect evidence but cannot spend GPU time. Set a strong
`HIVE_STUDIO_TOKEN` in the service environment and enter it into the operator
field when launching a run. The key stays in browser memory, is sent only in the
authorization header over HTTPS, and is never included in exported evidence.
