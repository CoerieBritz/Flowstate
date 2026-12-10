"""
The SOAR features behave as they did before their code moved out of
flowstate_backend.py. See soar_replay.py. To accept an intended change:

    py tests/soar_replay.py tests/soar_baseline.json
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


class SoarUnchanged(unittest.TestCase):
    def test_same_traffic_and_messages_give_the_same_results(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "now.json"
            run = subprocess.run([sys.executable, str(HERE / "soar_replay.py"), str(output)],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            self.assertEqual(0, run.returncode, run.stderr[-3000:])
            now = json.loads(output.read_text("utf-8"))
        before = json.loads((HERE / "soar_baseline.json").read_text("utf-8"))
        self.assertEqual(len(before), len(now))
        for was, is_now in zip(before, now):
            name = was.get("poll") or was.get("talk") or was.get("files") or next(iter(was))
            for key in was.keys() | is_now.keys():
                # Not assertEqual: its diff of something this long takes minutes
                self.assertTrue(was.get(key) == is_now.get(key), f'"{name}": {key} is different')


if __name__ == "__main__":
    unittest.main()
