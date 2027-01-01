"""Extract West Fraser LVL (Canada) specified strengths into YAML.

Source: raw_materials/West Fraser/LVL-UsersGuide-CANADA-2025-v1.0.pdf, pp.5, 11, 15, 19
Output: sizer/data/westfraser/lvl_specified_strengths.yml

Usage (needs pdfplumber, a dev-only dependency):
    python tools/extract_westfraser.py
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ewp_common import RAW, DATA, check, depth_factor, num, page_text, scl_grade, source_block, write_yaml  # noqa: E402

PDF = RAW / "West Fraser" / "LVL-UsersGuide-CANADA-2025-v1.0.pdf"

# (grade, stress class, page of the specified strengths table, widths (in.) in the guide)
SOURCES = [
    ("2.0E", "3100Fb", 5, [1.75, 3.5]),
    ("1.9E", "3000Fb", 11, [1.75]),
    ("1.8E", "3000Fb", 19, [1.5, 1.75, 3.5]),
]
# 1.8E also has a table on p.15 (1-1/2 in. section). It matches p.19 except E (see notes).
CROSS_CHECK_1_8E_PAGE = 15

PATTERNS = {
    "E": r"Modulus of Elasticity E = ([\d.]+) x 10\^6 psi",
    "f_b": r"Bending Stress F = (\d+) psi",
    "f_v": r"Fv = (\d+) psi",
    "f_cp": r"Fc\(perp\) = (\d+) psi",
    "f_c": r"Fc\(para\) = (\d+) psi",
    "exponent": r"\(12/d\)\^\(1/([\d.]+)\)",
}


def read_page(page: int) -> dict:
    text = page_text(PDF, page)
    out = {}
    for key, pat in PATTERNS.items():
        m = re.search(pat, text)
        check(m is not None, f"p.{page}: no match for {key}")
        out[key] = m[1]
    return out


def extract() -> dict:
    grades = []
    for grade, stress_class, page, widths in SOURCES:
        v = read_page(page)
        check(v["E"] == grade[:-1], f"p.{page}: E {v['E']} x10^6 does not match grade {grade}")
        notes = {}
        if grade == "1.8E":
            alt = read_page(CROSS_CHECK_1_8E_PAGE)
            for key in ("f_b", "f_v", "f_cp", "f_c", "exponent"):
                check(alt[key] == v[key], f"1.8E {key}: p.{CROSS_CHECK_1_8E_PAGE} != p.{page}")
            check(alt["E"] == "1.9", "Expected the known E discrepancy on p.15; re-check the source")
            notes["E"] = (
                f"p.{page} (1-3/4 in. and 3-1/2 in. section) gives 1.8 x 10^6 psi; the 1-1/2 in. section on "
                f"p.{CROSS_CHECK_1_8E_PAGE} prints 1.9 x 10^6 psi with otherwise identical values. "
                "1.8 x 10^6 matches the grade name; confirm with West Fraser."
            )
        E_psi = round(float(v["E"]) * 10**6)
        grades.append(
            scl_grade(
                manufacturer="West Fraser",
                product="West Fraser LVL",
                material="LVL",
                grade=grade,
                stress_class=f"{stress_class} {grade}",
                orientation="beam",
                widths_in=widths,
                source_page=page,
                E=(E_psi, notes.get("E")),
                f_b=int(v["f_b"]),
                f_cp=(int(v["f_cp"]), "Joist (edgewise) orientation."),
                f_c=int(v["f_c"]),
                f_v=(int(v["f_v"]), "Joist (edgewise) orientation."),
                factors=[
                    depth_factor(
                        exponent=round(1 / num(v["exponent"]), 6),
                        exponent_published=f"1/{v['exponent']}",
                        source=f"West Fraser LVL User's Guide, p. {page}, note 1",
                    )
                ],
            )
        )
    return {
        "source": source_block(
            document="West Fraser LVL User's Guide - Canada",
            doc_id="LVL-UsersGuide-CANADA-2025-v1.0",
            edition="2025-12-01",
            file=f"raw_materials/West Fraser/{PDF.name}",
            pages=[s[2] for s in SOURCES],
            table="Specified Strengths (Standard Term)",
            cross_checked_against=f"1.8E: p.{CROSS_CHECK_1_8E_PAGE} (identical except E, see the 1.8E E note)",
        ),
        "basis": "CSA O86 limit states design; specified strengths, standard term load duration",
        "notes": [
            "f_b is for a 12 in. depth; for other depths apply the K_Zb depth factor in each grade's factors.",
            "f_cp and E shall not be increased for duration of load.",
            "f_t, G and SG are not published in this guide.",
            "2750Fb 1.7E LVL (pp.24-25) has factored resistance tables only; no specified strengths are published, so it is not included.",
            "The 1.8E table on p.19 is titled 'Allowable design stresses' but carries the same values as the 'Specified Strengths (Standard Term)' table on p.15.",
        ],
        "grades": grades,
    }


if __name__ == "__main__":
    write_yaml(DATA / "westfraser" / "lvl_specified_strengths.yml", extract())
