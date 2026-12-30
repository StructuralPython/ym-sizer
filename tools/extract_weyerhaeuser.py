"""Extract Weyerhaeuser (Canada) design values from the manufacturer PDFs into JSON.

Sources (raw_materials/Weyerheauser/):
  - TJ-9505 (LVL PSL LSL).pdf  -> data/weyerhaeuser/scl_specified_strengths.json
  - TJ-4500 (TJI Joists).pdf   -> data/weyerhaeuser/tji_joists.json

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
    RAW as RAW_ROOT, DATA, depth_in, num, page_text, length, force, moment,
    stiffness_EI, shear_K, stress as _stress, modulus, weight, write_json, check,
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


def stress(psi, note_key: str | None) -> dict:
    return _stress(psi, SCL_FOOTNOTES[note_key] if note_key else None)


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
        if len(vals) != 6:
            raise ValueError(f"Expected 6 values after E, got {vals!r} in {line!r}")
        (fb, fb_n), (ft, ft_n), (fcp, fcp_n), (fc, fc_n), (fv, fv_n), (sg, sg_n) = vals
        name, mat, exponent = product
        G_psi, E_psi = num(m["G"]), round(float(m["E"]) * 1e6)
        grades.append(
            {
                "manufacturer": "Weyerhaeuser",
                "product": name,
                "material": mat,
                "grade": m["grade"],
                "orientation": m["orient"].lower(),
                "E": modulus(E_psi),
                "G": modulus(G_psi),
                "f_b": stress(num(fb), fb_n),
                "f_t": stress(num(ft), ft_n),
                "f_cp": stress(num(fcp), fcp_n),
                "f_c": stress(num(fc), fc_n),
                "f_v": stress(num(fv), fv_n),
                "SG": {"value": num(sg), **({"note": SCL_FOOTNOTES[sg_n]} if sg_n else {})},
                "f_b_size_factor": {
                    "formula": "f_b * (d_ref / d) ** exponent",
                    "d_ref_in": 12,
                    "d_ref_mm": 304.8,
                    "exponent": exponent,
                },
            }
        )
    if len(grades) != 4:
        raise ValueError(f"Expected 4 SCL grades, found {len(grades)}")
    return {
        "source": {
            "document": "Trus Joist Beam, Header, and Column Specifier's Guide (W. Canada)",
            "doc_id": "TJ-9505",
            "edition": "April 2023",
            "file": f"raw_materials/Weyerheauser/{SCL_PDF.name}",
            "page": SCL_PAGE,
            "table": "Specified Strengths and Moduli of Elasticity (Standard Term)",
        },
        "basis": "CSA O86 limit states design; specified strengths, standard term load duration; dry service only",
        "notes": [
            "To obtain factored resistances, apply the appropriate formulae from CSA O86 to the specified strengths shown.",
            "f_b is for a 12 in. depth; apply f_b_size_factor for other depths.",
            "f_t has been adjusted to reflect the volume effects for most standard applications.",
            "SG is the equivalent specific gravity for lateral connection design only.",
            "Deflection should include shear: delta = 270 w L^4 / (E b d^3) + 28.8 w L^2 / (E b d) (simple span UDL; w plf, L ft, b and d in., E psi).",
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


def reaction(val: str | None) -> dict | None:
    return None if val is None else force(num(val))


def derived_K(d_in: float, C: float) -> dict:
    """K (lbs) equivalent to the TJI shear term, for delta = 5wl^4/(384EI) + wl^2/K.

    C w L^2 / (d 10^5) with w in plf and L in ft equals w' l^2 / K with w' = w/12 lb/in
    and l = 12 L in, so K = 12 d 10^5 / C.
    """
    return {**shear_K(round(12 * d_in * 10**5 / C, -3) / 10**6), "note": "Derived from shear_deflection_coefficient: K = 1.2e6 * d / C (d in.)."}


def extract_tji() -> dict:
    joists = []
    for page in TJI_PAGES:
        expected = [(d, s) for d, series_list in TJI_LAYOUT[page] for s in series_list]
        rows = [m for line in page_text(TJI_PDF, page).splitlines() if (m := TJI_ROW.match(line.strip()))]
        if [m["series"] for m in rows] != [s for _, s in expected]:
            raise ValueError(f"p.{page}: series order {[m['series'] for m in rows]} does not match layout")
        for m, (depth, _) in zip(rows, expected):
            if m["depth"] and m["depth"] != depth:
                raise ValueError(f"p.{page}: depth label {m['depth']} found on a {depth} row")
            vals = TJI_VAL.findall(m["rest"])[:9]
            if len(vals) != 9:
                raise ValueError(f"Expected 9 values, got {vals!r} in {m.string!r}")
            vals = [None if v.startswith("N.A.") else v for v in vals]
            ei, mr, vr, end_ns, end_ws, int35_ns, int35_ws, int525_ns, int525_ws = vals
            d_in = depth_in(depth)
            series = m["series"]
            joists.append(
                {
                    "manufacturer": "Weyerhaeuser",
                    "product": "TJI",
                    "series": series,
                    "depth": length(d_in),
                    "flange_width": length(TJI_FLANGE_WIDTH_IN[series]),
                    "weight": weight(num(m["weight"])),
                    "EI": stiffness_EI(num(ei)),
                    "M_r": moment(num(mr)),
                    "V_r": force(num(vr)),
                    "reactions": {
                        "end_1.75in": {"no_web_stiffeners": reaction(end_ns), "with_web_stiffeners": reaction(end_ws)},
                        "intermediate_3.5in": {"no_web_stiffeners": reaction(int35_ns), "with_web_stiffeners": reaction(int35_ws)},
                        "intermediate_5.25in": {"no_web_stiffeners": reaction(int525_ns), "with_web_stiffeners": reaction(int525_ws)},
                    },
                    "shear_deflection_coefficient": TJI_SHEAR_DEFL_COEFF[series],
                    "shear_deflection_K": derived_K(d_in, TJI_SHEAR_DEFL_COEFF[series]),
                    "web_stiffeners_required": series == "560D",
                    "source_page": page,
                }
            )
    if len(joists) != 25:
        raise ValueError(f"Expected 25 TJI rows (19 on p.6, 6 on p.18), found {len(joists)}")
    return {
        "source": {
            "document": "Trus Joist TJI Joist Specifier's Guide (Canada)",
            "doc_id": "TJ-4500",
            "edition": "December 2024",
            "file": f"raw_materials/Weyerheauser/{TJI_PDF.name}",
            "pages": list(TJI_PAGES),
            "table": "Design Properties - Factored Resistances, Standard Term",
        },
        "basis": "CSA O86 limit states design; factored resistances, standard term load duration; dry service only",
        "notes": [
            "Do not increase joist moment design properties by a repetitive-member-use factor.",
            "Factored reaction includes all loads on the joist.",
            "Factored shear is computed at the inside face of supports and includes all loads on the span(s); it may sometimes be increased at interior supports (contact Weyerhaeuser).",
            "Null reactions are N.A. in the source table. See detail W on page 30 for web stiffener requirements and nailing.",
            "Web stiffeners are required at all bearing locations for 22 in. and 24 in. TJI 560D joists.",
            "Simple span UDL deflection: delta = 22.5 w L^4 / EI + C w L^2 / (d x 10^5), C = shear_deflection_coefficient (w plf, L ft, d in., EI lb-in^2, delta in.).",
            "shear_deflection_K is derived from C for use in the common form delta = 5 w l^4 / (384 EI) + w l^2 / K (w lb/in., l in.); it is not published by Weyerhaeuser.",
            "Some TJI series/depths may not be available in all regions; 22 in. and 24 in. only in some regions.",
        ],
        "joists": joists,
    }


def main() -> None:
    write_json(OUT / "scl_specified_strengths.json", extract_scl())
    write_json(OUT / "tji_joists.json", extract_tji())


if __name__ == "__main__":
    main()
