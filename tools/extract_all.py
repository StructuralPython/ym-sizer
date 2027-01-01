"""Regenerate every sizer/data/ YAML file: from the PDFs in raw_materials/, and the CSA O86 values
entered in write_csa_o86.py.

Usage (needs the tools extra):
    uv sync --extra tools
    uv run python tools/extract_all.py
"""

import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent

for name in ("weyerhaeuser", "roseburg", "westfraser", "pinkwood", "nordic"):
    runpy.run_path(str(HERE / f"extract_{name}.py"), run_name="__main__")

runpy.run_path(str(HERE / "write_csa_o86.py"), run_name="__main__")
runpy.run_path(str(HERE / "check_shapes.py"), run_name="__main__")
