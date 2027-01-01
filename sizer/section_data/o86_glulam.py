# Specified strengths and moduli of glulam, in MPa
# From: "1-Reference Data/materials.json" of ASET_Template, NOT from the CSA O86 tables.
# 'f_b_neg' is the bending strength for negative moment, which is the same as 'f_b' in these
# two grades but NOT in the unbalanced grades (e.g. 24f-E and 20f-E).
GLULAM = [
    {
        "Grade": "24f-EX",
        "f_b": 30.6,
        "f_b_neg": 30.6,
        "f_v": 2.0,
        "f_c": 30.2,
        "f_cp": 7.0,
        "E": 12800,
    },
    {
        "Grade": "16c-E",
        "f_b": 14.2,
        "f_b_neg": 14.2,
        "f_v": 2.0,
        "f_c": 30.2,
        "f_cp": None,
        "E": 12400,
    },
]
