"""Extract Pinkwood PKI joist design properties (Canada) into YAML.

Source: raw_materials/Pink Wood/24-06_SpecifierGuide_CDN+rev2 (PK Joists).pdf, p.2
Output: sizer/data/pinkwood/pki_joists.yml

Usage (needs pdfplumber, a dev-only dependency):
    python tools/extract_pinkwood.py
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ewp_common import (  # noqa: E402
    RAW, DATA, check, depth_in, ijoist, num, page_text, reaction_pair, source_block, write_yaml,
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

# From the series list on p.2: flange size (width x thickness, in.), flange lumber and webstock
FLANGES = {
    "PKI 10": (2.5, 1.5, "2x3 solid sawn"),
    "PKI 20": (2.5, 1.5, "2x3 solid sawn"),
    "PKI 23": (2.5, 1.5, "2x3 solid sawn"),
    "PKI 35 Plus": (3.5, 1.5, "2x4 solid sawn"),
    "PKI 40": (3.5, 1.5, "2x4 solid sawn"),
    "PKI 50": (3.5, 1.5, "2x4 solid sawn"),
}


def web(series: str, d_in: float) -> str:
    if series in ("PKI 23", "PKI 50") or (series == "PKI 40" and d_in >= 18):
        return "7/16 in. OSB"
    return "3/8 in. OSB"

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
        bf, tf, material = FLANGES[series]
        joists.append(
            ijoist(
                manufacturer="Pinkwood",
                product="PKI",
                series=series,
                depth_in=d_in,
                flange_width_in=bf,
                flange_thickness_in=tf,
                flange_material=material,
                web=web(series, d_in),
                weight_plf=num(m["weight"]),
                EI=ei,
                M_r=mr,
                V_r=vr,
                K=k,
                reactions=[
                    *reaction_pair("end", end_min, e_min_n, e_min_y),
                    *reaction_pair("end", 4, e4_n, e4_y),
                    *reaction_pair("intermediate", 3.5, i35_n, i35_y),
                    *reaction_pair("intermediate", 5.5, i55_n, i55_y),
                ],
                source_page=PAGE,
            )
        )
    return {
        "source": source_block(
            document="PKjoist Specifier Guide (Canada)",
            doc_id="24-06 SpecifierGuide CDN rev2",
            edition="2024-06 rev2",
            file=f"raw_materials/Pink Wood/{PDF.name}",
            pages=[PAGE],
            table="Physical Design Properties for PKI Joists",
            evaluation="CCMC 14001-R",
        ),
        "basis": "CSA O86 limit states design; factored resistances, standard term load duration",
        "notes": [
            "Minimum end reaction is based on 1-1/2 in. bearing for 9-1/2 in. to 16 in. joists and 2-1/2 in. bearing for 18 in. to 24 in. joists.",
            "Maximum end reaction is based on 4 in. bearing for all joists.",
            "The guide gives K without an equation; the standard form is delta = 5 w l^4 / (384 EI) + w l^2 / K for a simple-span uniform load (w lb/in., l in.).",
            "PKI 15 appears in the series list on p.2 but has no row in the design properties table.",
            "Flange size, flange lumber and web come from the series list on p.2, not from the design properties table.",
        ],
        "joists": joists,
    }


if __name__ == "__main__":
    write_yaml(DATA / "pinkwood" / "pki_joists.yml", extract())
