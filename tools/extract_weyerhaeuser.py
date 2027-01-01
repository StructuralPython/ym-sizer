"""Extract Weyerhaeuser (Canada) design values from the manufacturer PDFs into YAML.

Sources (raw_materials/Weyerheauser/):
  - TJ-9505 (LVL PSL LSL).pdf  -> sizer/data/weyerhaeuser/scl_specified_strengths.yml
  - TJ-4500 (TJI Joists).pdf   -> sizer/data/weyerhaeuser/tji_joists.yml

Each value is stored as published (imperial) and converted to the units used by
sizer/lumber_ewp.py (N, mm, MPa). Verify against the source PDF before use.

Usage (needs pdfplumber, a dev-only dependency):
    python tools/extract_weyerhaeuser.py
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ewp_common import (  # noqa: E402
    RAW as RAW_ROOT, DATA, check, depth_factor, depth_in, ijoist, num, page_text, reaction_pair, scl_grade,
    source_block, write_yaml,
)

RAW = RAW_ROOT / "Weyerheauser"
OUT = DATA / "weyerhaeuser"

# --------------------------------------------------------------------------
# SCL specified strengths (TJ-9505, p.4)
# --------------------------------------------------------------------------

SCL_PDF = RAW / "TJ-9505 (LVL PSL LSL).pdf"
SCL_PAGE = 4

# Product heading in the table -> (product name, material type, Fb size-factor exponent
# from footnote 3: multiply fb by (12/d)^exponent, d in inches)
SCL_PRODUCTS = {
    "TimberStrand® LSL": ("TimberStrand LSL", "LSL", 0.092),
    "Microllam® LVL": ("Microllam LVL", "LVL", 0.136),
    "Parallam® PSL": ("Parallam PSL", "PSL", 0.111),
}

# Beam widths from the Factored Resistances table on the same page; None = not tabulated
SCL_WIDTHS_IN = {"1.55E": [1.75, 3.5], "2.0E": [1.75], "1.8E": None, "2.2E": [3.5, 5.25, 7.0]}

# Footnotes referenced by superscripts inside the strengths table (TJ-9505 p.4)
SCL_FOOTNOTES = {
    "6": "Specific gravity of 0.58 may be used for bolts installed perpendicular to face and loaded perpendicular to grain.",
    "7": "Value accounts for large hole capabilities. See Allowable Holes on page 12.",
    "8": "Value shown is for plank orientation.",
    "9": "For column applications, use a specified strength of 800 psi. Alternatively, refer to CCMC 11161-R, Table 4.4.1, footnote 9.",
}

SCL_ROW = re.compile(
    r"^(?P<grade>\d\.\d+E)\s+(?P<orient>Beam|Column)\s+"
    r"(?P<G>[\d,]+)\s+(?P<E>[\d.]+)\s+x\s+106\s+(?P<rest>.+)$"
)
VALUE = re.compile(r"([\d,]+(?:\.\d+)?)(?:\((\d)\))?")


def with_note(value: str, note_key: str) -> tuple:
    return (num(value), SCL_FOOTNOTES[note_key] if note_key else None)


def extract_scl() -> dict:
    text = page_text(SCL_PDF, SCL_PAGE)
    section = text.split("Specified Strengths(1)")[1]
    product = None
    grades = []
    for line in section.splitlines():
        line = line.strip()
        if line in SCL_PRODUCTS:
            product = SCL_PRODUCTS[line]
            continue
        m = SCL_ROW.match(line)
        if not m:
            continue
        vals = VALUE.findall(m["rest"])
        check(len(vals) == 6, f"Expected 6 values after E, got {vals!r} in {line!r}")
        (fb, fb_n), (ft, ft_n), (fcp, fcp_n), (fc, fc_n), (fv, fv_n), (sg, sg_n) = vals
        name, mat, exponent = product
        grades.append(
            scl_grade(
                manufacturer="Weyerhaeuser",
                product=name,
                material=mat,
                grade=m["grade"],
                orientation=m["orient"].lower(),
                widths_in=SCL_WIDTHS_IN[m["grade"]],
                source_page=SCL_PAGE,
                E=round(float(m["E"]) * 1e6),
                G=num(m["G"]),
                f_b=with_note(fb, fb_n),
                f_t=with_note(ft, ft_n),
                f_cp=with_note(fcp, fcp_n),
                f_c=with_note(fc, fc_n),
                f_v=with_note(fv, fv_n),
                SG=num(sg),
                SG_note=SCL_FOOTNOTES[sg_n] if sg_n else None,
                factors=[
                    depth_factor(
                        exponent=exponent,
                        exponent_published=str(exponent),
                        source=f"Weyerhaeuser TJ-9505, p. {SCL_PAGE}, note 3",
                    )
                ],
            )
        )
    check(len(grades) == 4, f"Expected 4 SCL grades, found {len(grades)}")
    return {
        "source": source_block(
            document="Trus Joist Beam, Header, and Column Specifier's Guide (W. Canada)",
            doc_id="TJ-9505",
            edition="April 2023",
            file=f"raw_materials/Weyerheauser/{SCL_PDF.name}",
            pages=[SCL_PAGE],
            table="Specified Strengths and Moduli of Elasticity (Standard Term)",
        ),
        "basis": "CSA O86 limit states design; specified strengths, standard term load duration; dry service only",
        "notes": [
            "To obtain factored resistances, apply the appropriate formulae from CSA O86 to the specified strengths shown.",
            "f_b is for a 12 in. depth; for other depths apply the K_Zb depth factor in each grade's factors.",
            "f_t has been adjusted to reflect the volume effects for most standard applications.",
            "SG is the equivalent specific gravity for lateral connection design only.",
            "E is the modulus used with a separate shear deflection term: delta = 270 w L^4 / (E b d^3) + 28.8 w L^2 / (E b d) (simple span UDL; w plf, L ft, b and d in., E psi).",
            "widths_in lists the beam widths in the Factored Resistances table; null where none are tabulated (1.8E PSL column).",
        ],
        "grades": grades,
    }


# --------------------------------------------------------------------------
# TJI joist design properties (TJ-4500, p.6 and p.18)
# --------------------------------------------------------------------------

TJI_PDF = RAW / "TJ-4500 (TJI Joists).pdf"
TJI_PAGES = (6, 18)

# Flange widths read from the joist figures on p.6 and p.18 (inches)
TJI_FLANGE_WIDTH_IN = {"110": 1.75, "210": 2.0625, "230": 2.3125, "360": 2.3125, "560": 3.5, "560D": 3.5}

# Shear-deflection coefficient from the General Notes deflection formula:
# delta = 22.5 w L^4 / EI + C w L^2 / (d x 10^5)   (w plf, L ft, d in., EI lb-in^2)
TJI_SHEAR_DEFL_COEFF = {"110": 2.67, "210": 2.67, "230": 2.67, "360": 2.67, "560": 2.29, "560D": 2.29}

# Depth groups as laid out in the tables (read from the rendered pages). The depth
# label sits in a merged cell, so its position in the text stream is unreliable;
# the parsed series order and any depth labels found are checked against this.
TJI_LAYOUT = {
    6: [("9½", ["110", "210", "230", "360", "560"]),
        ("117⁄8", ["110", "210", "230", "360", "560"]),
        ("14", ["110", "210", "230", "360", "560"]),
        ("16", ["210", "230", "360", "560"])],
    18: [("18", ["360", "560"]), ("20", ["360", "560"]), ("22", ["560D"]), ("24", ["560D"])],
}

TJI_ROW = re.compile(
    r"^(?:(?P<depth>\d+(?:½|7⁄8)?)\"\s+)?(?P<series>\d{3}D?)\s+(?P<weight>\d\.\d)\s+(?P<rest>.+)$"
)
TJI_VAL = re.compile(r"N\.A\.(?:\(\d\))?|[\d,]+")


def derived_K(d_in: float, C: float) -> float:
    """K (10^6 lbs) equivalent to the TJI shear term, for delta = 5wl^4/(384EI) + wl^2/K.

    C w L^2 / (d 10^5) with w in plf and L in ft equals w' l^2 / K with w' = w/12 lb/in
    and l = 12 L in, so K = 12 d 10^5 / C.
    """
    return round(12 * d_in * 10**5 / C, -3) / 10**6


def extract_tji() -> dict:
    joists = []
    for page in TJI_PAGES:
        expected = [(d, s) for d, series_list in TJI_LAYOUT[page] for s in series_list]
        rows = [m for line in page_text(TJI_PDF, page).splitlines() if (m := TJI_ROW.match(line.strip()))]
        check([m["series"] for m in rows] == [s for _, s in expected],
              f"p.{page}: series order {[m['series'] for m in rows]} does not match layout")
        for m, (depth, _) in zip(rows, expected):
            check(not m["depth"] or m["depth"] == depth, f"p.{page}: depth label {m['depth']} found on a {depth} row")
            vals = TJI_VAL.findall(m["rest"])[:9]
            check(len(vals) == 9, f"Expected 9 values, got {vals!r} in {m.string!r}")
            vals = [None if v.startswith("N.A.") else num(v) for v in vals]
            ei, mr, vr, end_ns, end_ws, int35_ns, int35_ws, int525_ns, int525_ws = vals
            d_in = depth_in(depth)
            series = m["series"]
            joists.append(
                ijoist(
                    manufacturer="Weyerhaeuser",
                    product="TJI",
                    series=series,
                    depth_in=d_in,
                    flange_width_in=TJI_FLANGE_WIDTH_IN[series],
                    weight_plf=num(m["weight"]),
                    EI=ei,
                    M_r=mr,
                    V_r=vr,
                    K=derived_K(d_in, TJI_SHEAR_DEFL_COEFF[series]),
                    K_derived=True,
                    shear_deflection_coefficient=TJI_SHEAR_DEFL_COEFF[series],
                    web_stiffeners_required=series == "560D",
                    reactions=[
                        *reaction_pair("end", 1.75, end_ns, end_ws),
                        *reaction_pair("intermediate", 3.5, int35_ns, int35_ws),
                        *reaction_pair("intermediate", 5.25, int525_ns, int525_ws),
                    ],
                    source_page=page,
                )
            )
    check(len(joists) == 25, f"Expected 25 TJI rows (19 on p.6, 6 on p.18), found {len(joists)}")
    return {
        "source": source_block(
            document="Trus Joist TJI Joist Specifier's Guide (Canada)",
            doc_id="TJ-4500",
            edition="December 2024",
            file=f"raw_materials/Weyerheauser/{TJI_PDF.name}",
            pages=TJI_PAGES,
            table="Design Properties - Factored Resistances, Standard Term",
        ),
        "basis": "CSA O86 limit states design; factored resistances, standard term load duration; dry service only",
        "notes": [
            "Do not increase joist moment design properties by a repetitive-member-use factor.",
            "Factored reaction includes all loads on the joist.",
            "Factored shear is computed at the inside face of supports and includes all loads on the span(s); it may sometimes be increased at interior supports (contact Weyerhaeuser).",
            "Reaction resistance null = N.A. in the source table. See detail W on page 30 for web stiffener requirements and nailing.",
            "Web stiffeners are required at all bearing locations for 22 in. and 24 in. TJI 560D joists.",
            "Published deflection formula (simple span UDL): delta = 22.5 w L^4 / EI + C w L^2 / (d x 10^5), C = shear_deflection_coefficient (w plf, L ft, d in., EI lb-in^2, delta in.).",
            "shear_deflection_K is derived from C (K = 1.2e6 d / C) for the common form delta = 5 w l^4 / (384 EI) + w l^2 / K; it is not published by Weyerhaeuser (derived = true).",
            "Some TJI series/depths may not be available in all regions; 22 in. and 24 in. only in some regions.",
        ],
        "joists": joists,
    }


def main() -> None:
    write_yaml(OUT / "scl_specified_strengths.yml", extract_scl())
    write_yaml(OUT / "tji_joists.yml", extract_tji())


if __name__ == "__main__":
    main()
