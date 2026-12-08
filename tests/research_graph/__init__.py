"""The IDE's research graph service runs with `ide/` on its import path (ide/ide.py), so its package is imported here
as `research_graph`, as the service imports it, once for every module of this package before any of them loads."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ide"))
