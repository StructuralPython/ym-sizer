"""Write the CSA O86-14 glulam specified strengths into YAML.

There is no PDF to extract from: the values are entered below, in MPa.
Source: "1-Reference Data/materials.json" of ASET_Template (by way of eng_module).
Output: sizer/data/csa_o86/glulam_specified_strengths.yml

Usage:
    python tools/write_csa_o86.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ewp_common import DATA, scl_grade, source_block, write_yaml  # noqa: E402

MANUFACTURER = "CSA O86-14"

# (grade, orientation, f_b, f_b_neg, f_v, f_c, f_cp, E), in MPa. None = not given.
GLULAM = [
    ("24f-EX", "beam", 30.6, 30.6, 2.0, 30.2, 7.0, 12800),
    ("16c-E", "column", 14.2, 14.2, 2.0, 30.2, None, 12400),
]


def main() -> None:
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
            "f_b_neg is the bending strength for negative moment. It equals f_b in these two grades but not in the unbalanced grades (e.g. 20f-E and 24f-E).",
            "E_05 is not stored: GlulamBeamColumn takes it as 0.87 E.",
            "No custom factors: the CSA O86 glulam factors (K_Zbg, K_L, C_V) are calculated by sizer.glulam.",
        ],
        "grades": grades,
    }
    write_yaml(DATA / "csa_o86" / "glulam_specified_strengths.yml", data)


if __name__ == "__main__":
    main()
