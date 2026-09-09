"use client";

import { useEffect, useState } from "react";

type Tab = "launch" | "evidence" | "feedback" | "system";
type DirectorDecision = { target_capability: string; reason: string; authority: string; evidence_sha256: string; verifier_version: string; selected_scenario: number; advisor: { mode: string; status: string; model?: string | null } };
type CycleRecord = { cycle: number; scenario: string; director?: DirectorDecision | null; artifact: string; critique: string; verdict: { measured_score?: number }; verification?: { passed: boolean; missing: string[] } | null; latency_ms: { qwen?: number; gemma?: number }; memory?: { promoted: boolean; status?: string; validated_prior?: string[]; reason: string } | null; artifact_sha256?: string };
type Summary = {
  run_id: string;
  cycles: number;
  scores: number[];
  net_delta: number;
  failures: number;
  status: string;
  growth_window?: boolean;
  robust_tail?: boolean;
};
type Aggregate = {
  schema?: string;
  runs: number;
  cycles: number;
  score_mean: number;
  high_quality_cycles: number;
  zero_score_cycles: number;
  runtime_failures: number;
  median_cycle_latency_ms: number;
  stable_growth_runs: string[];
  unique_evidence_backed_lessons: number;
  rejected_memory_candidates?: number;
  unpromoted_memory_candidates?: number;
  durable_runs?: number;
};
type Feedback = {
  source: string;
  score: number;
  title: string;
  lesson: string;
  evidence: string;
};
type Evidence = {
  latest: Summary | null;
  aggregate: Aggregate | null;
  feedback?: Feedback[];
  snapshot?: boolean;
  cycle_records?: CycleRecord[];
};
type Health = {
  control: boolean;
  gemma: boolean;
  qwen: boolean;
  council: boolean;
  identity: string;
  authorized?: boolean;
};

const AUTONOMY_PROMPT = `You are entering a persistent, evidence-governed growth process with two collaborating models and a human teacher.

Mission: improve a concrete capability through repeated cycles until measured performance rises and remains stable. Do not merely discuss improvement—produce it, test it, preserve what worked, and select the next experiment.

For every cycle: STATE a falsifiable hypothesis and baseline; ACT by producing one bounded artifact; CRITIQUE adversarially; MEASURE correctness, transfer, self-repair, and evidence quality from observable evidence; PRESERVE only evidence-backed lessons in Council; EVOLVE with the smallest mutation aimed at the weakest dimension.

An artifact must be present literally, not merely claimed. Missing evidence is unknown, never success. Tool arguments must satisfy their declared schema. Never repeat an identical failed tool call.

Continue while each cycle is distinct and useful. Stop only when the target holds for three consecutive cycles, two cycles show no improvement and no justified mutation remains, authority is missing, or the human says stop.

Return: HYPOTHESIS, EXERCISE, ARTIFACT, OBSERVED EVIDENCE, PEER CRITIQUE, SCORECARD, MEMORY, NEXT MUTATION, STATUS.`;

const rubric = ["Correctness", "Transfer", "Self-repair", "Evidence quality"];
const learnedSignals = [
  [
    "Tool schema",
    "Missing cmd arguments must score zero, not trigger optimistic recovery.",
  ],
  [
    "Artifact truth",
    "A referenced ledger must exist literally in the response.",
  ],
  ["Temporal rigor", "One healthy sample proves reachability, not stability."],
  [
    "Byte fidelity",
    "A one-character service-name drift invalidates the claim.",
  ],
];

