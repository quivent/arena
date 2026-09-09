import importlib.util
import os
import signal
import subprocess
import sys
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "local" / "launch.py"
SPEC = importlib.util.spec_from_file_location("arena_local_launch", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
LAUNCH = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = LAUNCH
SPEC.loader.exec_module(LAUNCH)


class LocalLaunchTests(unittest.TestCase):
    def test_sigterm_is_translated_to_graceful_shutdown(self):
        with self.assertRaises(LAUNCH.ShutdownRequested):
            LAUNCH.request_shutdown(signal.SIGTERM, None)

    def test_stop_all_terminates_every_child_process_group(self):
        processes = [
            subprocess.Popen(["/bin/sh", "-c", "/bin/sleep 30"], start_new_session=True)
            for _ in range(2)
        ]
        process_groups = [os.getpgid(process.pid) for process in processes]
        try:
            LAUNCH.stop_all(processes, term_timeout=2, kill_timeout=2)
            for process, process_group in zip(processes, process_groups):
                self.assertIsNotNone(process.poll())
                with self.assertRaises(ProcessLookupError):
                    os.killpg(process_group, 0)
        finally:
            for process, process_group in zip(processes, process_groups):
                if process.poll() is None:
                    os.killpg(process_group, signal.SIGKILL)
                    process.wait(timeout=5)

    def test_lock_contention_is_an_admission_block(self):
        class Finished:
            returncode = 73
            def poll(self): return self.returncode

        with self.assertRaises(LAUNCH.AdmissionBlocked):
            LAUNCH.ensure_alive((Finished(),))


if __name__ == "__main__":
    unittest.main()
