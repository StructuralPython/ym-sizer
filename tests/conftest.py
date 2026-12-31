"""Lets the tests import the project's `sizer` package: run `python -m pytest tests`."""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
