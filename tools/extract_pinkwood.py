"""Extract Pinkwood PKI joist design properties (Canada) into JSON.

Source: raw_materials/Pink Wood/24-06_SpecifierGuide_CDN+rev2 (PK Joists).pdf, p.2
Output: data/pinkwood/pki_joists.json

Usage (needs pdfplumber, a dev-only dependency):
    python tools/extract_pinkwood.py
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ewp_common import (  # noqa: E402
    RAW, DATA, check, depth_in, force, length, moment, num, page_text, reaction_pair,
    shear_K, stiffness_EI, weight, write_json,
)

PDF = RAW / "Pink Wood" / "24-06_SpecifierGuide_CDN+rev2 (PK Joists).pdf"
PAGE = 2
TABLE_CROP = (630, 100, 1224, 792)  # right half of the landscape spread: the table only

# Series and depth sequence as laid out in the table (series labels sit in merged cells)
LAYOUT = [
    ("PKI 10", ["9-1/2", "11-7/8", "14"]),
    ("PKI 20", ["9-1/2", "11-7/8", "14", "16"]),
    ("PKI 23", ["9-1/2", "11-7/8", "14", "16"]),
    ("PKI 35 Plus", ["9-1/2", "11-7/8", "14", "16"]),
    ("PKI 40", ["9-1/2", "11-7/8", "14", "16", "18", "20", "22", "24"]),
    ("PKI 50", ["11-7/8", "14", "16", "18", "20", "22", "24"]),
]

# Flange width (in.) from the series list on p.2: 2x3 flanges are 2-1/2" wide, 2x4 are 3-1/2"
FLANGE_WIDTH_IN = {"PKI 10": 2.5, "PKI 20": 2.5, "PKI 23": 2.5, "PKI 35 Plus": 3.5, "PKI 40": 3.5, "PKI 50": 3.5}

ROW = re.compile(r"(?P<depth>\d+(?:[- ]\d/\d)?)\s+(?P<weight>\d\.\d)\s+(?P<rest>(?:\d[\d.]*\s*){13})$")


def extract() -> dict:
    rows = [m for line in page_text(PDF, PAGE, TABLE_CROP).splitlines() if (m := ROW.search(line.strip()))]
    expected = [(s, d) for s, depths in LAYOUT for d in depths]
    check(len(rows) == len(expected), f"Expected {len(expected)} rows, found {len(rows)}")
    joists = []
    for m, (series, depth) in zip(rows, expected):
        d_in = depth_in(m["depth"])
        check(d_in == depth_in(depth), f"{series}: row depth {m['depth']} != layout {depth}")
        v = [num(t) for t in m["rest"].split()]
        mr, vr, e_min_n, e_min_y, e4_n, e4_y, i35_n, i35_y, i55_n, i55_y, ei, k = v
        end_min = 1.5 if d_in <= 16 else 2.5  # footnote (1)
        joists.append(
            {
                "manufacturer": "Pinkwood",
                "product": "PKI",
                "series": series,
                "depth": length(d_in),
                "flange_width": length(FLANGE_WIDTH_IN[series]),
                "weight": weight(num(m["weight"])),
                "EI": stiffness_EI(ei),
                "M_r": moment(mr),
                "V_r": force(vr),
                "reactions": {
                    f"end_{end_min:g}in": reaction_pair(e_min_n, e_min_y),
                    "end_4in": reaction_pair(e4_n, e4_y),
                    "intermediate_3.5in": reaction_pair(i35_n, i35_y),
                    "intermediate_5.5in": reaction_pair(i55_n, i55_y),
                },
                "shear_deflection_K": shear_K(k),
                "source_page": PAGE,
            }
        )
    return {
        "source": {
            "document": "PKjoist Specifier Guide (Canada)",
            "doc_id": "24-06 SpecifierGuide CDN rev2",
            "edition": "2024-06 rev2",
            "file": f"raw_materials/Pink Wood/{PDF.name}",
            "page": PAGE,
            "table": "Physical Design Properties for PKI Joists",
            "evaluation": "CCMC 14001-R",
        },
        "basis": "CSA O86 limit states design; factored resistances, standard term load duration",
        "notes": [
            "Minimum end reaction is based on 1-1/2 in. bearing for 9-1/2 in. to 16 in. joists and 2-1/2 in. bearing for 18 in. to 24 in. joists.",
            "Maximum end reaction is based on 4 in. bearing for all joists.",
            "The guide gives K without an equation; the standard form is delta = 5 w l^4 / (384 EI) + w l^2 / K for a simple-span uniform load (w lb/in., l in.).",
            "PKI 15 appears in the series list on p.2 but has no row in the design properties table.",
            "Flange widths come from the series list (2x3 or 2x4 flanges), not from the design properties table.",
        ],
        "joists": joists,
    }


if __name__ == "__main__":
    write_json(DATA / "pinkwood" / "pki_joists.json", extract())
