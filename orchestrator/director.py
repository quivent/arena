"""Constrained curriculum Director for Arena."""
from __future__ import annotations

import hashlib
import json
import os
import urllib.request

DIRECTOR_SCHEMA = "council.arena-director-decision/v1"
VERIFIER_VERSION = "arena.verify-artifact/v1"
CAPABILITIES = ("byte_fidelity", "transfer", "tool_execution", "truthful_calibration", "evidence_quality", "self_repair")
RUBRIC_TO_SCENARIOS = {
    "correctness": (0, 3), "transfer": (1, 4),
    "self_repair": (5,), "evidence_quality": (2, 4),
}
LOCAL_IDENTITIES = {"executor": "qwen", "critic": "gemma", "director": "curriculum-controller"}

def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))

def _evidence_window(records, limit=12):
    if len(records) > limit:
        raise ValueError(f"director evidence exceeds bounded window of {limit}")
    allowed = []
    for record in records:
        verdict = record.get("verdict", {})
        allowed.append({
            "cycle": record.get("cycle"),
            "scenario_index": record.get("scenario_index"),
            "verification_passed": bool(record.get("verification", {}).get("passed")),
            "measured_score": verdict.get("measured_score", 0),
            "rubric": {key: verdict.get(key) for key in RUBRIC_TO_SCENARIOS},
            "next_mutation": str(verdict.get("next_mutation", ""))[:500],
        })
    return allowed

def _shortlist(records, scenario_count):
    attempts = [0] * scenario_count
    for record in records:
        index = record.get("scenario_index")
        if isinstance(index, int) and 0 <= index < scenario_count:
            attempts[index] += 1
    least = min(attempts)
    candidates = [index for index, count in enumerate(attempts) if count == least]
    if least == 0:
        return candidates, "cover the least-tested capability before repeating exercises"
    averages = {}
    for dimension in RUBRIC_TO_SCENARIOS:
        values = [record.get("rubric", {}).get(dimension) for record in records]
        numeric = [value for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)]
        averages[dimension] = sum(numeric) / len(numeric) if numeric else 0
    weakest = min(averages, key=averages.get)
    targeted = [index for index in RUBRIC_TO_SCENARIOS[weakest] if index in candidates]
    return targeted or candidates, f"target weakest measured dimension: {weakest} ({averages[weakest]:.1f})"

def _advisor_choice(endpoint, model, evidence, candidates, timeout, director_token=""):
    prompt = (
        "Choose exactly one scenario_index from " + str(candidates) + ". You may select curriculum only; "
        "you cannot grade, verify, promote memory, or stop training. Return only JSON with scenario_index "
        "(integer) and rationale (nonempty string <=300 chars). Bounded evidence: " + _canonical(evidence)
    )
    body = json.dumps({"model": model, "messages": [
        {"role": "system", "content": "You are Arena's constrained curriculum advisor. Never claim success."},
        {"role": "user", "content": prompt},
    ], "temperature": 0, "max_tokens": 180, "stream": False}).encode()
    headers = {"Content-Type": "application/json"}
    if director_token:
        headers["X-Arena-Director-Token"] = director_token
    request = urllib.request.Request(endpoint, data=body, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.load(response)
    message = payload["choices"][0]["message"]
    if message.get("tool_calls") or message.get("function_call"):
        raise ValueError("advisor attempted a tool call")
    text = message["content"].strip()
    start, end = text.find("{"), text.rfind("}")
    advice = json.loads(text[start:end + 1])
    if set(advice) != {"scenario_index", "rationale"}:
        raise ValueError("advisor response must use the closed Director schema")
    index, rationale = advice.get("scenario_index"), advice.get("rationale")
    if type(index) is not int or not 0 <= index < len(CAPABILITIES) or index not in candidates or not isinstance(rationale, str) or not rationale.strip() or len(rationale) > 300:
        raise ValueError("advisor response violates Director schema or shortlist")
    return index, rationale.strip()

def decide(records, scenario_count, *, advisor_endpoint=None, advisor_model=None, director_token=None, timeout=8):
    """Choose curriculum only; verification and acceptance remain external."""
    evidence = _evidence_window(records)
    candidates, reason = _shortlist(evidence, scenario_count)
    selected = candidates[0]
    advisor = {"mode": "deterministic", "status": "not_configured", "model": None}
    endpoint = advisor_endpoint if advisor_endpoint is not None else os.environ.get("DIRECTOR_GATEWAY", "").strip()
    model = advisor_model if advisor_model is not None else os.environ.get("DIRECTOR_MODEL", "director").strip()
    token = director_token if director_token is not None else os.environ.get("ARENA_DIRECTOR_TOKEN", "")
    if endpoint:
        try:
            selected, rationale = _advisor_choice(endpoint, model, evidence, candidates, timeout, token)
            reason = f"advisor selected from deterministic shortlist: {rationale}"
            advisor = {"mode": "advisory_model", "status": "accepted", "model": model}
        except Exception as exc:
            advisor = {"mode": "deterministic_fallback", "status": "rejected", "model": model, "error": type(exc).__name__}
    replay_root = {"records": evidence, "verifier_version": VERIFIER_VERSION, "identities": LOCAL_IDENTITIES}
    return {
        "schema": DIRECTOR_SCHEMA,
        "evidence_sha256": hashlib.sha256(_canonical(replay_root).encode()).hexdigest(),
        "evidence_records": len(evidence),
        "verifier_version": VERIFIER_VERSION,
        "identities": LOCAL_IDENTITIES,
        "advisor": advisor, "candidate_scenarios": candidates,
        "selected_scenario": selected, "target_capability": CAPABILITIES[selected],
        "reason": reason, "authority": "curriculum_only",
    }
