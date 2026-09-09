"use client";

import { useEffect, useState, type FormEvent, type ReactNode } from "react";

type Tab = "discourse" | "projects" | "corpus" | "training" | "models" | "battle" | "gemma" | "qwen" | "proof" | "system";
type ChatMessage = { role: "user" | "assistant"; content: string };
type ChatActivity = { stage: string; label: string; elapsed_ms?: number };
type Finding = { source: string; score: number; title: string; lesson: string; evidence: string };
type ProjectRun = { run_id: string; mode: string; objective: string; status: string; steps: number; chain_head?: string; final_artifact?: string; content_verified: boolean };
type ArenaProject = { id: string; title: string; created_at: string; latest?: ProjectRun | null };
type DiscourseConfig = { frequency:string; depth:string; breadth:string; models:string; formation:string; agentic:string; paused:boolean; next_due?:string|null };
type DiscourseTurn = { step:number; role:string; output:string; latency_ms:number; chain_hash:string };
type DiscourseTopic = { id:string; title:string; question:string; why:string; track?:string; status:string; created_at:string; steps?:number; current_step?:number|null; current_role?:string|null; turns?:DiscourseTurn[]; final_artifact?:string; content_verified:boolean; configuration?:Partial<DiscourseConfig> };
type DirectorDecision = { target_capability: string; reason: string; authority: string; evidence_sha256: string; verifier_version: string; selected_scenario: number; advisor: { mode: string; status: string; model?: string | null } };
type CycleRecord = { evaluator_score?:number|null; cycle: number; scenario: string; director?: DirectorDecision | null; artifact: string; critique: string; verdict: { measured_score?: number; correctness?:number; transfer?:number; self_repair?:number; evidence_quality?:number; lesson?:string; next_mutation?:string }; verification?: { passed: boolean; missing: string[] } | null; latency_ms: { qwen?: number; gemma?: number }; memory?: { promoted: boolean; status?: string; validated_prior?: string[]; reason: string } | null; artifact_sha256?: string };
type Summary = {
  mission?: string;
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
type Evidence = {
  runs?: Array<{run_id:string;mission:string;status:string;cycles:number;updated_at:string}>;
  progress?: {run_id:string;mission:string;phase:string;cycle:number;budget:number;updated_at:string;scenario?:string;artifact?:string;critique?:string;status:string;failures?:Array<{cycle:number;at:string;error:string}>} | null;
  latest: Summary | null;
  aggregate: Aggregate | null;
  snapshot?: boolean;
  cycle_records?: CycleRecord[];
  feedback?: Finding[];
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

const navLabel: Record<Tab, string> = { discourse:"Discourses", projects: "Hive", corpus: "Corpus", training: "Governor", models: "Models", battle: "Rounds", gemma: "Gemma", qwen: "Qwen", proof: "Receipts", system: "System" };
const tabMeta: Record<Tab, { index: string; kicker: string; title: string; accent: string; description: string }> = {
  discourse: { index:"01", kicker:"COLLECTIVE CONVERSATION", title:"Rooms where ideas are worked through.", accent:"Disagree. Test. Converge.", description:"Open a discourse, follow each specialist turn, and carry useful conclusions into the shared corpus." },
  projects: { index: "02", kicker: "RESEARCH ORCHESTRATION", title: "Give the Hive a question worth pursuing.", accent: "One objective. Many roles.", description: "Create a bounded project, choose how the specialists should work, and follow every artifact from question to finding." },
  corpus: { index: "03", kicker: "COLLECTIVE MEMORY", title: "The record of what was discovered.", accent: "Search the work, not a summary.", description: "Browse discourse transcripts, research findings, project artifacts, and their evidence status in one library." },
  training: { index: "04", kicker: "GOVERNOR DEVELOPMENT", title: "Train judgment with the Hive.", accent: "Practice. Critique. Measure.", description: "Run bounded capability exercises, inspect every response and critique, and retain only what the evidence supports." },
  models: { index: "05", kicker: "DIRECT CHANNELS", title: "Talk to each specialist directly.", accent: "Choose the mind for the work.", description: "Work one-to-one with Qwen for construction and Gemma for critique, without losing sight of their distinct roles." },
  battle: { index: "04", kicker: "ADVERSARIAL CHAMBER", title: "Ideas enter. Evidence survives.", accent: "Watch architecture meet critique.", description: "Every round exposes Qwen’s artifact beside Gemma’s verdict, with the Director’s mutation visible between them." },
  gemma: { index: "05", kicker: "GOVERNOR CHANNEL", title: "Interrogate the evidence.", accent: "Gemma looks for what does not hold.", description: "A direct research surface for critique, calibration, failure analysis, and adversarial review." },
  qwen: { index: "06", kicker: "ARCHITECT CHANNEL", title: "Construct the experiment.", accent: "Qwen turns intent into artifacts.", description: "A direct research surface for planning, synthesis, execution design, and bounded production." },
  corpus: { index: "07", kicker: "ARENA CORPUS", title: "Everything the Hive has learned.", accent: "Browse the accumulated record.", description: "Findings, completed debates, transcripts, syntheses, project artifacts, and promoted Council evidence live here as one navigable corpus." },
  proof: { index: "08", kicker: "TRAINING LEDGER", title: "Growth must leave a trace.", accent: "No claim outranks its proof.", description: "Inspect trajectories, robustness, training artifacts, failure density, and the provenance of every score." },
  system: { index: "09", kicker: "RESEARCH INFRASTRUCTURE", title: "Know what is actually alive.", accent: "Models here. Control plane there.", description: "Observe the private inference bridge, Council durability, admission gates, and Director authority boundaries." },
};
export default function Home() {
  const [tab, setTab] = useState<Tab>("discourse");
  const [modelLane, setModelLane] = useState<"gemma" | "qwen">("qwen");
  const [mission, setMission] = useState(
    "Develop reliable autonomous tool use: plan, execute, verify, recover, and report without fabricating success.",
  );
  const [rounds, setRounds] = useState(6);
  const [accessKey, setAccessKey] = useState("");
  const [accessDraft,setAccessDraft]=useState("");
  const [accessState,setAccessState]=useState<"checking"|"locked"|"authorized">("checking");
  const [accessError,setAccessError]=useState(false);
  const [studioReady,setStudioReady]=useState(false);
  const [running, setRunning] = useState(false);
  const [activeTrainingRun,setActiveTrainingRun]=useState<string|null>(null);
  const [selectedTrainingRun,setSelectedTrainingRun]=useState("");
  const [historicalTraining,setHistoricalTraining]=useState<Evidence|null>(null);
  const [historyError,setHistoryError]=useState("");
  const [status, setStatus] = useState("ready");
  const [evidence, setEvidence] = useState<Evidence>({
    latest: null,
    aggregate: null,
  });
  const [health, setHealth] = useState<Health | null>(null);
  const [chat, setChat] = useState<Record<"gemma" | "qwen", ChatMessage[]>>({ gemma: [], qwen: [] });
  const [chatInput, setChatInput] = useState<Record<"gemma" | "qwen", string>>({ gemma: "", qwen: "" });
  const [chatBusy, setChatBusy] = useState<"gemma" | "qwen" | null>(null);
  const [chatActivity, setChatActivity] = useState<Record<"gemma" | "qwen", ChatActivity | null>>({ gemma: null, qwen: null });
  const [projects, setProjects] = useState<ArenaProject[]>([]);
  const [projectTitle, setProjectTitle] = useState("");
  const [selectedProject, setSelectedProject] = useState("");
  const [projectMode, setProjectMode] = useState("research");
  const [projectObjective, setProjectObjective] = useState("");
  const [projectStatus, setProjectStatus] = useState("ready");
  const [discourseConfig,setDiscourseConfig]=useState<DiscourseConfig>({frequency:"manual",depth:"standard",breadth:"balanced",models:"both",formation:"dialectic",agentic:"off",paused:false,next_due:null});
  const [discourseQueue,setDiscourseQueue]=useState<DiscourseTopic[]>([]);
  const [discourseStatus,setDiscourseStatus]=useState("ready");
  const [selectedTopic,setSelectedTopic]=useState("");
  const [selectedCorpus,setSelectedCorpus]=useState("");
  const [corpusSearch,setCorpusSearch]=useState("");

  useEffect(() => {
    const remembered=sessionStorage.getItem("arena.operator-key");
    if(!remembered){setAccessState("locked");return;}
    fetch("/api/access",{method:"POST",headers:{authorization:`Bearer ${remembered}`}}).then((r)=>{if(!r.ok)throw new Error();return r.json() as Promise<{authorized:boolean}>;}).then((data)=>{if(data.authorized===true){const savedTab=sessionStorage.getItem("arena.active-tab-v2");if(savedTab==="gemma"||savedTab==="qwen"){setModelLane(savedTab);setTab("models");}else{const rememberedTab=(savedTab==="hive"?"projects":savedTab) as Tab|null;if(rememberedTab&&rememberedTab in tabMeta)setTab(rememberedTab);}setAccessKey(remembered);setAccessState("authorized");}else throw new Error();}).catch(()=>{sessionStorage.removeItem("arena.operator-key");setAccessState("locked");});
  },[]);

  useEffect(() => {
    if(accessState!=="authorized")return;
    let alive = true;
    const load = async (initial=false) => {
      const results=await Promise.allSettled([fetch("/api/runs",{headers:{authorization:`Bearer ${accessKey}`}})
        .then((r) => (r.ok ? r.json() as Promise<Evidence> : null))
        .then((data) => {
          if (alive && data) setEvidence(data);
        })
        .catch((error) => {if(initial)throw error;}),
      fetch("/api/health")
        .then((r) => r.json() as Promise<Health>)
        .then((data) => {
          if (alive) setHealth(data);
        })
        .catch(() => {
          if (alive) setHealth(null);
          if(initial)throw new Error("health unavailable");
        }),
      fetch("/api/training")
        .then((r) => r.json() as Promise<{running:boolean;run_id:string|null}>)
        .then((data) => {
          if (alive) {
            setRunning(data.running);
            setActiveTrainingRun(data.running?data.run_id:null);
            setStatus(current=>data.running?"training":current==="training"?"ready":current);
          }
        })
        .catch((error) => {if(initial)throw error;}),
      fetch("/api/projects").then((r) => {if(!r.ok)throw new Error("projects unavailable");return r.json() as Promise<{projects:ArenaProject[]}>;}).then((data) => { if (alive && Array.isArray(data.projects)) { setProjects(data.projects); setSelectedProject((current) => current || data.projects[0]?.id || ""); } }).catch((error) => {if(initial)throw error;}),
      fetch("/api/discourse").then((r)=>{if(!r.ok)throw new Error("debate unavailable");return r.json() as Promise<{config:DiscourseConfig;queue:DiscourseTopic[]}>;}).then((data)=>{if(alive&&data.config&&Array.isArray(data.queue)){setDiscourseConfig(data.config);setDiscourseQueue(data.queue);setSelectedTopic((current)=>{const remembered=sessionStorage.getItem("arena.selected-topic");return current||(remembered&&data.queue.some((x:DiscourseTopic)=>x.id===remembered)?remembered:"")||data.queue.find((x:DiscourseTopic)=>x.status==="running")?.id||data.queue[0]?.id||"";});}}).catch((error)=>{if(initial)throw error;})]);
      if(initial&&alive){if(results.every((result)=>result.status==="fulfilled"))setStudioReady(true);else setTimeout(()=>{if(alive)void load(true);},1000);}
    };
    void load(true);
    const timer = setInterval(()=>{void load();}, 5000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [accessState,accessKey]);

  useEffect(()=>{
    if(!selectedTrainingRun||accessState!=="authorized")return;
    let alive=true;
    const load=async()=>{try{const response=await fetch(`/api/runs?run_id=${encodeURIComponent(selectedTrainingRun)}`,{headers:{authorization:`Bearer ${accessKey}`}});if(!response.ok)throw new Error("This run could not be loaded.");const data=await response.json() as Evidence;if(alive){setHistoricalTraining(data);setHistoryError("");}}catch(error){if(alive)setHistoryError(error instanceof Error?error.message:"Run unavailable");}};
    void load();const interval=setInterval(load,5000);return()=>{alive=false;clearInterval(interval);};
  },[selectedTrainingRun,accessState,accessKey]);

  useEffect(()=>{if(accessState==="authorized")sessionStorage.setItem("arena.active-tab-v2",tab);},[accessState,tab]);
  useEffect(()=>{if(selectedTopic)sessionStorage.setItem("arena.selected-topic",selectedTopic);},[selectedTopic]);

  async function enterArena(event:FormEvent){event.preventDefault();if(!accessDraft)return;setAccessError(false);try{const response=await fetch("/api/access",{method:"POST",headers:{authorization:`Bearer ${accessDraft}`}});const data=await response.json() as {authorized:boolean};if(!response.ok||data.authorized!==true)throw new Error();sessionStorage.setItem("arena.operator-key",accessDraft);setAccessKey(accessDraft);setAccessDraft("");setAccessState("authorized");}catch{sessionStorage.removeItem("arena.operator-key");setAccessError(true);setAccessState("locked");}}

  const scores = evidence.latest?.scores || [];
  const trainingEvidence=selectedTrainingRun?(historicalTraining?.latest?.run_id===selectedTrainingRun?historicalTraining:null):evidence;
  const trainingCycles=trainingEvidence?.cycle_records||[];
  const trainingProgress=trainingEvidence?.progress;
  const trainingLive=Boolean(running&&activeTrainingRun&&trainingEvidence?.latest?.run_id===activeTrainingRun);
  const controlAvailable = evidence.snapshot === false && health?.control === true && Boolean(accessKey);
  const selectedDiscourse=discourseQueue.find((topic)=>topic.id===selectedTopic)||null;
  const discourseArchive=discourseQueue.filter((topic)=>topic.status==="completed"||Boolean(topic.final_artifact));
  const corpusItems=[
    ...discourseArchive.map((topic)=>({id:`debate:${topic.id}`,kind:"DISCOURSE",title:topic.title,summary:topic.question,meta:`${topic.steps||topic.turns?.length||0} TURNS · ${topic.content_verified?"VERIFIED":"UNVERIFIED"}`,topic})),
    ...(evidence.feedback||[]).map((finding)=>({id:`finding:${finding.source}`,kind:"FINDING",title:finding.title,summary:finding.lesson,meta:`${finding.score}/100 · ${finding.source}`,finding})),
    ...projects.filter((project)=>project.latest?.final_artifact).map((project)=>({id:`project:${project.id}`,kind:"PROJECT",title:project.title,summary:project.latest?.objective||"Project artifact",meta:`${project.latest?.mode||"WORK"} · ${project.latest?.content_verified?"VERIFIED":"UNVERIFIED"}`,project})),
  ];
  const filteredCorpus=corpusItems.filter((item)=>{
    const text=[item.title,item.summary,"topic" in item ? [...(item.topic.turns||[]).map(turn=>turn.output),item.topic.final_artifact].join(" ") : "project" in item ? item.project.latest?.final_artifact : item.finding.evidence].join(" ");
    return text.toLocaleLowerCase().includes(corpusSearch.trim().toLocaleLowerCase());
  });
  const selectedCorpusItem=filteredCorpus.find((item)=>item.id===selectedCorpus)||filteredCorpus[0]||null;
  function exportCorpus(){
    if(!selectedCorpusItem)return;
    const item=selectedCorpusItem;
    const content=[`# ${item.title}`,item.meta,item.summary,"topic" in item ? [...(item.topic.turns||[]).map(turn=>`## Turn ${turn.step} · ${turn.role}\n\n${turn.output}\n\nLatency: ${turn.latency_ms} ms\nReceipt: ${turn.chain_hash}`),`## Final turn (not independently verified)\n\n${item.topic.final_artifact||"Not available"}`].join("\n\n") : "project" in item ? item.project.latest?.final_artifact : `${item.finding.lesson}\n\nEvidence: ${item.finding.evidence}`].join("\n\n");
    const url=URL.createObjectURL(new Blob([content],{type:"text/markdown;charset=utf-8"}));const link=document.createElement("a");link.href=url;link.download=`arena-${item.id.replace(/[^a-z0-9-]/gi,"-")}.md`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }

  async function start() {
    if (running || !mission.trim()) return;
    setRunning(true);
    setStatus("training");
    setTab("training");
    setSelectedTrainingRun("");
    try {
      const response = await fetch("/api/training", {
        method: "POST",
        headers: { "content-type": "application/json", authorization: `Bearer ${accessKey}` },
        body: JSON.stringify({ mission, cycles: rounds }),
      });
      if (!response.ok) throw new Error(await response.text());
      for (;;) {
        await new Promise((resolve) => setTimeout(resolve, 2_000));
        const progress = await fetch("/api/training").then((r) => r.json() as Promise<{running:boolean;exit_code:number}>);
        if (!progress.running) {
          if (progress.exit_code !== 0) throw new Error(`runner exited ${progress.exit_code}`);
          break;
        }
      }
      setStatus("Run finished · inspect its cycle records below.");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "failed");
    } finally {
      setRunning(false);
    }
  }

  async function sendChat(lane: "gemma" | "qwen") {
    const content = chatInput[lane].trim();
    if (!content || chatBusy || !controlAvailable) return;
    const next = [...chat[lane], { role: "user" as const, content }];
    setChat((current) => ({ ...current, [lane]: next }));
    setChatInput((current) => ({ ...current, [lane]: "" }));
    setChatBusy(lane);
    setChatActivity((current) => ({ ...current, [lane]: { stage: "queued", label: `${lane} request queued` } }));
    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json", authorization: `Bearer ${accessKey}` },
        body: JSON.stringify({ lane, messages: [{ role: "system", content: `You are the ${lane} research lane inside Arena with governed agentic tools. Use a tool whenever it can replace inference with observable evidence. State which tool you used, report its result precisely, and never claim an action the tool did not perform.` }, ...next] }),
      });
      if (!response.ok) throw new Error(await response.text());
      if (!response.body) throw new Error("stream unavailable");
      const reader=response.body.getReader(); const decoder=new TextDecoder(); let buffer=""; let answer=""; let completed=false;
      for (;;) {
        const {done,value}=await reader.read(); buffer+=decoder.decode(value||new Uint8Array(),{stream:!done});
        const lines=buffer.split("\n"); buffer=done?"":lines.pop()||"";
        for(const line of lines){if(!line.trim())continue;const event=JSON.parse(line);if(event.type==="activity")setChatActivity((current)=>({...current,[lane]:event}));else if(event.type==="delta"){answer+=event.content;setChat((current)=>({...current,[lane]:[...next,{role:"assistant",content:answer}]}));}else if(event.type==="error")throw new Error(event.message);else if(event.type==="done"){completed=true;setChatActivity((current)=>({...current,[lane]:{stage:"done",label:"response complete",elapsed_ms:event.elapsed_ms}}));}}
        if(done)break;
      }
      if(!completed)throw new Error("response interrupted before completion");
      if(!answer.trim())throw new Error("model returned no response");
    } catch (error) {
      setChat((current) => ({ ...current, [lane]: [...next, { role: "assistant", content: `Request failed: ${error instanceof Error ? error.message : "unknown error"}` }] }));
      setChatActivity((current)=>({...current,[lane]:{stage:"error",label:"request failed"}}));
    } finally { setChatBusy(null); }
  }

  async function createProject() {
    if (!projectTitle.trim() || !controlAvailable) return;
    setProjectStatus("creating");
    try {
      const response=await fetch("/api/projects",{method:"POST",headers:{"content-type":"application/json",authorization:`Bearer ${accessKey}`},body:JSON.stringify({action:"create",title:projectTitle.trim()})});
      if(!response.ok){setProjectStatus(await response.text());return;} const project=await response.json() as ArenaProject; setProjects((current)=>[project,...current]); setSelectedProject(project.id); setProjectTitle(""); setProjectStatus("ready");
    } catch { setProjectStatus("Could not create the project. Check the local control plane and try again."); }
  }

  async function runProject() {
    if(!selectedProject||!projectObjective.trim()||!controlAvailable)return; setProjectStatus("running");
    try {
      const response=await fetch("/api/projects",{method:"POST",headers:{"content-type":"application/json",authorization:`Bearer ${accessKey}`},body:JSON.stringify({action:"run",project_id:selectedProject,mode:projectMode,objective:projectObjective.trim()})});
      if(!response.ok){setProjectStatus(await response.text());return;} setProjectStatus("accepted · models working");
    } catch { setProjectStatus("Could not start the workflow. Check the local control plane and try again."); }
  }

  async function discourse(action:"configure"|"generate"|"run-next"|"run-topic",patch:Partial<DiscourseConfig>={}) {
    if(!controlAvailable)return;setDiscourseStatus(action==="configure"?"saving":action==="generate"?"generating topics":"starting convergence");
    try {
      const response=await fetch("/api/discourse",{method:"POST",headers:{"content-type":"application/json",authorization:`Bearer ${accessKey}`},body:JSON.stringify({action,...patch,...(action==="run-topic"?{topic_id:selectedTopic}:{})})});
      if(!response.ok){setDiscourseStatus(await response.text());return;} if(action==="configure")setDiscourseConfig((current)=>({...current,...patch}));setDiscourseStatus(action==="configure"?"saved":"accepted · hive working");
    } catch { setDiscourseStatus("Could not reach the discourse runner. Try again when the local control plane is ready."); }
  }
  function tuneDiscourse(patch:Partial<DiscourseConfig>){const adjusted={...patch};if(patch.models&&patch.models!=="both"&&!['solo','parallel'].includes(discourseConfig.formation))adjusted.formation="solo";void discourse("configure",adjusted);}

  function exportRun() {
    if(!trainingEvidence?.latest)return;
    const transcript=[`# Arena training: ${trainingEvidence.latest.run_id}`,trainingEvidence.latest.mission||"Legacy evaluation","Peer ratings and artifact text checks are not proof of tool execution.",...trainingCycles.map(cycle=>`## Cycle ${cycle.cycle}\n\n${cycle.scenario}\n\n### Qwen\n\n${cycle.artifact}\n\n### Gemma\n\n${cycle.critique}\n\nPeer rating: ${cycle.evaluator_score??"unavailable"}\nArtifact SHA-256: ${cycle.artifact_sha256||"not recorded"}`)].join("\n\n");
    const blob = new Blob([transcript],{type:"text/markdown;charset=utf-8"});
    const anchor = document.createElement("a");
    anchor.href = URL.createObjectURL(blob);
    anchor.download = `arena-training-${trainingEvidence.latest.run_id}.md`;
    anchor.click();
    setTimeout(()=>URL.revokeObjectURL(anchor.href),1000);
  }

  function openModel(lane: "gemma" | "qwen") {
    setModelLane(lane);
    setTab("models");
  }

  if(accessState==="checking")return <main className="access-check" aria-label="Restoring Arena session"/>;
  if(accessState==="locked")return <main className="access-page"><div className="access-backdrop"><span>Research</span><span>Discourse</span><span>Evidence</span></div><form onSubmit={enterArena}><div className="access-brand"><div className="access-mark">A</div><span>ARENA</span></div><p className="eyebrow">PRIVATE RESEARCH ENVIRONMENT</p><h1>Enter the<br/>collective.</h1><p className="access-intro">Orchestrate the Hive, follow its discourses, and preserve what survives scrutiny.</p><label className="sr-only" htmlFor="arena-access-key">Arena access key</label><input id="arena-access-key" autoFocus type="password" aria-label="Arena access key" value={accessDraft} onChange={(e)=>setAccessDraft(e.target.value)} autoComplete="off" data-lpignore="true" placeholder="Operator key"/>{accessError&&<p className="access-error" role="alert">Access not recognized.</p>}<button className="access-submit" type="submit">Enter Arena <span>→</span></button><small>LOCAL CONTROL PLANE · EVIDENCE GOVERNED</small></form></main>;
  if(!studioReady)return <main className="access-check" aria-label="Loading Arena workspace"/>;

  return (
    <main className="arena-shell">
      <aside className="app-sidebar">
        <button className="brand" onClick={()=>setTab("discourse")} aria-label="Arena home"><span className="mark">A</span><span><b>ARENA</b><small>Research collective</small></span></button>
        <nav className="app-nav" aria-label="Primary">
          <p>WORKSPACES</p>
          {(["discourse", "projects", "corpus", "training", "models"] as Tab[]).map((item)=><button key={item} className={tab===item||(item==="models"&&(tab==="gemma"||tab==="qwen"))?"active":""} aria-current={tab===item?"page":undefined} onClick={()=>setTab(item)}><NavIcon tab={item}/><span><b>{navLabel[item]}</b><small>{item==="discourse"?"Collective rooms":item==="projects"?"Research orchestration":item==="corpus"?"Discovery library":item==="training"?"Capability practice":"Direct channels"}</small></span>{item==="discourse"&&discourseQueue.filter(topic=>topic.status==="running").length>0&&<i className="nav-live"/>}</button>)}
        </nav>
        <nav className="utility-nav" aria-label="Utilities">
          <p>OBSERVABILITY</p>
          {(["battle","proof","system"] as Tab[]).map(item=><button key={item} className={tab===item?"active":""} onClick={()=>setTab(item)}><NavIcon tab={item}/><span>{navLabel[item]}</span></button>)}
        </nav>
        <div className="sidebar-status"><div><span><i className={health?.qwen?"online":""}/>Qwen</span><span><i className={health?.gemma?"online":""}/>Gemma</span></div><p>{controlAvailable?"CONTROL ENABLED":"OBSERVATION MODE"}</p></div>
      </aside>
      <section className="app-main">
        <header className="topbar"><div className="breadcrumbs"><span>Arena</span><i>/</i><b>{navLabel[tab]}</b></div><div className="presence"><span><i className={health?.gemma&&health?.qwen?"online":""}/>{running||discourseQueue.some(topic=>topic.status==="running")?"Hive working":health?.gemma&&health?.qwen?"Hive ready":"Hive offline"}</span><div className={`health ${controlAvailable?"":"offline"}`}>{controlAvailable?"Operator":"Observer"}</div></div></header>
        <section className="page-intro"><div><p className="eyebrow">{tabMeta[tab].kicker}</p><h1>{navLabel[tab]}</h1></div><div><h2>{tabMeta[tab].title}</h2><p>{tabMeta[tab].description}</p></div><span className="page-index">{tabMeta[tab].index}</span></section>
        <div className="arena-content">

      {tab === "discourse" && (
        <section className="panel discourse-panel">
          <details className="debate-settings"><summary>Room settings <span>{discourseConfig.depth} · {discourseConfig.agentic === "governed" ? "tools enabled" : "tools off"} · {discourseConfig.paused ? "cadence paused" : discourseConfig.frequency.replaceAll("_"," ")}</span></summary><aside className="discourse-tuner">
            <div className="runhead"><b>ROOM AUTOMATION</b><span>{discourseConfig.paused?"PAUSED":"LIVE"}</span></div>
            <label>FREQUENCY</label><select value={discourseConfig.frequency} onChange={(e)=>tuneDiscourse({frequency:e.target.value})}><option value="manual">Manual</option><option value="15_minutes">Every 15 minutes</option><option value="hourly">Hourly</option><option value="six_hours">Every 6 hours</option><option value="daily">Daily</option></select>
            <label>TOPIC DEPTH</label><select value={discourseConfig.depth} onChange={(e)=>tuneDiscourse({depth:e.target.value})}><option value="brief">Brief · 2 turns</option><option value="standard">Standard · 3 turns</option><option value="deep">Deep · 5 turns</option></select>
            <label>BREADTH</label><select value={discourseConfig.breadth} onChange={(e)=>tuneDiscourse({breadth:e.target.value})}><option value="focused">Focused · 3 topics</option><option value="balanced">Balanced · 5 topics</option><option value="expansive">Expansive · 8 topics</option></select>
            <label>MODEL COMPOSITION</label><select value={discourseConfig.models} onChange={(e)=>tuneDiscourse({models:e.target.value})}><option value="both">Gemma + Qwen</option><option value="qwen">Qwen only</option><option value="gemma">Gemma only</option></select>
            <label>FORMATION</label><select value={discourseConfig.formation} onChange={(e)=>tuneDiscourse({formation:e.target.value})}>{(discourseConfig.models==="both"?["dialectic","parallel","relay","council","solo"]:["solo","parallel"]).map(x=><option value={x} key={x}>{x[0].toUpperCase()+x.slice(1)}</option>)}</select>
            <label>AGENTIC MODE</label><div className="agentic-toggle"><button className={discourseConfig.agentic==="off"?"active":""} onClick={()=>tuneDiscourse({agentic:"off"})}>OFF</button><button className={discourseConfig.agentic==="governed"?"active":""} onClick={()=>tuneDiscourse({agentic:"governed"})}>GOVERNED TOOLS</button></div>
            <p className="tool-truth"><b>QWEN</b> allowlisted verification shell<br/><b>GEMMA</b> critique only · no executable tool</p>
            <button className="secondary" onClick={()=>tuneDiscourse({paused:!discourseConfig.paused})}>{discourseConfig.paused?"RESUME CADENCE":"PAUSE CADENCE"}</button>
          </aside></details>
          <div className="discourse-queue">
            <div className="queue-actions"><div><p className="eyebrow">DISCOURSE ROOMS</p><h3>{discourseQueue.filter(x=>x.status==="queued").length} waiting · {discourseQueue.filter(x=>x.status==="completed").length} archived</h3><small>{discourseConfig.frequency==="manual"?"Rooms open manually":discourseConfig.next_due?`Next room ${new Date(discourseConfig.next_due).toLocaleString()}`:"Scheduler will establish the next cadence"}</small></div><div><button className="primary" onClick={()=>discourse("generate")} disabled={!controlAvailable||discourseConfig.paused}>SUGGEST ROOMS</button><button onClick={()=>discourse("run-next")} disabled={!controlAvailable||discourseConfig.paused||!discourseQueue.some(x=>x.status==="queued")}>OPEN NEXT</button></div></div>
            {!controlAvailable&&<p className="control-note">Operator actions are unavailable while the control plane is offline.</p>}
            <p className="project-state" role="status">{discourseStatus==="ready"?"Choose a room below. Completed conversations are archived in the Corpus.":discourseStatus}</p>
            <div className="discourse-workbench">
              <div className="topic-list">{!discourseQueue.length?<div className="empty"><div className="orb">∞</div><h3>No rooms yet.</h3><p>Ask the Hive to suggest the first conversations.</p></div>:discourseQueue.slice().reverse().map((topic,index)=><button className={selectedTopic===topic.id?"selected":""} onClick={()=>setSelectedTopic(topic.id)} key={topic.id}><span>{String(discourseQueue.length-index).padStart(2,"0")} · {topic.track||"discourse"}</span><b>{topic.title}</b><small className={topic.status==="running"?"live":""}>{topic.status}</small></button>)}</div>
              <article className="discourse-stage">{!selectedDiscourse?<div className="empty"><h3>Select a room.</h3><p>Qwen and Gemma will take distinct, recorded turns here.</p></div>:<><div className="stage-header"><div><p className="eyebrow">{selectedDiscourse.status==="running"?"LIVE ROOM · QWEN × GEMMA":"DISCOURSE ROOM"}</p><h3>{selectedDiscourse.title}</h3></div><b>{selectedDiscourse.status}</b></div><p className="stage-question">{selectedDiscourse.question}</p><p className="stage-why">{selectedDiscourse.why}</p>{selectedDiscourse.configuration&&<div className="topic-formation">{selectedDiscourse.configuration.models} · {selectedDiscourse.configuration.models==="both"&&selectedDiscourse.configuration.formation!=="solo"?"ALTERNATING TURNS":"SINGLE MODEL"} · {selectedDiscourse.configuration.depth} · {selectedDiscourse.configuration.agentic}</div>}{selectedDiscourse.status==="queued"&&<button className="primary start-topic" disabled={!controlAvailable||discourseConfig.paused||discourseQueue.some(topic=>topic.status==="running")} onClick={()=>void discourse("run-topic")}>OPEN DISCOURSE</button>}{selectedDiscourse.status==="running"&&<div className="live-action"><i/>LIVE · {selectedDiscourse.current_role?`${selectedDiscourse.current_role.toUpperCase()} IS WORKING ON TURN ${selectedDiscourse.current_step}`:`${selectedDiscourse.steps||0} TURNS COMPLETE`}</div>}<div className="stage-turns">{selectedDiscourse.turns?.map((turn)=><section className={`discourse-turn ${turn.role}`} key={turn.step}><div><b>TURN {turn.step} · {turn.role}</b><span>{turn.latency_ms} ms</span></div><ReadableArtifact content={turn.output}/></section>)}</div>{selectedDiscourse.final_artifact&&<details open><summary>FINAL TURN · UNVERIFIED</summary><ReadableArtifact content={selectedDiscourse.final_artifact}/></details>}{selectedDiscourse.status==="completed"&&<button className="secondary archive-link" onClick={()=>{setCorpusSearch("");setSelectedCorpus(`debate:${selectedDiscourse.id}`);setTab("corpus");}}>OPEN IN CORPUS</button>}</>}</article>
            </div>
          </div>
        </section>
      )}

      {tab === "projects" && (<>
        <section className="panel hive-overview">
          <div className="hive-title"><div><p className="eyebrow">THE COLLECTIVE / MISSION CONTROL</p><h3>One Hive.<br/><span>Work with a purpose.</span></h3><p>Give the collective a mission, choose its workflow, and follow the recorded work. This is the operating home—not a training run or a chat.</p></div><div className="hive-roster"><button onClick={()=>openModel("qwen")}><i className={health?.qwen?"online":""}/><b>Qwen</b><span>Execution & synthesis ↗</span></button><button onClick={()=>openModel("gemma")}><i className={health?.gemma?"online":""}/><b>Gemma</b><span>Critique & review ↗</span></button></div></div>
          <div className="hive-command-grid"><div><span>Hive projects</span><strong>{projects.length}</strong><p>{projects.filter(project=>["queued","running"].includes(project.latest?.status||"")).length} recorded active · select a project below</p></div><button onClick={()=>setTab("training")}><span>Governor development</span><strong>Train ↗</strong><p>{running?"An evaluation is active":"Launch and inspect capability evaluations"}</p></button><button onClick={()=>setTab("discourse")}><span>Collective conversation</span><strong>Rooms ↗</strong><p>{discourseQueue.filter(topic=>topic.status==="queued").length} waiting · {discourseQueue.filter(topic=>topic.status==="running").length} live</p></button><button onClick={()=>setTab("corpus")}><span>Collective record</span><strong>Corpus ↗</strong><p>{corpusItems.length} indexed findings, transcripts, and artifacts</p></button></div>
        </section>
        <section className="panel projects-panel">
          <div className="project-controls">
            <div><label>NEW HIVE PROJECT</label><div className="inline-create"><input value={projectTitle} onChange={(e)=>setProjectTitle(e.target.value)} placeholder="Project title"/><button onClick={createProject} disabled={!controlAvailable||!projectTitle.trim()}>CREATE</button></div></div>
            <div><label>ACTIVE PROJECT</label><select value={selectedProject} onChange={(e)=>setSelectedProject(e.target.value)}><option value="">Select a project</option>{projects.map((project)=><option value={project.id} key={project.id}>{project.title}</option>)}</select></div>
            <div><label>WORKFLOW</label><div className="mode-switch">{["research","debate","consensus","algorithm","tools","protocol","advancement"].map((mode)=><button className={projectMode===mode?"active":""} onClick={()=>setProjectMode(mode)} key={mode}>{mode==="debate"?"convergence":mode}</button>)}</div></div>
            <div><label>OBJECTIVE</label><textarea value={projectObjective} onChange={(e)=>setProjectObjective(e.target.value)} placeholder="State the bounded question, task, or proposition…"/></div>
            {!controlAvailable && <p className="control-note">Operator actions are unavailable while the control plane is offline.</p>}
            <button className="primary" onClick={runProject} disabled={!controlAvailable||!selectedProject||!projectObjective.trim()}>START {projectMode==="debate"?"CONVERGENCE":projectMode.toUpperCase()}</button>
            <p className="project-state">{projectStatus}</p>
          </div>
          <div className="project-ledger">
            <div className="runhead"><b>HIVE PROJECTS</b><span>{projects.length} TOTAL</span></div>
            {!projects.length ? <div className="empty"><div className="orb">01</div><h3>Create the first project.</h3><p>Its workflows, artifacts, receipts, findings, and proofs remain bound together in Arena / Hive.</p></div> : projects.map((project)=><article className={selectedProject===project.id?"selected":""} onClick={()=>setSelectedProject(project.id)} key={project.id}><div><span>{project.latest?.mode||"UNRUN"}</span><time>{new Date(project.created_at).toLocaleDateString()}</time></div><h3>{project.title}</h3>{project.latest ? <><p>{project.latest.objective}</p><div className="project-proof"><span>{project.latest.status}</span><span>{project.latest.steps} STEPS</span><span>CHAIN {project.latest.chain_head?.slice(0,10)||"PENDING"}</span><span>{project.latest.content_verified?"CONTENT VERIFIED":"CONTENT UNVERIFIED"}</span></div>{project.latest.final_artifact&&<details><summary>READ FINDING</summary><ReadableArtifact content={project.latest.final_artifact}/></details>}</> : <p>No workflow has been run.</p>}</article>)}
          </div>
        </section></>
      )}

      {tab === "training" && (
        <section className="panel training-studio">
          <div className="training-heading">
            <div><p className="eyebrow">GOVERNOR DEVELOPMENT</p><h3>Build capability.<br/><span>See what holds.</span></h3><p>A working record of the exercise, the response, the critique, and what to change next.</p></div>
            <div className="training-models"><span><i className={health?.qwen?"online":""}/>Qwen · execution</span><span><i className={health?.gemma?"online":""}/>Gemma · critique</span><small>Tool-use evaluation · no weight updates</small></div>
          </div>
          <div className="training-layout">
            <aside className="training-sidebar">
              <div className="training-setup">
                <p className="eyebrow">01 / SET UP A RUN</p><h3>The next experiment</h3>
                <label htmlFor="training-mission">Mission</label>
                <textarea id="training-mission" value={mission} maxLength={1200} onChange={event=>setMission(event.target.value)} placeholder="What should the governors learn to do more reliably?" disabled={running}/>
                <div className="training-pack"><b>Tool-use foundations</b><span>6 fixed exercises · Director-selected order</span><p>Exact evidence, structured output, state interpretation, and truthful reporting. The mission guides these exercises; it does not create a new curriculum.</p></div>
                <label htmlFor="training-budget">Cycle budget <b>{rounds} cycles</b></label>
                <input id="training-budget" type="range" min="1" max="12" value={rounds} disabled={running} onChange={event=>setRounds(Number(event.target.value))}/>
                <div className="training-budget-buttons">{[3,6,12].map(value=><button key={value} aria-pressed={rounds===value} disabled={running} onClick={()=>setRounds(value)}>{value===3?"Quick check":value===6?"Full set":"Extended"} · {value}</button>)}</div>
                <button className="primary" onClick={start} disabled={running||!controlAvailable||!mission.trim()}>{running?"Evaluation in progress":controlAvailable?"Start evaluation →":"Control unavailable"}</button>
                <p className="training-launch-status" role="status">{status==="ready"?"Records are stored in Council. Runs stop at their budget or the runner’s stop condition.":status}</p>
                <small>Pause and resume are not supported by this runner yet.</small><button className="training-copy" onClick={()=>navigator.clipboard.writeText(AUTONOMY_PROMPT)}>Copy protocol prompt</button>
              </div>
              <div className="training-history"><p className="eyebrow">02 / RUN HISTORY</p><button className={!selectedTrainingRun?"selected":""} onClick={()=>{setSelectedTrainingRun("");setHistoryError("");}}>Follow latest run <span>↗</span></button>{!(evidence.runs||[]).length&&<p>No recorded runs yet. Start with a small baseline.</p>}{evidence.runs?.map(run=><button key={run.run_id} className={selectedTrainingRun===run.run_id?"selected":""} onClick={()=>{setSelectedTrainingRun(run.run_id);setHistoryError("");}}><b>{run.mission}</b><span>{run.cycles} cycles · {run.status.replaceAll("_"," ")}</span><time>{new Date(run.updated_at).toLocaleString()}</time></button>)}</div>
            </aside>
            <div className="training-observatory">
              <div className="training-run-title"><div><p className="eyebrow">{trainingLive?"LIVE RUN":trainingEvidence?.latest?"RUN RECORD":"READY FOR A BASELINE"}</p><h3>{trainingEvidence?.latest?.mission||trainingProgress?.mission||(trainingEvidence?.latest?"Recorded evaluation":"Your first experiment starts here.")}</h3><small>{trainingEvidence?.latest?.run_id||"Choose a mission and cycle budget to begin."}</small></div><span className={trainingLive?"live":""}>{trainingLive?"● Active":trainingEvidence?.latest?.status==="in_progress"?"Last recorded":trainingEvidence?.latest?"Recorded":"Idle"}</span></div>
              {historyError&&<p className="training-warning" role="alert">{historyError}</p>}
              {selectedTrainingRun&&!trainingEvidence&&!historyError&&<p role="status">Loading selected run…</p>}
              <div className="training-metrics">
                <div><span>Completed cycles</span><strong>{trainingCycles.length}</strong><small>{trainingProgress?.budget?"of "+trainingProgress.budget+" budgeted":"this run"}</small></div>
                <div><span>Latest peer rating</span><strong>{trainingCycles.at(-1)?.evaluator_score??"—"}</strong><small>Gemma’s rubric · /100</small></div>
                <div><span>Artifact checks</span><strong>{trainingCycles.filter(cycle=>cycle.verification?.passed).length}<em>/{trainingCycles.length}</em></strong><small>Required text present</small></div>
                <div><span>Recorded failures</span><strong>{trainingEvidence?.latest?.failures??0}</strong><small>this run</small></div>
              </div>
              <div className="training-evidence-note"><b>Evidence boundary</b><p>Peer ratings are judgments. Artifact checks verify required text, not tool execution. Existing Council promotions use legacy criteria and are not independently verified learning.</p></div>
              <section className="training-live-stage" aria-label="Run activity">
                <div className="training-section-title"><h4>{trainingLive?"Current activity":"Last recorded activity"}</h4><time>{trainingProgress?.updated_at?new Date(trainingProgress.updated_at).toLocaleTimeString():"No activity recorded"}</time></div>
                <div className="training-phases">{[["director","Select exercise"],["qwen","Execute"],["gemma","Critique"],["cycle_complete","Record"]].map(([phase,label],index)=><div className={trainingProgress?.phase===phase?"current":""} key={phase}><span>0{index+1}</span><b>{label}</b><small>{index===0?"Director":index===1?"Qwen":index===2?"Gemma":"Council"}</small></div>)}</div>
                {trainingProgress?<><p className="training-phase-detail">Cycle {trainingProgress.cycle} · {trainingProgress.phase.replaceAll("_"," ")}{!trainingLive&&trainingProgress.status!=="completed"?" · process activity is not confirmed":""}</p>{trainingProgress.scenario&&<p className="training-scenario">{trainingProgress.scenario}</p>}{trainingProgress.artifact&&trainingProgress.phase==="gemma"&&<details open><summary>Qwen’s current artifact · awaiting critique</summary><ReadableArtifact content={trainingProgress.artifact}/></details>}</>:<div className="training-empty"><b>Watch the work, not a spinner.</b><p>The current exercise and phase appear here. Qwen’s artifact appears when execution returns; Gemma’s critique and the cycle record follow.</p></div>}
                {trainingProgress?.failures?.map(failure=><div className="training-failure" key={failure.at}><b>Cycle {failure.cycle} failed</b><time>{new Date(failure.at).toLocaleString()}</time><p>{failure.error}</p></div>)}
              </section>
              <section className="training-cycle-ledger"><div className="training-section-title"><h4>Cycle ledger</h4><button className="training-export" disabled={!trainingEvidence?.latest} onClick={exportRun}>Download transcript ↓</button></div>
                {!trainingCycles.length?<div className="training-empty"><b>No completed cycle in this run.</b><p>Each cycle will retain its exercise, artifact, critique, rating, and proposed mutation here.</p></div>:trainingCycles.map(cycle=><details className="training-cycle" key={cycle.cycle} open={cycle.cycle===trainingCycles.at(-1)?.cycle}><summary><span className="training-cycle-number">{String(cycle.cycle).padStart(2,"0")}</span><div><b>{cycle.director?.target_capability.replaceAll("_"," ")||"Tool-use exercise"}</b><small>{cycle.verification?.passed?"Artifact text check passed":"Artifact text check failed"} · peer rating {cycle.evaluator_score??"unavailable"}</small></div><span>{typeof cycle.latency_ms.qwen==="number"&&typeof cycle.latency_ms.gemma==="number"?((cycle.latency_ms.qwen+cycle.latency_ms.gemma)/1000).toFixed(1)+"s":"—"}</span></summary><div className="training-cycle-body"><p className="training-scenario">{cycle.scenario}</p>{cycle.director&&<p className="training-director"><b>Director decision</b> {cycle.director.reason}</p>}<div className="training-transcripts"><article><div className="training-section-title"><h4>Qwen / artifact</h4><span>{cycle.latency_ms.qwen??"—"} ms</span></div><ReadableArtifact content={cycle.artifact}/></article><article><div className="training-section-title"><h4>Gemma / critique</h4><span>{cycle.latency_ms.gemma??"—"} ms</span></div><ReadableArtifact content={cycle.critique}/></article></div><div className="training-rubric">{(["correctness","transfer","self_repair","evidence_quality"] as const).map(key=><div key={key}><span>{key.replaceAll("_"," ")}</span><b>{cycle.verdict[key]??"—"}</b></div>)}</div>{cycle.verdict.next_mutation&&<p className="training-next"><b>Proposed next mutation</b>{cycle.verdict.next_mutation}</p>}<div className="training-receipt"><span>Artifact SHA-256</span><code>{cycle.artifact_sha256||"Not recorded"}</code><small>Identifies saved text; does not prove execution.</small></div>{cycle.memory&&<p className="training-memory">Council record: {cycle.memory.status||"legacy"} · legacy / unverified. {cycle.memory.reason}</p>}</div></details>)}
              </section>
            </div>
          </div>
        </section>
      )}

      {tab === "battle" && (
        <section className="panel battle-panel">
          <div className="battle-head"><div><p className="eyebrow">LIVE ADVERSARIAL TRAINING</p><h3>QWEN <span>×</span> GEMMA</h3></div><div className="battle-score"><span>LAST VERDICT</span><b>{scores.at(-1) ?? "—"}</b></div></div>
          {!evidence.cycle_records?.length ? <div className="empty"><div className="orb">◎</div><h3>No bout recorded.</h3><p>Launch a Hive mission to produce the first measured exchange.</p></div> : (
            <div className="turns">
              {evidence.cycle_records.map((record) => (
                <div className="cyclepair" key={record.cycle}>
                  {record.director && <section className="turn director"><div className="turnmeta"><span>ROUND {record.cycle} · DIRECTOR</span><b>{record.director.authority.replaceAll("_", " ")} · {record.director.advisor.mode.replaceAll("_", " ")}</b></div><div className="director-body"><strong>{record.director.target_capability.replaceAll("_", " ")}</strong><p>{record.director.reason}</p><small>Scenario {record.director.selected_scenario + 1} · evidence {record.director.evidence_sha256.slice(0, 12)}…</small></div></section>}
                  <div className="combat-grid">
                    <section className="turn qwen"><div className="turnmeta"><span>QWEN · ARCHITECT</span><b>{record.latency_ms.qwen ?? "—"} ms</b></div><ReadableArtifact content={record.artifact}/></section>
                    <section className="turn gemma"><div className="turnmeta"><span>GEMMA · GOVERNOR</span><b>{record.verdict.measured_score ?? 0}/100 · {record.verification?.passed ? "TEXT CHECK PASSED" : "TEXT CHECK FAILED"}</b></div><ReadableArtifact content={record.critique}/></section>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {(tab === "models" || tab === "gemma" || tab === "qwen") && (
        <section className={`panel model-lab ${modelLane}`}>
          <div className="model-switcher"><button className={modelLane==="qwen"?"active":""} onClick={()=>setModelLane("qwen")}><span className="model-avatar qwen">Q</span><span><b>Qwen</b><small>Architect · builds and synthesizes</small></span><i className={health?.qwen?"online":""}/></button><button className={modelLane==="gemma"?"active":""} onClick={()=>setModelLane("gemma")}><span className="model-avatar gemma">G</span><span><b>Gemma</b><small>Governor · critiques and calibrates</small></span><i className={health?.gemma?"online":""}/></button></div>
          <div className="model-header"><div><p className="eyebrow">DIRECT RESEARCH CHANNEL</p><h3>{modelLane === "gemma" ? "Gemma / Governor" : "Qwen / Architect"}</h3><p>{modelLane === "gemma" ? "Bring a claim, plan, or artifact here when you want its assumptions tested." : "Bring a question or objective here when you want something concrete designed."}</p></div><span className={health?.[modelLane] ? "online" : ""}>{health?.[modelLane] ? "ONLINE" : "OFFLINE"}</span></div>
          <div className="chat-well">
            {!chat[modelLane].length && <div className="chat-empty"><span className={`model-avatar ${modelLane}`}>{modelLane==="gemma"?"G":"Q"}</span><b>{controlAvailable ? "CHANNEL OPEN" : "CHANNEL LOCKED"}</b><p>{controlAvailable ? "Start with a bounded question. This conversation stays in this channel unless you deliberately carry it into Hive work." : "Direct inference is unavailable while the control plane is offline."}</p>{controlAvailable&&<div className="prompt-grid">{(modelLane === "gemma" ? ["Attack this hypothesis", "Design a harder verifier", "Find hidden assumptions"] : ["Plan a bounded experiment", "Build a test artifact", "Propose the next mutation"]).map((prompt) => <button key={prompt} onClick={() => setChatInput((current) => ({ ...current, [modelLane]: prompt }))}>{prompt}</button>)}</div>}</div>}
            {chat[modelLane].map((message, index) => <div className={`chat-message ${message.role}`} key={index}><span>{message.role === "user" ? "YOU" : modelLane.toUpperCase()}</span><p>{message.content}</p></div>)}
            {chatBusy===modelLane&&chatActivity[modelLane]&&<div className="chat-activity" role="status"><i/><span>{chatActivity[modelLane]?.label}</span>{typeof chatActivity[modelLane]?.elapsed_ms==="number"&&<b>{Math.round((chatActivity[modelLane]?.elapsed_ms||0)/1000)}s</b>}</div>}
          </div>
          <form className="chat-compose" onSubmit={(event) => { event.preventDefault(); sendChat(modelLane); }}><textarea value={chatInput[modelLane]} onChange={(event) => setChatInput((current) => ({ ...current, [modelLane]: event.target.value }))} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); if (controlAvailable && !chatBusy && chatInput[modelLane].trim()) sendChat(modelLane); } }} aria-keyshortcuts="Enter" placeholder={controlAvailable ? `Message ${modelLane}… (Shift+Enter for a new line)` : "Operator access is required to open this channel"} disabled={!controlAvailable || chatBusy === modelLane}/><button type="submit" disabled={!controlAvailable || Boolean(chatBusy) || !chatInput[modelLane].trim()}>{chatBusy === modelLane ? "WAITING" : "SEND →"}</button></form>
        </section>
      )}

      {tab === "corpus" && <section className="panel corpus-panel"><div className="corpus-summary"><p className="eyebrow">KNOWLEDGE INDEX</p><h3>{corpusItems.length} durable records</h3><span>{evidence.aggregate?.schema?.endsWith("/v1")?`${evidence.aggregate?.unique_evidence_backed_lessons||0} legacy lesson candidates`:`${evidence.aggregate?.unique_evidence_backed_lessons||0} evidence-backed lessons`}</span></div><div className="corpus-search"><label htmlFor="corpus-search">Search the corpus</label><input id="corpus-search" type="search" value={corpusSearch} onChange={event=>setCorpusSearch(event.target.value)} placeholder="Find a question, claim, or passage…"/><span>{filteredCorpus.length} of {corpusItems.length} records</span><button className="secondary" disabled={!selectedCorpusItem} onClick={exportCorpus}>Download record</button></div><div className="discourse-workbench"><aside className="topic-list corpus-index">{filteredCorpus.map((item)=><button className={selectedCorpusItem?.id===item.id?"selected":""} key={item.id} onClick={()=>setSelectedCorpus(item.id)}><span>{item.kind}</span><b>{item.title}</b><small>{item.meta}</small></button>)}</aside><article className="discourse-stage corpus-reader">{!selectedCorpusItem?<div className="empty"><div className="orb">∅</div><h3>{corpusSearch?"No matching records.":"The corpus is empty."}</h3><p>{corpusSearch?"Try a different phrase. Search includes full convergence transcripts.":"Completed convergences, transcripts, findings, and project artifacts will accumulate here."}</p></div>:<><div className="stage-header"><div><p className="eyebrow">{selectedCorpusItem.kind}</p><h3>{selectedCorpusItem.title}</h3></div><b>{selectedCorpusItem.meta}</b></div><p className="stage-question">{selectedCorpusItem.summary}</p>{"finding" in selectedCorpusItem&&<><ReadableArtifact content={selectedCorpusItem.finding.lesson}/>{selectedCorpusItem.finding.evidence&&<blockquote>{selectedCorpusItem.finding.evidence}</blockquote>}</>}{"project" in selectedCorpusItem&&selectedCorpusItem.project.latest?.final_artifact&&<ReadableArtifact content={selectedCorpusItem.project.latest.final_artifact}/>} {"topic" in selectedCorpusItem&&<><div className="archive-transcript"><p className="eyebrow">FULL TRANSCRIPT</p>{!selectedCorpusItem.topic.turns?.length&&<p>No turn-by-turn transcript was preserved for this record.</p>}{selectedCorpusItem.topic.turns?.map((turn)=><section className={`discourse-turn ${turn.role}`} key={turn.step}><div><b>TURN {turn.step} · {turn.role}</b><span>{turn.latency_ms} ms · {turn.chain_hash?.slice(0,12)}…</span></div><ReadableArtifact content={turn.output}/></section>)}</div>{selectedCorpusItem.topic.final_artifact&&<div className="archive-synthesis"><p className="eyebrow">FINAL TURN · UNVERIFIED</p><ReadableArtifact content={selectedCorpusItem.topic.final_artifact}/></div>}</>}</>}</article></div></section>}

      {tab === "proof" && (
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
          <div className="evidence-notes">
            <div><span>TRANSFER</span><p>Scores must hold when the surface form changes—not only on the practiced prompt.</p></div>
            <div><span>REPAIR</span><p>Recovery is measured after observable failure, never inferred from confident prose.</p></div>
            <div><span>MEMORY</span><p>A lesson remains provisional until a later, distinct scenario validates it.</p></div>
          </div>
        </section>
      )}

      {tab === "system" && (
        <section className="panel">
          <div className="system-grid">
            <div>
              <label>HIVE WORKSPACE · ARENA</label>
              <code>~/.arena/hive/projects</code>
            </div>
            <div>
              <label>GOVERNOR TRAINING · {health?.council ? "COUNCIL READY" : "SNAPSHOT"}</label>
              <code>~/.council/arena</code>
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

        </div>
        <footer><span>ARENA / EVIDENCE-GOVERNED RESEARCH</span><span>Every claim keeps its source.</span></footer>
      </section>
    </main>
  );
}

function NavIcon({tab}:{tab:Tab}) {
  const paths:Record<Tab,ReactNode>={
    discourse:<><path d="M4 5.5h16v10H9l-5 4v-14Z"/><path d="M8 9h8M8 12h5"/></>,
    projects:<><circle cx="12" cy="12" r="2.5"/><circle cx="5" cy="6" r="2"/><circle cx="19" cy="6" r="2"/><circle cx="5" cy="18" r="2"/><circle cx="19" cy="18" r="2"/><path d="m7 7 3 3m4 0 3-3m-7 7-3 3m7-3 3 3"/></>,
    corpus:<><path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3V4Z"/><path d="M8 4v16M11 8h5M11 12h5"/></>,
    training:<><path d="M4 17 12 4l8 13"/><path d="M7 17h10M9.5 13h5"/></>,
    models:<><circle cx="8" cy="12" r="4"/><circle cx="16" cy="12" r="4"/><path d="M12 8v8"/></>,
    battle:<><path d="m6 5 12 14M18 5 6 19"/><circle cx="6" cy="5" r="1"/><circle cx="18" cy="5" r="1"/></>,
    proof:<><path d="M6 3h9l3 3v15H6V3Z"/><path d="M15 3v4h4M9 12l2 2 4-5"/></>,
    system:<><circle cx="12" cy="12" r="3"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3M4.9 4.9 7 7m10 10 2.1 2.1M19.1 4.9 17 7M7 17l-2.1 2.1"/></>,
    gemma:<circle cx="12" cy="12" r="7"/>,qwen:<path d="M5 5h14v14H5z"/>
  };
  return <svg viewBox="0 0 24 24" aria-hidden="true">{paths[tab]}</svg>;
}

function Stat({ label, value }: { label: string; value: number | undefined }) {
  return (
    <div>
      <span>{label}</span>
      <strong>{value ?? "—"}</strong>
    </div>
  );
}

function ReadableArtifact({ content }: { content: string }) {
  let structured: unknown = null;
  if (content.length <= 12_000) {
    try { const parsed: unknown = JSON.parse(content); if (parsed && typeof parsed === "object") structured = parsed; } catch {}
  }
  if (!structured) return <div className="artifact-prose">{content.slice(0, 12_000).split(/\n{2,}/).slice(0, 40).map((part, index) => <p key={index}>{part}</p>)}</div>;
  let nodes = 0;
  const render = (value: unknown, depth: number): ReactNode => {
    if (++nodes > 80) return <p>Additional detail omitted.</p>;
    if (depth > 4) return <p>Nested detail omitted.</p>;
    if (typeof value === "string") return <p>{value.slice(0, 4_000)}</p>;
    if (typeof value === "number" || typeof value === "boolean" || value === null) return <p>{String(value)}</p>;
    if (Array.isArray(value)) return <div className="artifact-list">{value.slice(0, 20).map((item, index) => <section key={index}>{render(item, depth + 1)}</section>)}</div>;
    if (typeof value === "object") return <div className="artifact-fields">{Object.entries(value as Record<string, unknown>).filter(([key]) => !["__proto__", "constructor", "prototype"].includes(key)).slice(0, 30).map(([key, item]) => <section key={key}><b>{key.replaceAll("_", " ")}</b>{render(item, depth + 1)}</section>)}</div>;
    return null;
  };
  return <div className="artifact-readable">{render(structured, 0)}</div>;
}