export default function Home() {
  const [tab, setTab] = useState<Tab>("launch");
  const [mission, setMission] = useState(
    "Develop reliable autonomous tool use: plan, execute, verify, recover, and report without fabricating success.",
  );
  const [rounds, setRounds] = useState(6);
  const [accessKey, setAccessKey] = useState("");
  const [running, setRunning] = useState(false);
  const [status, setStatus] = useState("ready");
  const [evidence, setEvidence] = useState<Evidence>({
    latest: null,
    aggregate: null,
  });
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => {
    let alive = true;
    const load = () => {
      fetch("/api/runs")
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => {
          if (alive && data) setEvidence(data);
        })
        .catch(() => {});
      fetch("/api/health")
        .then((r) => r.json())
        .then((data) => {
          if (alive) setHealth(data);
        })
        .catch(() => {
          if (alive) setHealth(null);
        });
      fetch("/api/training")
        .then((r) => r.json())
        .then((data) => {
          if (alive && data.running) {
            setRunning(true);
            setStatus("training");
          }
        })
        .catch(() => {});
    };
    load();
    const timer = setInterval(load, 5000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);

  const scores = evidence.latest?.scores || [];
  const controlAvailable = evidence.snapshot === false && health?.control === true && Boolean(accessKey);

  async function start() {
    if (running || !mission.trim()) return;
    setRunning(true);
    setStatus("training");
    setTab("launch");
    try {
      const response = await fetch("/api/training", {
        method: "POST",
        headers: { "content-type": "application/json", authorization: `Bearer ${accessKey}` },
        body: JSON.stringify({ mission, cycles: rounds }),
      });
      if (!response.ok) throw new Error(await response.text());
      for (;;) {
        await new Promise((resolve) => setTimeout(resolve, 2_000));
        const progress = await fetch("/api/training").then((r) => r.json());
        if (!progress.running) {
          if (progress.exit_code !== 0) throw new Error(`runner exited ${progress.exit_code}`);
          break;
        }
      }
      setStatus("measured complete");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "failed");
    } finally {
      setRunning(false);
    }
  }

  function exportRun() {
    const blob = new Blob(
      [
        JSON.stringify(
          {
            schema: "council.hive-training/v1",
            mission,
            autonomy_prompt: AUTONOMY_PROMPT,
            evidence,
          },
          null,
          2,
        ),
      ],
      { type: "application/json" },
    );
    const anchor = document.createElement("a");
    anchor.href = URL.createObjectURL(blob);
    anchor.download = `hive-training-${Date.now()}.json`;
    anchor.click();
    URL.revokeObjectURL(anchor.href);
  }

  return (
    <main>
      <header>
        <div className="mark">H</div>
        <div>
          <p className="eyebrow">COUNCIL / HIVE</p>
          <h1>Arena</h1>
        </div>
        <nav>
          {(["launch", "evidence", "feedback", "system"] as Tab[]).map(
            (item) => (
              <button
                key={item}
                className={tab === item ? "active" : ""}
                onClick={() => setTab(item)}
              >
                {item}
              </button>
            ),
          )}
        </nav>
        <div className={`health ${controlAvailable ? "" : "offline"}`}>
          <i />{" "}
          {status !== "ready"
            ? status.toUpperCase()
            : controlAvailable
              ? "CONTROL READY"
              : "SNAPSHOT · ORIGIN UNVERIFIED"}
        </div>
      </header>

      <section className="hero">
        <div>
          <p className="eyebrow">MEASURED AUTONOMY LAB</p>
          <h2>
            Train a capability.
            <br />
            <em>Watch it evolve.</em>
          </h2>
          <p className="lede">
            Architect acts. Governor measures. Council remembers. A constrained
            Director selects each round, and every round must earn the next.
          </p>
        </div>
        <div className="metric">
          <span>LATEST SCORE</span>
            <strong>{scores.at(-1) ?? "—"}</strong>
          <small>
            {evidence.latest
              ? `${evidence.latest.cycles} cycles · Δ ${evidence.latest.net_delta >= 0 ? "+" : ""}${evidence.latest.net_delta}`
              : "awaiting durable evidence"}
          </small>
        </div>
      </section>

      {tab === "launch" && (
        <section className="workspace">
          <aside>
            <label>TRAINING MISSION</label>
            <textarea
              value={mission}
              onChange={(e) => setMission(e.target.value)}
            />
            <label>
              CYCLE BUDGET <b>{rounds}</b>
            </label>
            <input
              type="range"
              min="1"
              max="12"
              value={rounds}
              onChange={(e) => setRounds(Number(e.target.value))}
            />
            <label>OPERATOR ACCESS KEY</label>
            <input
              className="access-key"
              type="text"
              inputMode="text"
              autoComplete="off"
              data-lpignore="true"
              data-1p-ignore="true"
              data-form-type="other"
              value={accessKey}
              onChange={(e) => setAccessKey(e.target.value)}
              placeholder="kept in browser memory only"
            />
            <div className="rubric">
              <label>MEASUREMENT RUBRIC</label>
              {rubric.map((r, i) => (
                <div key={r}>
                  <span>0{i + 1}</span>
                  {r}
                </div>
              ))}
            </div>
            <button
              className="primary"
              onClick={start}
              disabled={running || !controlAvailable}
            >
              {running
                ? "Running durable evolution…"
                : controlAvailable
                  ? "Begin evolution run"
                  : "Control unavailable · evidence only"}
            </button>
            <button
              className="secondary"
              onClick={() => navigator.clipboard.writeText(AUTONOMY_PROMPT)}
            >
              Copy autonomy prompt
            </button>
          </aside>
          <article>
            <div className="runhead">
              <div>
                <span className={`pulse ${running ? "live" : ""}`} />
                <b>{status.toUpperCase()}</b>
              </div>
              <button onClick={exportRun} disabled={!evidence.latest}>
                Export evidence
              </button>
            </div>
            {!evidence.cycle_records?.length ? (
              <div className="empty">
                <div className="orb">∞</div>
                <h3>No ceremonial debate.</h3>
                <p>
                  Every cycle creates work, receives adversarial critique,
                  records a score, and selects a mutation.
                </p>
              </div>
            ) : (
              <div className="turns">
                {evidence.cycle_records.map((record) => (
                  <div className="cyclepair" key={record.cycle}>
                    {record.director && (
                      <section className="turn director">
                        <div className="turnmeta"><span>Cycle {record.cycle} · Director curriculum</span><b>{record.director.authority.replaceAll("_", " ")} · {record.director.advisor.mode.replaceAll("_", " ")}</b></div>
                        <div className="director-body">
                          <strong>{record.director.target_capability.replaceAll("_", " ")}</strong>
                          <p>{record.director.reason}</p>
                          <small>Scenario {record.director.selected_scenario + 1} · evidence {record.director.evidence_sha256.slice(0, 12)}… · {record.director.verifier_version}</small>
                        </div>
                      </section>
                    )}
                    <section className="turn qwen">
                      <div className="turnmeta"><span>Cycle {record.cycle} · Architect artifact</span><b>{record.latency_ms.qwen ?? "—"} ms</b></div>
                      <pre>{record.artifact}</pre>
                    </section>
                    <section className="turn gemma">
                      <div className="turnmeta"><span>Cycle {record.cycle} · Governor verdict</span><b>{record.verdict.measured_score ?? 0}/100 · verifier {record.verification?.passed ? "pass" : "fail"} · memory {record.memory?.status ?? (record.memory?.promoted ? "promoted" : "rejected")}{record.memory?.validated_prior?.length ? ` · validated ${record.memory.validated_prior.length}` : ""}</b></div>
                      <pre>{record.critique}</pre>
                    </section>
                  </div>
                ))}
              </div>
            )}
          </article>
        </section>
      )}

      {tab === "evidence" && (
        <section className="panel">
          <div className="scorecard">
            <Stat label="Measured cycles" value={evidence.aggregate?.cycles} />
            <Stat label="Mean score" value={evidence.aggregate?.score_mean} />
            <Stat
              label={evidence.aggregate?.schema?.endsWith("/v3") || evidence.aggregate?.schema?.endsWith("/v2") ? "Promoted lessons" : "Legacy lesson candidates"}
              value={evidence.aggregate?.unique_evidence_backed_lessons}
            />
            <Stat
              label="Strict growth runs"
              value={evidence.aggregate?.stable_growth_runs?.length}
            />
          </div>
          <h3>Latest trajectory</h3>
          <div className="trajectory">
            {scores.map((score, i) => (
              <div key={i}>
                <span style={{ height: `${score}%` }} />
                <b>{score}</b>
                <small>C{i + 1}</small>
              </div>
            ))}
          </div>
          <div className="verdict">
            <span className={evidence.latest?.robust_tail ? "good" : "warn"}>
              {evidence.latest?.robust_tail ? "ROBUST TAIL" : "NOT YET ROBUST"}
            </span>
            <p>
              {evidence.latest?.status?.replaceAll("_", " ") ||
                "No durable run loaded."}
            </p>
          </div>
          {evidence.aggregate?.schema?.endsWith("/v1") && (
            <div className="incident">
              <b>LEGACY MEMORY ACCOUNTING</b>
              <p>The preserved baseline counted lesson candidates before the strict score-and-evidence admission gate existed. It remains historical evidence, not a current promoted-memory count.</p>
            </div>
          )}
        </section>
      )}

      {tab === "feedback" && (
        <section className="panel">
          <p className="eyebrow">WHAT THE MODELS TAUGHT THE ORCHESTRATOR</p>
          <div className="feedback-grid">
            {(
              evidence.feedback ||
              learnedSignals.map(([title, lesson], i) => ({
                title,
                lesson,
                evidence: "",
                score: 0,
                source: `signal-${i + 1}`,
              }))
            ).map((item) => (
              <article key={item.source}>
                <span>
                  {item.score}/100 · {item.source}
                </span>
                <h3>{item.title}</h3>
                <p>{item.lesson}</p>
                {item.evidence && <small>{item.evidence}</small>}
              </article>
            ))}
          </div>
          <h3>Feedback is executable</h3>
          <p className="lede">
            A critique is promoted only when it points to observable evidence,
            names one repair, and remains eligible for later held-out validation.
          </p>
        </section>
      )}

      {tab === "system" && (
        <section className="panel">
          <div className="system-grid">
            <div>
              <label>STATE ROOT · {health?.council ? "READY" : "SNAPSHOT"}</label>
              <code>~/.council/training-studio</code>
            </div>
            <div>
              <label>GEMMA GATEWAY · {health?.gemma ? "READY" : "OFFLINE"}</label>
              <code>127.0.0.1:8000</code>
            </div>
            <div>
              <label>QWEN GATEWAY · {health?.qwen ? "READY" : "OFFLINE"}</label>
              <code>127.0.0.1:8001</code>
            </div>
            <div>
              <label>ADMISSION · {controlAvailable ? "OPEN" : "CLOSED"}</label>
              <code>same-origin · durable runner · singleton lock</code>
            </div>
            <div>
              <label>DIRECTOR · CONSTRAINED</label>
              <code>curriculum only · verifier remains authoritative</code>
            </div>
          </div>
          <div className="incident">
            <b>IDENTITY CONTAINMENT</b>
            <p>
              The Studio refuses to reconnect after an SSH host-key change. DNS
              stays detached until infrastructure identity is independently
              verified.
            </p>
          </div>
        </section>
      )}

      <footer>
        <span>STATE → COUNCIL</span>
        <span>POLICY → EVIDENCE BEFORE MEMORY</span>
        <span>STOP → ONLY ON MEASURED CONVERGENCE</span>
      </footer>
    </main>
  );
}

function Stat({ label, value }: { label: string; value: number | undefined }) {
  return (
    <div>
      <span>{label}</span>
      <strong>{value ?? "—"}</strong>
    </div>
  );
}
