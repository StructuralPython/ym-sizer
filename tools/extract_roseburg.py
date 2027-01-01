"""Extract Roseburg (Canada) design values into YAML.

Sources (raw_materials/Roseburg/):
  - Canadian-I-Joist-Span-Tables-LSD-0125.pdf, p.2               -> sizer/data/roseburg/rfpi_joists.yml
    (cross-checked against the same table in the Residential Design Guide, p.8)
  - RFP_EWP_Canadian_ResidentialDesignGuide_042622_Digital (RigidLam LVL).pdf, p.36
                                                                  -> sizer/data/roseburg/rigidlam_lvl_specified_strengths.yml
    (2.1E cross-checked against the column specified strengths on p.43)

Usage (needs pdfplumber, a dev-only dependency):
    python tools/extract_roseburg.py
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ewp_common import (  # noqa: E402
    RAW, DATA, check, depth_factor, depth_in, flat_thickness_factor, ijoist, num, page_text, scl_grade,
    source_block, tension_length_factor, write_yaml,
)

SPAN_PDF = RAW / "Roseburg" / "Canadian-I-Joist-Span-Tables-LSD-0125.pdf"
SPAN_PAGE = 2
GUIDE_PDF = RAW / "Roseburg" / "RFP_EWP_Canadian_ResidentialDesignGuide_042622_Digital (RigidLam LVL).pdf"
GUIDE_JOIST_PAGE = 8
GUIDE_JOIST_CROP = (120, 330, 570, 650)
LVL_PAGE = 36
LVL_COLUMN_PAGE = 43
LVL_SOURCE = f"Roseburg Residential Design Guide, p. {LVL_PAGE}"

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

# Flange width, flange thickness (in.), flange material and web, from the
# "I-joist dimensions" figures on the same page
FLANGES = {
    "20": (1.75, 1.375, "LVL", "3/8 in. OSB"),
    "400": (2.0625, 1.375, "LVL", "3/8 in. OSB"),
    "40": (2.3125, 1.375, "LVL", "3/8 in. OSB"),
    "70": (2.3125, 1.5, "LVL", "3/8 in. OSB"),
    "90": (3.5, 1.5, "LVL", "7/16 in. OSB"),
    "40S": (2.5, 1.5, "solid sawn", "3/8 in. OSB"),
    "60S": (2.5, 1.5, "solid sawn", "3/8 in. OSB"),
    "80S": (3.5, 1.5, "solid sawn", "3/8 in. OSB"),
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
        bf, tf, flange_material, web = FLANGES[series]
        joists.append(
            ijoist(
                manufacturer="Roseburg",
                product="RFPI",
                series=f"RFPI {series}",
                depth_in=depth_in(depth),
                flange_width_in=bf,
                flange_thickness_in=tf,
                flange_material=flange_material,
                web=web,
                weight_plf=num(w),
                EI=num(ei),
                M_r=num(mr),
                V_r=num(vr),
                VLC_plf=num(vlc),
                K=num(k),
                source_page=SPAN_PAGE,
            )
        )
    return {
        "source": source_block(
            document="Canadian RFPI-Joist Span Tables (LSD)",
            doc_id="RFPCO-2305",
            edition="Effective 01/2025",
            file=f"raw_materials/Roseburg/{SPAN_PDF.name}",
            pages=[SPAN_PAGE],
            table="RFPI-Joist Design Properties - Factored Resistance Values, Standard Term",
            cross_checked_against=f"raw_materials/Roseburg/{GUIDE_PDF.name}, p.{GUIDE_JOIST_PAGE} (identical)",
        ),
        "basis": "CSA O86-14 limit states design; factored resistances, standard term load duration",
        "notes": [
            "All resistance values include the resistance factor and reliability normalization factor (K_r).",
            "Design values shall not be increased for load-sharing.",
            "Duration of load, service and treatment factors = 1.0.",
            "Full lateral support of the compression flange is required.",
            "VLC is the vertical load capacity when continuously supported.",
            "Deflection: delta = 5 w l^4 / (384 EI) + w l^2 / K (uniform load) or P l^3 / (48 EI) + 2 P l / K (centre-point load); w lb/in., l in.",
            "No end or intermediate reaction resistances are published in this table, so reactions is empty.",
            "The page also carries hidden text for deep-depth RFPI 700 and RFPI 900 joists, but no values for them are shown.",
        ],
        "joists": joists,
    }


# --------------------------------------------------------------------------
# RigidLam LVL specified strengths
# --------------------------------------------------------------------------

GRADES = ["1.6E", "2.1E", "2.3E"]
WIDTHS_IN = {"1.6E": [1.5, 1.75, 3.5, 5.25, 7.0], "2.1E": [1.5, 1.75, 3.5, 5.25, 7.0], "2.3E": [3.5, 5.25, 7.0]}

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
        v = {k: vals[i] for k, vals in values.items()}
        for mill in MILLS:
            grades.append(
                scl_grade(
                    manufacturer="Roseburg",
                    product="RigidLam LVL",
                    material="LVL",
                    grade=grade,
                    mill=mill["mill"],
                    species=mill["species"],
                    orientation="beam",
                    widths_in=WIDTHS_IN[grade],
                    source_page=LVL_PAGE,
                    E=(v["E"], "True MOE, edgewise or flatwise."),
                    E_apparent=(v["E_apparent"], "Apparent MOE (includes shear deflection), edgewise or flatwise."),
                    E_min=(v["E_min"], "MOE for stability calculations."),
                    f_b=(v["f_b"], "Edgewise."),
                    f_b_flat=(v["f_b_flat"], "Flatwise."),
                    f_t=v["f_t"],
                    f_cp=(v["f_cp"], "Edgewise."),
                    f_cp_flat=(v["f_cp_flat"], "Flatwise."),
                    f_c=v["f_c"],
                    f_v=(v["f_v"], "Edgewise."),
                    f_v_flat=(v["f_v_flat"], "Flatwise."),
                    factors=[
                        depth_factor(
                            exponent=mill["exponent"],
                            exponent_published=mill["exponent_published"],
                            small_depth_factor=mill["small_depth_factor"],
                            source=f"{LVL_SOURCE}, note 4",
                            note=f"For {mill['species']} LVL (Mill #{mill['mill']}).",
                        ),
                        flat_thickness_factor(
                            t_ref_in=1.75, t_ref_published="1-3/4 in.", exponent=0.2,
                            exponent_published="1/5", source=f"{LVL_SOURCE}, note 5",
                        ),
                        tension_length_factor(
                            L_ref_ft=20, exponent=round(1 / 9, 6), exponent_published="1/9",
                            short_length_factor=1.196, source=f"{LVL_SOURCE}, note 6",
                        ),
                    ],
                )
            )
    return {
        "source": source_block(
            document="Canadian Roseburg Framing System - Residential Design Guide",
            doc_id="RFP_EWP_Canadian_ResidentialDesignGuide_042622",
            edition="2022-04-26",
            file=f"raw_materials/Roseburg/{GUIDE_PDF.name}",
            pages=[LVL_PAGE],
            table="RigidLam LVL - Specified Strengths",
            cross_checked_against=f"p.{LVL_COLUMN_PAGE} (2.1E column specified strengths: E, f_b, f_b_flat, f_c identical)",
        ),
        "basis": "CSA O86 limit states design; specified strengths, standard term load duration; dry service only",
        "notes": [
            "Tabulated values do not include the resistance factor.",
            "Specified strengths may be adjusted for load duration in accordance with the code, except modulus of elasticity.",
            "Each grade is listed once per producing mill because the edgewise f_b depth factor differs: (12/d)^(1/8) for Douglas fir LVL (Mill #1055), (12/d)^(1/5) for Southern pine LVL (Mill #1125). The strengths themselves are the same.",
            "The edgewise depth factor (K_Zb), flatwise thickness factor (K_Zb_flat) and tension length factor (K_Zt) are in each grade's factors.",
            "f_b, f_cp and f_v are edgewise (beam) values; flatwise values are in f_b_flat, f_cp_flat and f_v_flat.",
            "G and SG are not published in this table.",
            "Not all grades/sizes are available in all markets.",
        ],
        "grades": grades,
    }


if __name__ == "__main__":
    write_yaml(DATA / "roseburg" / "rfpi_joists.yml", extract_joists())
    write_yaml(DATA / "roseburg" / "rigidlam_lvl_specified_strengths.yml", extract_lvl())
