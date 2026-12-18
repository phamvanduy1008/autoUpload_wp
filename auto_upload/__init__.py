"""Paths shared by the desktop client, command line and PDF workers."""
import sys
import os
from pathlib import Path

ROOT = (Path(os.environ["CATALOGUE_WORKSPACE"]).resolve() if os.getenv("CATALOGUE_WORKSPACE")
        else Path(sys.executable).resolve().parent if getattr(sys,"frozen",False)
        else Path(__file__).resolve().parent.parent)
HOME = ROOT / "automation_data"
ENV_FILE = ROOT / ".env"

# Older Windows installs keep optional dependencies here. Prefer the active venv.
_local = ROOT / ".phase0_lib"
if _local.is_dir() and str(_local) not in sys.path:
    sys.path.append(str(_local))
