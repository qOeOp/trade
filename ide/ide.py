"""Entry point: python3 ide/ide.py {check,serve} ... (serve uses the standard library only; check needs jsonschema)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from research_graph.cli import main

sys.exit(main())
