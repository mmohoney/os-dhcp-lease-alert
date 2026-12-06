"""Runtime data stays outside the source checkout."""
import os
from pathlib import Path
HERE = Path(__file__).resolve().parent
LAB_ROOT = Path(os.environ.get('OPNSENSE_LAB_ROOT', HERE.parent.parent.parent/'lab')).resolve()
RUN_ROOT = Path(os.environ.get('OPNSENSE_LAB_RUN_DIR', LAB_ROOT)).resolve()
