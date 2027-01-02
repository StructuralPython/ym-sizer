"""Write the CSA O86 specified strengths of glulam and sawn lumber into YAML.

There is no PDF to extract from: the values are entered below, in MPa.
Glulam source: "1-Reference Data/materials.json" of ASET_Template (by way of eng_module).
Lumber source: CSA O86-19, as entered in the former sizer/section_data/o86_lumber.py.
Output: sizer/data/csa_o86/glulam_specified_strengths.yml
        sizer/data/csa_o86/lumber_specified_strengths.yml

Usage:
    python tools/write_csa_o86.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ewp_common import DATA, scl_grade, source_block, write_yaml  # noqa: E402

MANUFACTURER = "CSA O86-14"
LUMBER_MANUFACTURER = "CSA O86-19"

# (grade, orientation, f_b, f_b_neg, f_v, f_c, f_cp, E), in MPa. None = not given.
GLULAM = [
    ("24f-EX", "beam", 30.6, 30.6, 2.0, 30.2, 7.0, 12800),
    # Unbalanced: f_b_neg (negative moment, and bending on the flat) is less than f_b
    ("24f-E", "beam", 30.6, 23.0, 2.0, 30.2, 7.0, 12800),
    ("16c-E", "column", 14.2, 14.2, 2.0, 30.2, None, 12400),
]

# Structural joists and planks, and structural light framing, 38 mm to 89 mm thick:
# (species, grade, f_b, f_v, f_c, f_cp, f_t, E, E_05), in MPa
LUMBER = [
    ("D-L", "SS", 16.5, 1.9, 19.0, 7.0, 10.6, 12500, 8500),
    ("D-L", "No. 1/No. 2", 10.0, 1.9, 14.0, 7.0, 5.8, 11000, 7000),
    ("S-P-F", "SS", 16.5, 1.5, 14.5, 5.3, 8.6, 10500, 7500),
    ("S-P-F", "No. 1/No. 2", 11.8, 1.5, 11.5, 5.3, 5.5, 9500, 6500),
]


def main() -> None:
    write_glulam()
    write_lumber()
    write_system_factors()


# The system factor K_H for members at a set spacing (joists), by product type
SYSTEM_FACTORS = [
    # (product, K_H, clause, condition, note)
    ("lumber", 1.10, "CSA O86-19 Table 6.4.4, Case 1",
     "at least 3 parallel members spaced at most 610 mm apart, sharing the load",
     None),
    ("ewp", 1.04, "CSA O86-19 cl. 15 (structural composite lumber)",
     "at least 3 parallel members spaced at most 610 mm apart, sharing the load",
     "Not yet checked against CSA O86-19."),
    ("glulam", 1.0, "CSA O86-19 cl. 7",
     "glulam is not given a load-sharing increase here",
     "Not yet checked against CSA O86-19."),
    ("i-joist", 1.0, "manufacturer's published resistances",
     "the published M_r and V_r are for one joist and are used as published",
     None),
]


def write_system_factors() -> None:
    data = {
        "source": source_block(
            document="CSA O86-19 Engineering design in wood",
            doc_id="CSA O86-19",
            edition="2019",
            file=None,
            pages=[],
            table="6.4.4",
            evaluation=None,
            cross_checked_against=None,
        ),
        "basis": "System factor K_H for members at a set spacing, used by the _WoodJoistSection and _GlulamSection (use: joist) blocks",
        "notes": [
            "K_H applies only when the spacing is at most max_spacing_mm; otherwise K_H = 1.0.",
            "The EWP and glulam values are placeholders to be checked against CSA O86-19.",
        ],
        "factors": [
            {"product": product, "K_H": K_H, "max_spacing_mm": 610, "source": clause,
             "condition": condition, "note": note}
            for product, K_H, clause, condition, note in SYSTEM_FACTORS
        ],
    }
    write_yaml(DATA / "csa_o86" / "system_factors.yml", data)


def write_lumber() -> None:
    grades = [
        scl_grade(
            manufacturer=LUMBER_MANUFACTURER,
            product="Sawn lumber, structural joists and planks and structural light framing",
            material="sawn lumber",
            grade=grade,
            species=species,
            orientation=None,
            source_page=None,
            E=E,
            E_05=E_05,
            f_b=f_b,
            f_v=f_v,
            f_c=f_c,
            f_cp=f_cp,
            f_t=f_t,
            factors=[],
            units="MPa",
        )
        for species, grade, f_b, f_v, f_c, f_cp, f_t, E, E_05 in LUMBER
    ]
    data = {
        "source": source_block(
            document="CSA O86-19 Engineering design in wood",
            doc_id="CSA O86-19",
            edition="2019",
            file=None,
            pages=[],
            table="6.3.1A",
            evaluation=None,
            cross_checked_against=None,
        ),
        "basis": "CSA O86 limit states design; specified strengths, standard term load duration",
        "notes": [
            "Selected grades only, for lumber 38 mm to 89 mm thick. Timbers have other strengths.",
            "Values carried over from the former sizer/section_data/o86_lumber.py; not yet checked against CSA O86-19 Table 6.3.1A.",
            "Published in MPa, so the psi values are null.",
            "Species: D-L is Douglas Fir-Larch, S-P-F is Spruce-Pine-Fir.",
            "orientation is null: the strengths apply to lumber used as beams and as columns.",
            "No custom factors: the CSA O86 lumber factors (K_Zb, K_Zv, K_Zc, ...) are calculated by sizer.lumber_ewp.",
        ],
        "grades": grades,
    }
    write_yaml(DATA / "csa_o86" / "lumber_specified_strengths.yml", data)


def write_glulam() -> None:
    grades = [
        scl_grade(
            manufacturer=MANUFACTURER,
            product="Glued-laminated timber",
            material="glulam",
            grade=grade,
            orientation=orientation,
            source_page=None,
            E=E,
            f_b=f_b,
            f_b_neg=f_b_neg,
            f_v=f_v,
            f_c=f_c,
            f_cp=f_cp,
            factors=[],
            units="MPa",
        )
        for grade, orientation, f_b, f_b_neg, f_v, f_c, f_cp, E in GLULAM
    ]
    data = {
        "source": source_block(
            document="CSA O86-14 Engineering design in wood",
            doc_id="CSA O86-14",
            edition="2014",
            file=None,
            pages=[],
            table=None,
            evaluation=None,
            cross_checked_against=None,
        ),
        "basis": "CSA O86 limit states design; specified strengths, standard term load duration",
        "notes": [
            "Values taken from '1-Reference Data/materials.json' of ASET_Template, not yet checked against the CSA O86-14 glulam table.",
            "Published in MPa, so the psi values are null.",
            "f_b_neg is the bending strength for negative moment. It equals f_b in the balanced grades (24f-EX, 16c-E) but not in the unbalanced 24f-E.",
            "24f-E was added for glulam used on the flat, which takes f_b_neg of the non-X grade. Its f_b_neg of 23.0 MPa is not yet checked against the CSA O86-14 glulam table; its other values are those of 24f-EX.",
            "E_05 is not stored: GlulamBeamColumn takes it as 0.87 E.",
            "No custom factors: the CSA O86 glulam factors (K_Zbg, K_L, C_V) are calculated by sizer.glulam.",
        ],
        "grades": grades,
    }
    write_yaml(DATA / "csa_o86" / "glulam_specified_strengths.yml", data)


if __name__ == "__main__":
    main()
