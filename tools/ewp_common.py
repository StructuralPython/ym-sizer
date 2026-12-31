"""Shared helpers for extracting EWP design values from manufacturer PDFs.

Every quantity is stored as published (imperial) alongside its conversion to the
units used by sizer/lumber_ewp.py (N, mm, MPa).
"""

import re
from collections import defaultdict
from pathlib import Path

import pdfplumber
import yaml

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw_materials"
DATA = ROOT / "data"

# Unit conversions to N, mm, MPa
PSI_TO_MPA = 0.00689475729
LBF_TO_N = 4.44822162
IN_TO_MM = 25.4
FTLB_TO_NMM = LBF_TO_N * 12 * IN_TO_MM  # 1 ft-lb = 1355.818 N.mm
LBIN2_TO_NMM2 = LBF_TO_N * IN_TO_MM**2  # 1 lb-in^2 = 2869.85 N.mm^2
PLF_TO_KG_PER_M = 0.45359237 / 0.3048
PLF_TO_N_PER_MM = LBF_TO_N / (12 * IN_TO_MM)


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------

def num(token: str) -> int | float:
    """'1,435' -> 1435, '4.94' -> 4.94"""
    token = token.replace(",", "")
    return float(token) if "." in token else int(token)


_UNICODE_FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅞": 0.875, "7⁄8": 0.875, "5⁄16": 0.3125}


def depth_in(label: str) -> float:
    """Parse a depth label in inches.

    '9½"' -> 9.5, '117⁄8"' -> 11.875, '9-1/2' -> 9.5, '11 7/8' -> 11.875, '14"' -> 14.0
    """
    label = label.strip().strip('"').strip("”")
    m = re.fullmatch(r"(\d+)[- ](\d+)/(\d+)", label)
    if m:
        return int(m[1]) + int(m[2]) / int(m[3])
    for frac, val in _UNICODE_FRACTIONS.items():
        if label.endswith(frac):
            return float(label[: -len(frac)]) + val
    return float(label)


def page_text(pdf_path: Path, page: int, crop: tuple | None = None, black_only: bool = False) -> str:
    """Page text, optionally cropped to (x0, top, x1, bottom).

    black_only keeps only characters filled pure black: use it where a page carries
    hidden or ghosted text in another colour on top of the table.
    """
    with pdfplumber.open(pdf_path) as pdf:
        pg = pdf.pages[page - 1]
        if crop:
            pg = pg.crop(crop)
        if black_only:
            pg = pg.filter(
                lambda o: o.get("object_type") != "char"
                or tuple(o.get("non_stroking_color") or ()) in ((0.0, 0.0, 0.0), (0.0,), (0.0, 0.0, 0.0, 1.0))
            )
        return pg.extract_text()


def rotated_page_lines(pdf_path: Path, page: int) -> list[str]:
    """Text lines of a table printed rotated 90 degrees on the page.

    Characters of one printed line share an x position; they read bottom to top.
    """
    with pdfplumber.open(pdf_path) as pdf:
        chars = [c for c in pdf.pages[page - 1].chars if not c.get("upright")]
    buckets = defaultdict(list)
    for c in chars:
        buckets[round(c["x0"] / 3)].append(c)
    groups, cur, last = [], [], None
    for k in sorted(buckets):
        if last is not None and k - last > 1:
            groups.append(cur)
            cur = []
        cur += buckets[k]
        last = k
    groups.append(cur)
    lines = []
    for g in groups:
        g.sort(key=lambda c: -c["top"])
        s, prev = "", None
        for c in g:
            if prev is not None and prev["top"] - c["bottom"] > 1.5:
                s += " "
            s += c["text"]
            prev = c
        lines.append(s.strip())
    return lines


# --------------------------------------------------------------------------
# Quantities (published value + SI conversion)
#
# Every helper returns the same keys whether or not the value is known: a missing
# value gives null leaves (e.g. {"psi": null, "MPa": null, "note": null}), so a path
# such as G.MPa always resolves.
# --------------------------------------------------------------------------

def length(inches) -> dict:
    if inches is None:
        return {"in": None, "mm": None}
    return {"in": inches, "mm": round(inches * IN_TO_MM, 1)}


