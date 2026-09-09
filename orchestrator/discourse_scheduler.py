#!/usr/bin/env python3
"""Low-cost cadence consumer for the durable Hive discourse configuration."""
import os, subprocess, time
from pathlib import Path

runner=Path(__file__).with_name("discourse_runner.py")
while True:
    subprocess.run(["python3",str(runner),"--action","tick"],cwd=runner.parents[1],env=os.environ.copy(),check=False,timeout=360)
    time.sleep(15)
