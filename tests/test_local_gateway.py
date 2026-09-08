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

if __name__ == "__main__":
    unittest.main()
