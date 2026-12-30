"""Extract Nordic Joist design properties (Canada) into JSON.

Source: raw_materials/Nordic/NS-GT3-CA-en_Nordic_Joist_Technical_Guide_2024-08-01_0.pdf
        p.17 (residential, NI-20 to NI-90) and p.76 (light-commercial, NI-80x)
Output: data/nordic/ni_joists.json

Usage (needs pdfplumber, a dev-only dependency):
    python tools/extract_nordic.py
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ewp_common import (  # noqa: E402
    RAW, DATA, check, depth_in, force, length, moment, num, page_text, reaction_pair,
    shear_K, stiffness_EI, weight, write_json,
)

PDF = RAW / "Nordic" / "NS-GT3-CA-en_Nordic_Joist_Technical_Guide_2024-08-01_0.pdf"

# Depth groups as laid out in the tables (depth labels sit in merged cells)
LAYOUT = {
    17: [
        ("9-1/2", ["NI-20", "NI-40x", "NI-60", "NI-80"]),
        ("11-7/8", ["NI-20", "NI-40x", "NI-60", "NI-80", "NI-90"]),
        ("14", ["NI-40x", "NI-60", "NI-80", "NI-90"]),
        ("16", ["NI-60", "NI-80", "NI-90"]),
    ],
    76: [("18", ["NI-80x"]), ("20", ["NI-80x"]), ("22", ["NI-80x"]), ("24", ["NI-80x"])],
}
APPLICATION = {17: "residential", 76: "light commercial"}

# Flange lumber and web from the product panels on p.17 and p.76. Flange width is the
# dressed width of the flange lumber laid flat: 2x3 = 2-1/2 in., 2x4 = 3-1/2 in.
FLANGES = {
    "NI-20": ("2x3 S-P-F No. 2", 2.5, "3/8 in."),
    "NI-40x": ("2x3 1950f MSR", 2.5, "3/8 in."),
    "NI-60": ("2x3 2100f MSR", 2.5, "3/8 in."),
    "NI-80": ("2x4 2100f MSR", 3.5, "3/8 in."),
    "NI-90": ("2x4 2400f MSR", 3.5, "7/16 in."),
    "NI-80x": ("2x4 2100f MSR", 3.5, "7/16 in."),
}

ROW = re.compile(r"(?:(?P<depth>\d+(?:-\d/\d)?)\"\s+)?(?P<series>NI-\d+x?)\s+(?P<rest>(?:[\d,.]+\s*){14})$")


def extract() -> dict:
    joists = []
    for page, layout in LAYOUT.items():
        expected = [(d, s) for d, series in layout for s in series]
        rows = [m for line in page_text(PDF, page).splitlines() if (m := ROW.search(line.strip()))]
        check([m["series"] for m in rows] == [s for _, s in expected], f"p.{page}: series order does not match layout")
        for m, (depth, series) in zip(rows, expected):
            check(not m["depth"] or m["depth"] == depth, f"p.{page}: depth label {m['depth']} on a {depth} row")
            v = [num(t) for t in m["rest"].split()]
            ei, mr, vr, i35_n, i35_y, i55_n, i55_y, e175_n, e175_y, e4_n, e4_y, k, w = v
            lumber, bf, web = FLANGES[series]
            joists.append(
                {
                    "manufacturer": "Nordic",
                    "product": "Nordic Joist",
                    "series": series,
                    "application": APPLICATION[page],
                    "depth": length(depth_in(depth)),
                    "flange_width": length(bf),
                    "flange_lumber": lumber,
                    "web": f"{web} OSB",
                    "weight": weight(w),
                    "EI": stiffness_EI(ei),
                    "M_r": moment(mr),
                    "V_r": force(vr),
                    "reactions": {
                        "end_1.75in": reaction_pair(e175_n, e175_y),
                        "end_4in": reaction_pair(e4_n, e4_y),
                        "intermediate_3.5in": reaction_pair(i35_n, i35_y),
                        "intermediate_5.5in": reaction_pair(i55_n, i55_y),
                    },
                    "shear_deflection_K": shear_K(k),
                    "source_page": page,
                }
            )
    return {
        "source": {
            "document": "Nordic Joist Technical Guide (Canada)",
            "doc_id": "NS-GT3",
            "edition": "Version 2024-08-01",
            "file": f"raw_materials/Nordic/{PDF.name}",
            "pages": list(LAYOUT),
            "table": "Nordic Joist - Design Properties",
        },
        "basis": "CSA O86:19 limit states design; factored resistances, standard term load duration (K_D = 1.0)",
        "notes": [
            "Reactions with web_stiffeners are the published 'w/ BS' (bearing stiffener) values.",
            "Minimum bearing length is 1-3/4 in. at end bearings and 3-1/2 in. at intermediate bearings; interpolation between 1-3/4 and 4 in. (end) and 3-1/2 and 5-1/2 in. (intermediate) is permitted.",
            "The factored vertical (bearing) linear load resistance is 2,900 lbf/ft without bearing stiffeners.",
            "Deflection: delta = 5 w l^4 / (384 EI) + w l^2 / K (uniform load) or P l^3 / (48 EI) + 2 P l / K (centre-point load); w lb/in., l in.",
            "Flange widths are the dressed widths of the flange lumber (2x3 = 2-1/2 in., 2x4 = 3-1/2 in.); they are not printed in the design properties table.",
        ],
        "joists": joists,
    }


if __name__ == "__main__":
    write_json(DATA / "nordic" / "ni_joists.json", extract())
