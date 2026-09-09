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
        self.assertEqual(GATEWAY.tools_for_request("qwen", False), [GATEWAY.SHELL_TOOL])
        self.assertTrue(GATEWAY.is_director_request({"X-Arena-Director-Token":"secret"},"secret"))
        self.assertFalse(GATEWAY.is_director_request({"X-Arena-Director-Token":"wrong"},"secret"))
        self.assertFalse(GATEWAY.is_director_request({"X-Arena-Director-Token":""},""))
        self.assertFalse(GATEWAY.is_director_request({"X-Arena-Director-Token":"much-longer-wrong-token"},"x"))
        self.assertFalse(GATEWAY.director_response_is_safe({"tool_calls":[{"function":{"name":"shell"}}]}))

if __name__ == "__main__":
    unittest.main()
