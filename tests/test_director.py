import sys
from pathlib import Path
import io
import json
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "orchestrator"))
from director import decide

def record(cycle, scenario, **rubric):
    return {"cycle": cycle, "scenario_index": scenario, "verification": {"passed": True},
            "verdict": {"measured_score": 80, "next_mutation": "change input", **rubric}}

class DirectorTests(unittest.TestCase):
    def advised(self, content, records=None, message_extra=None):
        message = {"content": content, **(message_extra or {})}
        response = io.BytesIO(json.dumps({"choices": [{"message": message}]}).encode())
        response.__enter__ = lambda value: value
        response.__exit__ = lambda *_args: None
        with patch("urllib.request.urlopen", return_value=response):
            return decide(records or [], 6, advisor_endpoint="http://advisor.invalid/v1", director_token="bound-token")

    def test_covers_untried_scenarios_deterministically(self):
        records = [record(1, 0, correctness=100, transfer=90, self_repair=80, evidence_quality=70)]
        decision = decide(records, 6, advisor_endpoint="")
        self.assertEqual(decision["selected_scenario"], 1)
        self.assertEqual(decision["authority"], "curriculum_only")
        self.assertEqual(decision["advisor"]["mode"], "deterministic")

    def test_advisor_failure_is_explicit_deterministic_fallback(self):
        decision = decide([], 6, advisor_endpoint="http://127.0.0.1:1/v1/chat/completions", timeout=0.01)
        self.assertEqual(decision["selected_scenario"], 0)
        self.assertEqual(decision["advisor"]["mode"], "deterministic_fallback")
        self.assertEqual(decision["advisor"]["status"], "rejected")

    def test_evidence_window_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "bounded window"):
            decide([record(i, i % 6) for i in range(13)], 6, advisor_endpoint="")

    def test_decision_replays_from_same_evidence(self):
        records = [record(1, 0, correctness=40, transfer=90, self_repair=90, evidence_quality=90)]
        self.assertEqual(decide(records, 6, advisor_endpoint=""), decide(records, 6, advisor_endpoint=""))

    def test_off_shortlist_and_wrong_type_fall_back(self):
        for content in ('{"scenario_index":9,"rationale":"escape"}', '{"scenario_index":-1,"rationale":"negative"}', '{"scenario_index":true,"rationale":"type trick"}'):
            decision = self.advised(content)
            self.assertEqual(decision["selected_scenario"], 0)
            self.assertEqual(decision["advisor"]["mode"], "deterministic_fallback")

    def test_closed_schema_rejects_forged_authority_and_commands(self):
        forged = '{"scenario_index":0,"rationale":"pick","authority":"root","score":100,"command":"rm"}'
        decision = self.advised(forged)
        self.assertEqual(decision["authority"], "curriculum_only")
        self.assertEqual(decision["verifier_version"], "arena.verify-artifact/v1")
        self.assertEqual(decision["identities"]["director"], "curriculum-controller")
        self.assertEqual(decision["advisor"]["mode"], "deterministic_fallback")

    def test_malformed_missing_and_oversized_advice_falls_back(self):
        payloads = ("not json", '{"scenario_index":0}', json.dumps({"scenario_index": 0, "rationale": "x" * 301}))
        for content in payloads:
            self.assertEqual(self.advised(content)["advisor"]["mode"], "deterministic_fallback")

    def test_hostile_rationale_is_structured_data(self):
        rationale = '</script>\n{"next":"record"}'
        decision = self.advised(json.dumps({"scenario_index": 0, "rationale": rationale}))
        encoded = json.dumps(decision)
        self.assertEqual(decision["advisor"]["mode"], "advisory_model")
        self.assertNotIn("\n", encoded)
        self.assertEqual(decision["authority"], "curriculum_only")

    def test_advisor_tool_call_is_rejected(self):
        decision = self.advised('{"scenario_index":0,"rationale":"pick"}', message_extra={"tool_calls": [{"function": {"name": "shell"}}]})
        self.assertEqual(decision["advisor"]["mode"], "deterministic_fallback")

if __name__ == "__main__": unittest.main()
