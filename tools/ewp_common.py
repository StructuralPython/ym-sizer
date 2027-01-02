"""Shared helpers for extracting EWP design values from manufacturer PDFs.

Every quantity is stored as published (imperial) alongside its conversion to the
units used by sizer/lumber_ewp.py (N, mm, MPa).
"""

import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pdfplumber
import yaml

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw_materials"
DATA = ROOT / "sizer" / "data"

# Unit conversions to N, mm, MPa
PSI_TO_MPA = 0.00689475729
LBF_TO_N = 4.44822162
IN_TO_MM = 25.4
FTLB_TO_NMM = LBF_TO_N * 12 * IN_TO_MM  # 1 ft-lb = 1355.818 N.mm
LBIN2_TO_NMM2 = LBF_TO_N * IN_TO_MM**2  # 1 lb-in^2 = 2869.85 N.mm^2
PLF_TO_KG_PER_M = 0.45359237 / 0.3048
PLF_TO_N_PER_MM = LBF_TO_N / (12 * IN_TO_MM)


def mm(inches) -> int:
    """Length in inches to whole mm, rounding halves up (e.g. 3-1/2 in. = 89 mm, 12 in. = 305 mm).
    Computed in decimal so that a published dimension is not pushed across a half by float error."""
    exact = Decimal(str(inches)) * Decimal(str(IN_TO_MM))
    return int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP))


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
    return {"in": inches, "mm": mm(inches)}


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


def mpa(MPa, note: str | None = None) -> dict:
    """A stress or modulus published in MPa (CSA O86): no psi value."""
    return {"psi": None, "MPa": MPa, "note": note}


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


FACTOR_MODES = ("replace", "multiply")


def custom_factor(*, name, strength, mode, description, cases, constants, source, note=None) -> dict:
    """A custom modification factor record, as read by sizer/factors.py.

    cases: list of (when, formula); when = None for the last (otherwise) case.
    constants: list of (name, value in N/mm/MPa, value as published).
    """
    check(mode in FACTOR_MODES, f"mode must be one of {FACTOR_MODES}")
    check(cases and cases[-1][0] is None, f"{name}: the last case must have no condition")
    return {
        "name": name,
        "strength": strength,
        "mode": mode,
        "description": description,
        "cases": [{"when": when, "formula": formula} for when, formula in cases],
        "constants": [{"name": n, "value": v, "published": str(p)} for n, v, p in constants],
        "source": source,
        "note": note,
    }


def depth_factor(*, exponent, exponent_published, source, small_depth_factor=None, note=None) -> dict:
    """K_Zb on edgewise f_b: (12 in. / d) ** exponent, optionally a fixed factor for d < 3-1/2 in.
    It replaces the CSA O86 K_Zb."""
    constants = [("d_ref", mm(12), "12 in."), ("exponent", exponent, exponent_published)]
    cases = [(None, "(d_ref / d) ** exponent")]
    if small_depth_factor is not None:
        constants += [("d_small", mm(3.5), "3-1/2 in."),
                      ("small_depth_factor", small_depth_factor, small_depth_factor)]
        cases.insert(0, ("d < d_small", "small_depth_factor"))
    return custom_factor(
        name="K_Zb", strength="f_b", mode="replace",
        description="Depth factor for edgewise bending (f_b is for a 12 in. depth)",
        cases=cases, constants=constants, source=source, note=note,
    )


def flat_thickness_factor(*, t_ref_in, t_ref_published, exponent, exponent_published, source) -> dict:
    """K_Zb_flat on flatwise f_b: (t_ref / t) ** exponent for t > t_ref, else 1.0."""
    return custom_factor(
        name="K_Zb_flat", strength="f_b_flat", mode="replace",
        description=f"Thickness factor for flatwise bending (f_b_flat is for a {t_ref_published} thickness)",
        cases=[("t <= t_ref", "1.0"), (None, "(t_ref / t) ** exponent")],
        constants=[("t_ref", mm(t_ref_in), t_ref_published),
                   ("exponent", exponent, exponent_published)],
        source=source,
    )


def tension_length_factor(*, L_ref_ft, exponent, exponent_published, short_length_factor, source) -> dict:
    """K_Zt on f_t: (L_ref / L) ** exponent, or a fixed factor for L < 4 ft."""
    return custom_factor(
        name="K_Zt", strength="f_t", mode="replace",
        description=f"Length factor for tension parallel to grain (f_t is for a {L_ref_ft} ft length)",
        cases=[("L < L_short", "short_length_factor"), (None, "(L_ref / L) ** exponent")],
        constants=[("L_ref", mm(L_ref_ft * 12), f"{L_ref_ft} ft"),
                   ("exponent", exponent, exponent_published),
                   ("L_short", mm(4 * 12), "4 ft"),
                   ("short_length_factor", short_length_factor, short_length_factor)],
        source=source,
    )


def scl_grade(
    *, manufacturer, product, material, grade, orientation, source_page, E, f_b, f_cp, f_c, f_v,
    factors, E_apparent=None, E_min=None, E_05=None, G=None, f_b_flat=None, f_b_neg=None, f_t=None,
    f_cp_flat=None, f_v_flat=None, SG=None, SG_note=None, mill=None, species=None,
    stress_class=None, widths_in=None, units="psi",
) -> dict:
    """Specified-strength record. Stresses/moduli are psi, or (psi, note); None = not published.

    units="MPa": stresses/moduli are published in MPa (CSA O86); the psi leaves are null.
    factors: list of custom_factor() records (depth_factor(), flat_thickness_factor(), ...).
    A manufacturer's grade has at least its depth factor; CSA O86 grades have none.
    orientation: None for grades that are not beam or column grades (sawn lumber).
    """
    check(orientation is None or orientation in ORIENTATIONS, f"orientation must be None or one of {ORIENTATIONS}")
    check(units in ("psi", "MPa"), "units must be 'psi' or 'MPa'")
    check(units == "MPa" or len(factors) > 0, "every manufacturer grade has at least its depth factor")
    if units == "MPa":
        stress_fn = modulus_fn = mpa
    else:
        stress_fn, modulus_fn = stress, modulus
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
        "E": _val(E, modulus_fn),
        "E_apparent": _val(E_apparent, modulus_fn),
        "E_min": _val(E_min, modulus_fn),
        "E_05": _val(E_05, modulus_fn),
        "G": _val(G, modulus_fn),
        "f_b": _val(f_b, stress_fn),
        "f_b_flat": _val(f_b_flat, stress_fn),
        "f_b_neg": _val(f_b_neg, stress_fn),
        "f_t": _val(f_t, stress_fn),
        "f_cp": _val(f_cp, stress_fn),
        "f_cp_flat": _val(f_cp_flat, stress_fn),
        "f_c": _val(f_c, stress_fn),
        "f_v": _val(f_v, stress_fn),
        "f_v_flat": _val(f_v_flat, stress_fn),
        "SG": {"value": SG, "note": SG_note},
        "factors": list(factors),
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
