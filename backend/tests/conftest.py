"""Shared test config — ensures backend/ is on sys.path so `import app.x` works."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