def force(lbs) -> dict:
    if lbs is None:
        return {"lbs": None, "N": None}
    return {"lbs": lbs, "N": round(lbs * LBF_TO_N)}


def moment(ft_lbs) -> dict:
    if ft_lbs is None:
        return {"ft_lbs": None, "N_mm": None}
    return {"ft_lbs": ft_lbs, "N_mm": int(round(ft_lbs * FTLB_TO_NMM, -3))}


def stiffness_EI(x1e6_lb_in2) -> dict:
    """EI published in units of 10^6 lb-in^2."""
    if x1e6_lb_in2 is None:
        return {"lb_in2": None, "N_mm2": None}
    lb_in2 = x1e6_lb_in2 * 10**6
    if isinstance(lb_in2, float) and lb_in2.is_integer():
        lb_in2 = int(lb_in2)
    return {"lb_in2": lb_in2, "N_mm2": int(round(lb_in2 * LBIN2_TO_NMM2, -6))}


def shear_K(x1e6_lbs, derived: bool = False) -> dict:
    """Coefficient of shear deflection K, published in units of 10^6 lbs."""
    if x1e6_lbs is None:
        return {"lbs": None, "N": None, "derived": None}
    lbs = round(x1e6_lbs * 10**6)
    return {"lbs": lbs, "N": int(round(lbs * LBF_TO_N, -3)), "derived": derived}


def weight(plf) -> dict:
    if plf is None:
        return {"plf": None, "kg_per_m": None}
    return {"plf": plf, "kg_per_m": round(plf * PLF_TO_KG_PER_M, 2)}


def line_load(plf) -> dict:
    if plf is None:
        return {"plf": None, "N_per_mm": None}
    return {"plf": plf, "N_per_mm": round(plf * PLF_TO_N_PER_MM, 2)}


def stress(psi, note: str | None = None) -> dict:
    return {"psi": psi, "MPa": None if psi is None else round(psi * PSI_TO_MPA, 2), "note": note}


def modulus(psi, note: str | None = None) -> dict:
    return {"psi": psi, "MPa": None if psi is None else round(psi * PSI_TO_MPA), "note": note}


def na(token: str):
    """Numeric token, or None for 'N.A.' / 'NA' (with any footnote marker)."""
    return None if token.upper().startswith("N") else num(token)


# --------------------------------------------------------------------------
# Record builders: one fixed shape per file type
# --------------------------------------------------------------------------

def source_block(*, document, doc_id, edition, file, pages, table, evaluation=None, cross_checked_against=None) -> dict:
    return {
        "document": document,
        "doc_id": doc_id,
        "edition": edition,
        "file": file,
        "pages": list(pages),
        "table": table,
        "evaluation": evaluation,
        "cross_checked_against": cross_checked_against,
    }


def reaction(kind: str, bearing_in: float, web_stiffeners: bool, lbs) -> dict:
    """One reaction resistance. lbs=None means N.A. in the source table."""
    check(kind in ("end", "intermediate"), f"bad reaction type {kind}")
    return {
        "type": kind,
        "bearing_length": length(bearing_in),
        "web_stiffeners": web_stiffeners,
        "resistance": force(lbs),
    }


def reaction_pair(kind: str, bearing_in: float, no_stiff, with_stiff) -> list[dict]:
    """Reactions without and with web (bearing) stiffeners at one bearing length."""
    return [reaction(kind, bearing_in, False, no_stiff), reaction(kind, bearing_in, True, with_stiff)]


def ijoist(
    *, manufacturer, product, series, depth_in, flange_width_in, weight_plf, EI, M_r, V_r, K, source_page,
    K_derived=False, application=None, flange_thickness_in=None, flange_material=None, web=None,
    VLC_plf=None, reactions=(), shear_deflection_coefficient=None, web_stiffeners_required=None,
) -> dict:
    """I-joist record. EI in 10^6 lb-in^2, M_r in ft-lbs, V_r in lbs, K in 10^6 lbs."""
    return {
        "manufacturer": manufacturer,
        "product": product,
        "series": series,
        "application": application,
        "depth": length(depth_in),
        "flange_width": length(flange_width_in),
        "flange_thickness": length(flange_thickness_in),
        "flange_material": flange_material,
        "web": web,
        "weight": weight(weight_plf),
        "EI": stiffness_EI(EI),
        "M_r": moment(M_r),
        "V_r": force(V_r),
        "VLC": line_load(VLC_plf),
        "shear_deflection_K": shear_K(K, K_derived),
        "shear_deflection_coefficient": shear_deflection_coefficient,
        "web_stiffeners_required": web_stiffeners_required,
        "reactions": list(reactions),
        "source_page": source_page,
    }


