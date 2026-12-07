"""Entry point: python3 ide/ide.py {check,serve} ... (serve uses the standard library and the product's standard-library
`shared.http` module only; check needs jsonschema)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product's shared package
sys.path.insert(0, str(Path(__file__).resolve().parent))

from research_graph.cli import main

sys.exit(main())
