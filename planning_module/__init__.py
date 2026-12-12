"""Planning module: makes the folder importable from the repo root."""
import sys
from pathlib import Path

# Let the module's files find each other (e.g. "from contracts import ...")
# even when it is imported from another folder.
sys.path.insert(0, str(Path(__file__).resolve().parent))