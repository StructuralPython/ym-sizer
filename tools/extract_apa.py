"""Extract APA Performance-Rated I-joist (PRI) design properties into JSON.

Sources (raw_materials/APA PRI/):
  - PRI-400J (Web).pdf, pp.8-9       -> data/apa/pri_400_residential_joists.json
  - PRI-405C-2021 (Web).pdf, pp.6-7  -> data/apa/pri_405_commercial_joists.json

IMPORTANT: these are US allowable stress design (ASD) values for normal (10-year) load
duration, not CSA O86 factored resistances. Moment, shear and reaction values are stored
under *_allow keys so they cannot be mistaken for M_r / V_r.

Usage (needs pdfplumber, a dev-only dependency):
    python tools/extract_apa.py
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ewp_common import (  # noqa: E402
    RAW, DATA, check, depth_in, force, length, line_load, moment, na, num, page_text,
    reaction_pair, rotated_page_lines, shear_K, stiffness_EI, stress, write_json,
)

PRI400_PDF = RAW / "APA PRI" / "PRI-400J (Web).pdf"
PRI405_PDF = RAW / "APA PRI" / "PRI-405C-2021 (Web).pdf"

BASIS = (
    "US allowable stress design (ASD, NDS); design values for normal duration of load (10 years). "
    "NOT CSA O86 limit states factored resistances: convert before use in Canadian design."
)
COMMON_NOTES = [
    "M_allow, V_allow, reactions_allow and VLC_allow are ASD design values, not factored resistances (M_r, V_r).",
    "All values except EI and K may be adjusted for other load durations as permitted by the code; VLC shall not be increased for shorter durations.",
    "Deflection: delta = 5 w l^4 / (384 EI) + w l^2 / K (uniform load) or P l^3 / (48 EI) + 2 P l / K (centre-point load); w lb/in., l in.",
    "ER and IR after load-duration adjustment shall not exceed C_b * b_brg * L_brg * F_c_perp (b_brg = flange width - 0.15 in.) or the capacity of the supporting plate.",
    "APA PRI values are generic minimums for trademarked PRI joists; use the manufacturer's own values where available.",
]

# --------------------------------------------------------------------------
# PRI-400 residential
# --------------------------------------------------------------------------

PRI400_PAGE = 8
PRI400_LAYOUT = [
    ("9-1/2", ["PRI-20", "PRI-30", "PRI-40", "PRI-50", "PRI-60"]),
    ("11-7/8", ["PRI-20", "PRI-30", "PRI-40", "PRI-50", "PRI-60", "PRI-70", "PRI-80", "PRI-90"]),
    ("14", ["PRI-40", "PRI-50", "PRI-60", "PRI-70", "PRI-80", "PRI-90"]),
    ("16", ["PRI-40", "PRI-50", "PRI-60", "PRI-70", "PRI-80", "PRI-90"]),
]
# Non-mandatory example flange widths and flange F_c_perp, Table 2 note (p.9)
PRI400_FLANGES_PAGE = 9
PRI400_FLANGES = {
    "PRI-20": (1.5, 450), "PRI-30": (1.5, 450), "PRI-40": (2.5, 425), "PRI-60": (2.5, 425),
    "PRI-50": (1.75, 450), "PRI-70": (2.3125, 450), "PRI-80": (3.5, 425), "PRI-90": (3.5, 450),
}
PRI400_ROW = re.compile(r"(?:(?P<depth>\d+(?:-\d/\d)?)\"\s+)?(?P<series>PRI-\d0)\s+(?P<rest>(?:[\d,.]+\s*){10})$")


def check_pri400_flanges() -> None:
    text = page_text(PRI400_PDF, PRI400_FLANGES_PAGE)
    for pat, (bf, fcp) in (
        (r"PRI-20 & PRI-30 1-1/2 450", (1.5, 450)),
        (r"PRI-40 & PRI-60 2-1/2 425", (2.5, 425)),
        (r"PRI-50 1-3/4 450", (1.75, 450)),
        (r"PRI-70 2-5/16 450", (2.3125, 450)),
        (r"PRI-80 3-1/2 425", (3.5, 425)),
        (r"PRI-90 3-1/2 450", (3.5, 450)),
    ):
        check(re.search(pat, text) is not None, f"PRI-400 p.{PRI400_FLANGES_PAGE}: flange row '{pat}' not found")


def extract_pri400() -> dict:
    check_pri400_flanges()
    expected = [(d, s) for d, series in PRI400_LAYOUT for s in series]
    rows = [m for line in page_text(PRI400_PDF, PRI400_PAGE).splitlines() if (m := PRI400_ROW.search(line.strip()))]
    check([m["series"] for m in rows] == [s for _, s in expected], "PRI-400: series order does not match layout")
    joists = []
    for m, (depth, series) in zip(rows, expected):
        check(not m["depth"] or m["depth"] == depth, f"PRI-400: depth label {m['depth']} on a {depth} row")
        ei, M, V, ir35, e175_n, e175_y, e4_n, e4_y, vlc, k = [num(t) for t in m["rest"].split()]
        bf, fcp = PRI400_FLANGES[series]
        joists.append(
            {
                "manufacturer": "APA (generic PRI)",
                "product": "APA PRI-400",
                "series": series,
                "application": "residential",
                "depth": length(depth_in(depth)),
                "flange_width": {**length(bf), "note": "Non-mandatory example value (PRI-400 Table 2 note)."},
                "flange_f_cp": stress(fcp, "Non-mandatory example value (PRI-400 Table 2 note)."),
                "EI": stiffness_EI(ei),
                "M_allow": moment(M),
                "V_allow": force(V),
                "reactions_allow": {
                    "end_1.75in": reaction_pair(e175_n, e175_y),
                    "end_4in": reaction_pair(e4_n, e4_y),
                    "intermediate_3.5in": {"no_web_stiffeners": force(ir35), "with_web_stiffeners": None},
                },
                "VLC_allow": line_load(vlc),
                "shear_deflection_K": shear_K(k),
                "source_page": PRI400_PAGE,
            }
        )
    return {
        "source": {
            "document": "APA PRI-400 Performance Standard for Residential I-Joists",
            "doc_id": "PRI-400J",
            "edition": "October 2021",
            "file": f"raw_materials/APA PRI/{PRI400_PDF.name}",
            "pages": [PRI400_PAGE, PRI400_FLANGES_PAGE],
            "table": "Table 2 - Design Properties for APA Performance-Rated I-Joists",
        },
        "basis": BASIS,
        "notes": COMMON_NOTES + [
            "Intermediate reaction is for a minimum 3-1/2 in. bearing without bearing stiffeners only.",
            "End reaction: interpolation between 1-3/4 in. and 4 in. bearing is permitted, with or without bearing stiffeners.",
        ],
        "joists": joists,
    }


# --------------------------------------------------------------------------
# PRI-405 commercial (table printed rotated)
# --------------------------------------------------------------------------

PRI405_PAGES = {6: ["C1", "C2"], 7: ["C3"]}
PRI405_DEPTHS = ["11-7/8", "14", "16", "18", "20", "22", "24", "26", "28", "30"]
PRI405_FLANGE_WIDTH_IN = 3.5  # footnote k: b_brg = flange width - 0.15 in. = 3.35 in.
PRI405_ROW = re.compile(r"^(?P<depth>\d+(?:-\d/\d)?)\"\s+(?P<series>C\d)\s+(?P<rest>(?:(?:[\d,.]+|NA)\s*){15})$")


def extract_pri405() -> dict:
    joists = []
    for page, series_list in PRI405_PAGES.items():
        expected = [(d, s) for s in series_list for d in PRI405_DEPTHS]
        rows = [m for line in rotated_page_lines(PRI405_PDF, page) if (m := PRI405_ROW.match(line))]
        check([(m["depth"], m["series"]) for m in rows] == expected, f"PRI-405 p.{page}: rows do not match layout")
        for m in rows:
            t = m["rest"].split()
            ei, M, V = num(t[0]), num(t[1]), num(t[2])
            e175_n, e175_y, e35_n, e35_y = (na(x) for x in t[3:7])
            er_nails = num(t[7])
            i35_n, i35_y, i525_n, i525_y = (na(x) for x in t[8:12])
            ir_nails, vlc, k = num(t[12]), num(t[13]), num(t[14])
            joists.append(
                {
                    "manufacturer": "APA (generic PRI)",
                    "product": "APA PRI-405",
                    "series": m["series"],
                    "application": "commercial",
                    "depth": length(depth_in(m["depth"])),
                    "flange_width": {**length(PRI405_FLANGE_WIDTH_IN), "note": "From footnote k: b_brg = b_f - 0.15 in. = 3.35 in."},
                    "EI": stiffness_EI(ei),
                    "M_allow": moment(M),
                    "V_allow": force(V),
                    "reactions_allow": {
                        "end_1.75in": reaction_pair(e175_n, e175_y),
                        "end_3.5in": reaction_pair(e35_n, e35_y),
                        "intermediate_3.5in": reaction_pair(i35_n, i35_y),
                        "intermediate_5.25in": reaction_pair(i525_n, i525_y),
                    },
                    "bearing_stiffener_nails": {"end": er_nails, "intermediate": ir_nails},
                    "VLC_allow": line_load(vlc),
                    "shear_deflection_K": shear_K(k),
                    "source_page": page,
                }
            )
    return {
        "source": {
            "document": "APA PRI-405 Performance Standard for Commercial I-Joists",
            "doc_id": "PRI-405C",
            "edition": "October 2021",
            "file": f"raw_materials/APA PRI/{PRI405_PDF.name}",
            "pages": list(PRI405_PAGES),
            "table": "Table 1 - Design Properties for APA Performance-Rated I-Joists",
        },
        "basis": BASIS,
        "notes": COMMON_NOTES + [
            "Null reactions are NA (not available) in the source table.",
            "For a 4 in. bearing length, the end reaction with bearing stiffeners may be set equal to V_allow.",
            "Interpolation is permitted between 1-3/4 and 3-1/2 in. end bearing, and between 3-1/2 and 5-1/4 in. intermediate bearing.",
            "Bearing stiffeners: 1-1/2 in. thick, 3-1/2 in. wide (2x4) for bearing <= 4 in., 5-1/2 in. wide (2x6) for longer bearing. bearing_stiffener_nails is the total number of 10d box (0.128 x 3 in.) nails per pair.",
        ],
        "joists": joists,
    }


if __name__ == "__main__":
    write_json(DATA / "apa" / "pri_400_residential_joists.json", extract_pri400())
    write_json(DATA / "apa" / "pri_405_commercial_joists.json", extract_pri405())
