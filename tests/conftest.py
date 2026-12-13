import sys
from pathlib import Path

# Make the project root importable so `import src...` works without installation.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
