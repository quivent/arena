import importlib.util
from pathlib import Path
import unittest

MODULE_PATH = Path(__file__).parents[1] / "local" / "gateway.py"
SPEC = importlib.util.spec_from_file_location("local_gateway", MODULE_PATH)
GATEWAY = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(GATEWAY)

class LocalGatewayTests(unittest.TestCase):
    def test_json_escaped_newline_maps_to_exact_allowlisted_command(self):
        proposed = "printf 'arena.local\\n' | shasum -a 256"
        canonical = GATEWAY.canonicalize_command(proposed)
        self.assertIn(canonical, GATEWAY.ALLOWED_COMMANDS)

    def test_non_allowlisted_command_remains_refused(self):
        self.assertNotIn(GATEWAY.canonicalize_command("uname -a"), GATEWAY.ALLOWED_COMMANDS)

    def test_director_never_receives_execution_tools(self):
        self.assertEqual(GATEWAY.tools_for_request("qwen", True), [])
        self.assertIn(GATEWAY.SHELL_TOOL, GATEWAY.tools_for_request("qwen", False))
        self.assertNotIn(GATEWAY.SHELL_TOOL, GATEWAY.tools_for_request("gemma", False))
        self.assertEqual([tool["function"]["name"] for tool in GATEWAY.tools_for_request("gemma", False)], ["council_report", "sha256_evidence"])
        self.assertTrue(GATEWAY.is_director_request({"X-Arena-Director-Token":"secret"},"secret"))
        self.assertFalse(GATEWAY.is_director_request({"X-Arena-Director-Token":"wrong"},"secret"))
        self.assertFalse(GATEWAY.is_director_request({"X-Arena-Director-Token":""},""))
        self.assertFalse(GATEWAY.is_director_request({"X-Arena-Director-Token":"much-longer-wrong-token"},"x"))
        self.assertFalse(GATEWAY.director_response_is_safe({"tool_calls":[{"function":{"name":"shell"}}]}))

    def test_governor_evidence_hash_is_bounded_and_exact(self):
        result = __import__("json").loads(GATEWAY.execute_tool("sha256_evidence", {"text":"arena"}))
        self.assertEqual(result["utf8_bytes"], 5)
        self.assertEqual(len(result["sha256"]), 64)
        with self.assertRaises(ValueError): GATEWAY.execute_tool("sha256_evidence", {"text":"x"*20_001})

if __name__ == "__main__":
    unittest.main()
