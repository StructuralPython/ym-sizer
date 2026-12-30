"""Extract Roseburg (Canada) design values into JSON.

Sources (raw_materials/Roseburg/):
  - Canadian-I-Joist-Span-Tables-LSD-0125.pdf, p.2               -> data/roseburg/rfpi_joists.json
    (cross-checked against the same table in the Residential Design Guide, p.8)
  - RFP_EWP_Canadian_ResidentialDesignGuide_042622_Digital (RigidLam LVL).pdf, p.36
                                                                  -> data/roseburg/rigidlam_lvl_specified_strengths.json
    (2.1E cross-checked against the column specified strengths on p.43)

Usage (needs pdfplumber, a dev-only dependency):
    python tools/extract_roseburg.py
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ewp_common import (  # noqa: E402
    RAW, DATA, check, depth_in, force, length, line_load, modulus, moment, num, page_text,
    shear_K, stiffness_EI, stress, weight, write_json,
)

SPAN_PDF = RAW / "Roseburg" / "Canadian-I-Joist-Span-Tables-LSD-0125.pdf"
SPAN_PAGE = 2
GUIDE_PDF = RAW / "Roseburg" / "RFP_EWP_Canadian_ResidentialDesignGuide_042622_Digital (RigidLam LVL).pdf"
GUIDE_JOIST_PAGE = 8
GUIDE_JOIST_CROP = (120, 330, 570, 650)
LVL_PAGE = 36
LVL_COLUMN_PAGE = 43

# --------------------------------------------------------------------------
# RFPI joists
# --------------------------------------------------------------------------

# Depth groups as laid out in the table (depth labels sit in merged cells)
LAYOUT = [
    ("9-1/2", ["20", "40S", "400", "40", "60S", "70", "90"]),
    ("11-7/8", ["20", "40S", "400", "40", "60S", "70", "80S", "90"]),
    ("14", ["20", "40S", "400", "40", "60S", "70", "80S", "90"]),
    ("16", ["40S", "400", "40", "60S", "70", "80S", "90"]),
]

# Flange sizes from the "I-joist dimensions" figures on the same page
FLANGES = {
    "20": (1.75, 1.375, "LVL"),
    "400": (2.0625, 1.375, "LVL"),
    "40": (2.3125, 1.375, "LVL"),
    "70": (2.3125, 1.5, "LVL"),
    "90": (3.5, 1.5, "LVL"),
    "40S": (2.5, 1.5, "solid sawn"),
    "60S": (2.5, 1.5, "solid sawn"),
    "80S": (3.5, 1.5, "solid sawn"),
}

JOIST_ROW = re.compile(
    r"RFPI\s?(?P<series>\d+S?)\s+(?P<ei>[\d,]+)\s+(?P<mr>[\d,]+)\s+(?P<vr>[\d,]+)\s+"
    r"(?P<vlc>[\d,]+)\s+(?P<k>\d+\.\d+)\s+(?P<w>\d+\.\d+)$"
)


def joist_rows(text: str) -> list[tuple]:
    return [
        (m["series"], m["ei"], m["mr"], m["vr"], m["vlc"], m["k"], m["w"])
        for line in text.splitlines()
        if (m := JOIST_ROW.search(line.strip()))
    ]


def extract_joists() -> dict:
    rows = joist_rows(page_text(SPAN_PDF, SPAN_PAGE))
    expected = [(d, s) for d, series in LAYOUT for s in series]
    check([r[0] for r in rows] == [s for _, s in expected], f"Series order {[r[0] for r in rows]} does not match layout")

    guide_rows = joist_rows(page_text(GUIDE_PDF, GUIDE_JOIST_PAGE, GUIDE_JOIST_CROP, black_only=True))
    check(guide_rows == rows, "Span tables p.2 and Design Guide p.8 joist tables differ")

    joists = []
    for (series, ei, mr, vr, vlc, k, w), (depth, _) in zip(rows, expected):
        bf, tf, flange_type = FLANGES[series]
        joists.append(
            {
                "manufacturer": "Roseburg",
                "product": "RFPI",
                "series": f"RFPI {series}",
                "depth": length(depth_in(depth)),
                "flange_width": length(bf),
                "flange_thickness": length(tf),
                "flange_type": flange_type,
                "weight": weight(num(w)),
                "EI": stiffness_EI(num(ei)),
                "M_r": moment(num(mr)),
                "V_r": force(num(vr)),
                "VLC": line_load(num(vlc)),
                "shear_deflection_K": shear_K(num(k)),
                "source_page": SPAN_PAGE,
            }
        )
    return {
        "source": {
            "document": "Canadian RFPI-Joist Span Tables (LSD)",
            "doc_id": "RFPCO-2305",
            "edition": "Effective 01/2025",
            "file": f"raw_materials/Roseburg/{SPAN_PDF.name}",
            "page": SPAN_PAGE,
            "table": "RFPI-Joist Design Properties - Factored Resistance Values, Standard Term",
            "cross_checked_against": f"raw_materials/Roseburg/{GUIDE_PDF.name}, p.{GUIDE_JOIST_PAGE} (identical)",
        },
        "basis": "CSA O86-14 limit states design; factored resistances, standard term load duration",
        "notes": [
            "All resistance values include the resistance factor and reliability normalization factor (K_r).",
            "Design values shall not be increased for load-sharing.",
            "Duration of load, service and treatment factors = 1.0.",
            "Full lateral support of the compression flange is required.",
            "VLC is the vertical load capacity when continuously supported.",
            "Deflection: delta = 5 w l^4 / (384 EI) + w l^2 / K (uniform load) or P l^3 / (48 EI) + 2 P l / K (centre-point load); w lb/in., l in.",
            "No end or intermediate reaction resistances are published in this table.",
            "The page also carries hidden text for deep-depth RFPI 700 and RFPI 900 joists, but no values for them are shown.",
        ],
        "joists": joists,
    }


# --------------------------------------------------------------------------
# RigidLam LVL specified strengths
# --------------------------------------------------------------------------

GRADES = ["1.6E", "2.1E", "2.3E"]

# Row label (start of line on p.36) -> key
LVL_ROWS = {
    "True Modulus of Elasticity": "E",
    "Apparent Modulus of Elasticity": "E_apparent",
    "Bending – Edgewise": "f_b",
    "Bending – Flatwise": "f_b_flat",
    "Horizontal Shear - Edgewise": "f_v",
    "Horizontal Shear - Flatwise": "f_v_flat",
    "Compression Perp. To Grain - Edgewise": "f_cp",
    "Compression Perp. To Grain - Flatwise": "f_cp_flat",
    "Compression Parallel to Grain": "f_c",
    "Tension Parallel to Grain": "f_t",
    "MOE for stability calculations": "E_min",
}

# Footnote 4: edgewise f_b depth factor depends on the producing mill
MILLS = [
    {"mill": "1055", "species": "Douglas fir", "exponent": 0.125, "exponent_published": "1/8", "small_depth_factor": 1.17},
    {"mill": "1125", "species": "Southern pine", "exponent": 0.2, "exponent_published": "1/5", "small_depth_factor": 1.28},
]


def extract_lvl() -> dict:
    values: dict[str, list] = {}
    for line in page_text(GUIDE_PDF, LVL_PAGE).splitlines():
        for label, key in LVL_ROWS.items():
            if line.startswith(label):
                nums = re.findall(r"\d[\d,]*", line.split("=")[-1])
                check(len(nums) == 3, f"Expected 3 values for {label}, got {nums}")
                values[key] = [num(n) for n in nums]
    check(set(values) == set(LVL_ROWS.values()), f"Missing rows: {set(LVL_ROWS.values()) - set(values)}")

    # Cross-check 2.1E against the column specified strengths on p.43
    col = page_text(GUIDE_PDF, LVL_COLUMN_PAGE)
    i21 = GRADES.index("2.1E")
    for pattern, key in (
        (r"True Modulus of Elasticity E = ([\d,]+) psi", "E"),
        (r"Bending edgewise Fb = ([\d,]+) psi", "f_b"),
        (r"Bending flatwise Fb = ([\d,]+) psi", "f_b_flat"),
        (r"Compression Parallel to Grain Fc = ([\d,]+) psi", "f_c"),
    ):
        m = re.search(pattern, col)
        check(m is not None and num(m[1]) == values[key][i21], f"p.{LVL_COLUMN_PAGE} {key} disagrees with p.{LVL_PAGE}")

    grades = []
    for i, grade in enumerate(GRADES):
        for mill in MILLS:
            v = {k: vals[i] for k, vals in values.items()}
            grades.append(
                {
                    "manufacturer": "Roseburg",
                    "product": "RigidLam LVL",
                    "material": "LVL",
                    "grade": grade,
                    "mill": mill["mill"],
                    "species": mill["species"],
                    "orientation": "edgewise (beam); flatwise values in *_flat",
                    "E": modulus(v["E"], "True MOE, edgewise or flatwise."),
                    "E_apparent": modulus(v["E_apparent"], "Apparent MOE (includes shear deflection), edgewise or flatwise."),
                    "E_min": modulus(v["E_min"], "MOE for stability calculations."),
                    "G": None,
                    "f_b": stress(v["f_b"]),
                    "f_b_flat": stress(v["f_b_flat"]),
                    "f_t": stress(v["f_t"]),
                    "f_cp": stress(v["f_cp"]),
                    "f_cp_flat": stress(v["f_cp_flat"]),
                    "f_c": stress(v["f_c"]),
                    "f_v": stress(v["f_v"]),
                    "f_v_flat": stress(v["f_v_flat"]),
                    "SG": None,
                    "f_b_size_factor": {
                        "formula": "f_b * (d_ref / d) ** exponent",
                        "d_ref_in": 12,
                        "d_ref_mm": 304.8,
                        "exponent": mill["exponent"],
                        "exponent_published": mill["exponent_published"],
                        "d_less_than_3.5in_factor": mill["small_depth_factor"],
                    },
                    "f_b_flat_size_factor": {
                        "formula": "f_b_flat * (t_ref / t) ** exponent, for t > t_ref; use tabulated value for t <= t_ref",
                        "t_ref_in": 1.75,
                        "t_ref_mm": 44.45,
                        "exponent": 0.2,
                        "exponent_published": "1/5",
                    },
                    "f_t_length_factor": {
                        "formula": "f_t * (L_ref / L) ** exponent; for L < 4 ft use 1.196",
                        "L_ref_ft": 20,
                        "L_ref_mm": 6096,
                        "exponent": round(1 / 9, 4),
                        "exponent_published": "1/9",
                        "L_less_than_4ft_factor": 1.196,
                    },
                }
            )
    return {
        "source": {
            "document": "Canadian Roseburg Framing System - Residential Design Guide",
            "doc_id": "RFP_EWP_Canadian_ResidentialDesignGuide_042622",
            "edition": "2022-04-26",
            "file": f"raw_materials/Roseburg/{GUIDE_PDF.name}",
            "page": LVL_PAGE,
            "table": "RigidLam LVL - Specified Strengths",
            "cross_checked_against": f"p.{LVL_COLUMN_PAGE} (2.1E column specified strengths: E, f_b, f_b_flat, f_c identical)",
        },
        "basis": "CSA O86 limit states design; specified strengths, standard term load duration; dry service only",
        "notes": [
            "Tabulated values do not include the resistance factor.",
            "Specified strengths may be adjusted for load duration in accordance with the code, except modulus of elasticity.",
            "Each grade is listed once per producing mill because the edgewise f_b depth factor differs: (12/d)^(1/8) for Douglas fir LVL (Mill #1055), (12/d)^(1/5) for Southern pine LVL (Mill #1125). The strengths themselves are the same.",
            "For depths less than 3-1/2 in., multiply edgewise f_b by d_less_than_3.5in_factor instead of applying the depth factor.",
            "G and SG are not published in this table.",
            "Available widths: 1-1/2 in. and 1-3/4 in. (1.6E, 2.1E); 3-1/2, 5-1/4 and 7 in. (1.6E, 2.1E, 2.3E). Not all grades/sizes are available in all markets.",
        ],
        "grades": grades,
    }


if __name__ == "__main__":
    write_json(DATA / "roseburg" / "rfpi_joists.json", extract_joists())
    write_json(DATA / "roseburg" / "rigidlam_lvl_specified_strengths.json", extract_lvl())