ORIENTATIONS = ("beam", "column")


def _val(v, fn):
    """v is a number, None, or (number, note)."""
    return fn(*v) if isinstance(v, tuple) else fn(v)


def scl_grade(
    *, manufacturer, product, material, grade, orientation, source_page, E, f_b, f_cp, f_c, f_v,
    f_b_size_exponent, f_b_size_exponent_published, f_b_size_small_depth_factor=None,
    E_apparent=None, E_min=None, G=None, f_b_flat=None, f_t=None, f_cp_flat=None, f_v_flat=None,
    SG=None, SG_note=None, mill=None, species=None, stress_class=None, widths_in=None,
    f_b_flat_size=None, f_t_length=None,
) -> dict:
    """Specified-strength record. Stresses/moduli are psi, or (psi, note); None = not published.

    f_b_flat_size: dict(t_ref_in, exponent, exponent_published) or None.
    f_t_length: dict(L_ref_ft, exponent, exponent_published, L_less_than_4ft_factor) or None.
    """
    check(orientation in ORIENTATIONS, f"orientation must be one of {ORIENTATIONS}")
    fbs = f_b_flat_size or {}
    ftl = f_t_length or {}
    return {
        "manufacturer": manufacturer,
        "product": product,
        "material": material,
        "grade": grade,
        "stress_class": stress_class,
        "mill": mill,
        "species": species,
        "orientation": orientation,
        "widths_in": widths_in,
        "E": _val(E, modulus),
        "E_apparent": _val(E_apparent, modulus),
        "E_min": _val(E_min, modulus),
        "G": _val(G, modulus),
        "f_b": _val(f_b, stress),
        "f_b_flat": _val(f_b_flat, stress),
        "f_t": _val(f_t, stress),
        "f_cp": _val(f_cp, stress),
        "f_cp_flat": _val(f_cp_flat, stress),
        "f_c": _val(f_c, stress),
        "f_v": _val(f_v, stress),
        "f_v_flat": _val(f_v_flat, stress),
        "SG": {"value": SG, "note": SG_note},
        "f_b_size_factor": {
            "formula": "f_b * (d_ref / d) ** exponent",
            "d_ref_in": 12,
            "d_ref_mm": 304.8,
            "exponent": f_b_size_exponent,
            "exponent_published": f_b_size_exponent_published,
            "d_less_than_3.5in_factor": f_b_size_small_depth_factor,
        },
        "f_b_flat_size_factor": {
            "formula": "f_b_flat * (t_ref / t) ** exponent, for t > t_ref; use tabulated value for t <= t_ref" if fbs else None,
            "t_ref_in": fbs.get("t_ref_in"),
            "t_ref_mm": round(fbs["t_ref_in"] * IN_TO_MM, 2) if fbs else None,
            "exponent": fbs.get("exponent"),
            "exponent_published": fbs.get("exponent_published"),
        },
        "f_t_length_factor": {
            "formula": "f_t * (L_ref / L) ** exponent; below 4 ft use L_less_than_4ft_factor" if ftl else None,
            "L_ref_ft": ftl.get("L_ref_ft"),
            "L_ref_mm": round(ftl["L_ref_ft"] * 12 * IN_TO_MM) if ftl else None,
            "exponent": ftl.get("exponent"),
            "exponent_published": ftl.get("exponent_published"),
            "L_less_than_4ft_factor": ftl.get("L_less_than_4ft_factor"),
        },
        "source_page": source_page,
    }


def write_yaml(path: Path, data: dict) -> None:
    """Write 'data' as YAML, keys in the order built, one value a line."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000, default_flow_style=False)
    path.write_text(text, encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)}")


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(msg)
