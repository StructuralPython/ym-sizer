"""
Writes beamz_beam_column.yml: beamz9000's results for a 3 m pin-roller member, as the
ymprint `_beam` block makes them, in kN and in kip, with the model as ymprint exports it.

    1.5 kN/m (W) + axial compression of 20 kN (D) and 10 kN (L)
    ULS1: 1.4D, ULS2: 1.25D + 1.5L + 0.4W, ULS3: 0.9D + 1.4W

Run it with a Python that has beamz9000[ymprint,pycba] (0.17 or later):

    python tests/data/make_beamz_beam_column.py
"""

import json
import pathlib

import yaml
from ymprint import exports
from ymprint.plugins import load_plugins

import beamz9000 as bz

BEAM = {
    "spans": ["3 m"],
    "supports": {0: "pin", 1: "roller"},
    "node_labels": ["A", "B"],
    "loads": [
        {"dist": {"w": "1.5 kN/m", "case": "W"}},
        {"point": {"p": "20 kN", "loc": "L", "angle": -90, "case": "D"}},
        {"point": {"p": "10 kN", "loc": "L", "angle": -90, "case": "L"}},
    ],
    "load_combos": {"forces": {
        "ULS1": {"D": 1.4},
        "ULS2": {"D": 1.25, "L": 1.5, "W": 0.4},
        "ULS3": {"D": 0.9, "W": 1.4},
    }},
    "results": ["forces", "axial", "reactions"],
}
UNITS = {"kn": {"force": "kN"}, "kip": {"force": "kip"}}


def main() -> None:
    load_plugins()  # beamz9000's export serializer for the model
    beam = bz.parse_beam(BEAM)
    out = {}
    for key, units in UNITS.items():
        results = beam.analyze(units=units).to_dict()
        out[key] = json.loads(exports.dumps(results))
    path = pathlib.Path(__file__).with_name("beamz_beam_column.yml")
    path.write_text(
        f"# Made by {pathlib.Path(__file__).name}, with beamz9000 {bz.__version__}.\n"
        + yaml.safe_dump(out, sort_keys=False, allow_unicode=True, width=1000),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
