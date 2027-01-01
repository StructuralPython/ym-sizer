"""Init."""
from pathlib import Path

from ymprint.project import data, publish

# Read a data source by name, for example:
#     design = data("design")

# The EWP and CSA O86 reference data (YAML), shipped in the package; see sizer/data/README.md
DATA_DIR = Path(__file__).resolve().parent / "data"
