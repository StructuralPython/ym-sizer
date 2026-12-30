"""Regenerate every data/ JSON file from the PDFs in raw_materials/.

Usage (needs pdfplumber: pip install -r tools/requirements.txt):
    python tools/extract_all.py
"""

import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent

for name in ("weyerhaeuser", "roseburg", "westfraser", "pinkwood", "nordic"):
    runpy.run_path(str(HERE / f"extract_{name}.py"), run_name="__main__")

runpy.run_path(str(HERE / "check_shapes.py"), run_name="__main__")
