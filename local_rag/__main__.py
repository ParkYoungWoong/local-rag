"""`python -m local_rag ...` runs the same command as `local-rag ...` (use the install folder's .venv Python)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cli  # noqa: E402

raise SystemExit(cli.main())
