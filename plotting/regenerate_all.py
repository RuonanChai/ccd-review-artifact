"""Regenerate the manuscript figures and the two data tables into ../paper/figures and ../paper/generated.

[artifact] plot_fig07_frames.py (Fig. 7) needs archived 640x360 frame captures that are not distributed (screenshots are
excluded from the artifact); it is skipped when its inputs are absent. Every other script reads only data/.
"""
import os
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = ["plot_fig01_architecture.py", "plot_fig02_workload.py", "plot_fig03_reversal.py", "plot_fig04_window.py",
           "plot_fig05_ablation.py", "plot_fig06_primary.py", "plot_fig07_frames.py", "plot_fig08_queue.py",
           "plot_extra_wire.py", "make_tables.py", "bridge_table.py"]  # Figs. 1-8, the artifact-only wire figure, Tables 3-4
NEEDS_FRAMES = {"plot_fig07_frames.py"}

if __name__ == "__main__":
    os.chdir(HERE)
    sys.path.insert(0, str(HERE))
    (HERE.parent / "paper" / "figures").mkdir(parents=True, exist_ok=True)
    (HERE.parent / "paper" / "generated").mkdir(parents=True, exist_ok=True)
    skipped = []
    for s in SCRIPTS:
        if s in NEEDS_FRAMES and not (HERE.parent / "data" / "qualitative_lod" / "selection.csv").exists():
            print("== skip", s, "(frame captures not distributed)")
            skipped.append(s)
            continue
        print("==", s)
        runpy.run_path(str(HERE / s), run_name="__main__")
    print("skipped:", skipped)
