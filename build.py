#!/usr/bin/env python3
import subprocess, sys
cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
       "--name", "puppy-sync", "--collect-all", "synccore", "puppy_sync.py"]
print("Running:", " ".join(cmd)); raise SystemExit(subprocess.call(cmd))
