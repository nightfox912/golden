import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["SIE_API_KEY"] = ""          # tests never call SIE: every message is an offline draft
os.environ["GOLDEN_SEAL_KEY"] = ""   # set, so .env cannot fill it in; tests that sign set their own key
