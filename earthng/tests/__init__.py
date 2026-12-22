"""The unit tests of EarthNG.

    .venv\\Scripts\\python.exe -m unittest discover -s earthng -p "test_*.py"
    .venv\\Scripts\\python.exe -m unittest discover -s earthng -p "test_knock.py"

A test imports the modules of earthng/, the tools of earthng/tools and the helpers of other tests by
their bare names, as the scripts themselves do: the three folders go on the path here.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent / 'tools', HERE.parent):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
