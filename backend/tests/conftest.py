import sys
from pathlib import Path

# Ensure the VORA backend package is importable
_vora_dir = Path(__file__).resolve().parent.parent
if str(_vora_dir) not in sys.path:
    sys.path.insert(0, str(_vora_dir))
