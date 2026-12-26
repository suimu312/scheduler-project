"""Compatibility launcher for the current workbench."""
from pathlib import Path
import runpy
import sys
TARGET = Path(__file__).resolve().parents[1] / 'flowpilot-current/launch.py'
if __name__ == '__main__':
    sys.argv = [str(TARGET), '--configure']
    runpy.run_path(str(TARGET), run_name='__main__')
