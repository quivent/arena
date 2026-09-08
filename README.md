# Arena

Evidence-governed Gemma/Qwen training studio. Qwen executes bounded exercises,
Gemma critiques and scores them, and only evidence-backed lessons are preserved
under `~/.council/training-studio`.

## Start locally

From any directory:

```sh
make -C ~/arena
```

Or, from the repository itself, simply run `make`. It installs missing npm
dependencies and starts Arena at `http://127.0.0.1:3460`. Use
`make PORT=4567` for another port; `make test`, `make build`, and `make lint`
run the corresponding checks.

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
`~/.council/training-studio/studio-runner.log`.

Public visitors can inspect evidence but cannot spend GPU time. Set a strong
`HIVE_STUDIO_TOKEN` in the service environment and enter it into the operator
field when launching a run. The key stays in browser memory, is sent only in the
authorization header over HTTPS, and is never included in exported evidence.
