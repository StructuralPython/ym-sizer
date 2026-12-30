"""Shared helpers for extracting EWP design values from manufacturer PDFs.

Every quantity is stored as published (imperial) alongside its conversion to the
units used by sizer/lumber_ewp.py (N, mm, MPa).
"""

import json
import re
from collections import defaultdict
from pathlib import Path

import pdfplumber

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
# --------------------------------------------------------------------------

def length(inches: float) -> dict:
    return {"in": inches, "mm": round(inches * IN_TO_MM, 1)}


def force(lbs) -> dict | None:
    if lbs is None:
        return None
    return {"lbs": lbs, "N": round(lbs * LBF_TO_N)}


def moment(ft_lbs) -> dict:
    return {"ft_lbs": ft_lbs, "N_mm": int(round(ft_lbs * FTLB_TO_NMM, -3))}


def stiffness_EI(x1e6_lb_in2) -> dict:
    """EI published in units of 10^6 lb-in^2."""
    lb_in2 = x1e6_lb_in2 * 10**6
    if isinstance(lb_in2, float) and lb_in2.is_integer():
        lb_in2 = int(lb_in2)
    return {"lb_in2": lb_in2, "N_mm2": int(round(lb_in2 * LBIN2_TO_NMM2, -6))}


def shear_K(x1e6_lbs) -> dict:
    """Coefficient of shear deflection K, published in units of 10^6 lbs."""
    lbs = round(x1e6_lbs * 10**6)
    return {"lbs": lbs, "N": int(round(lbs * LBF_TO_N, -3))}


def weight(plf) -> dict:
    return {"plf": plf, "kg_per_m": round(plf * PLF_TO_KG_PER_M, 2)}


def line_load(plf) -> dict:
    return {"plf": plf, "N_per_mm": round(plf * PLF_TO_N_PER_MM, 2)}


def stress(psi, note: str | None = None) -> dict | None:
    if psi is None:
        return None
    d = {"psi": psi, "MPa": round(psi * PSI_TO_MPA, 2)}
    if note:
        d["note"] = note
    return d


def modulus(psi, note: str | None = None) -> dict | None:
    if psi is None:
        return None
    d = {"psi": psi, "MPa": round(psi * PSI_TO_MPA)}
    if note:
        d["note"] = note
    return d


def reaction_pair(no_stiff, with_stiff) -> dict:
    """Reaction resistance without/with web (bearing) stiffeners; None = N.A."""
    return {"no_web_stiffeners": force(no_stiff), "with_web_stiffeners": force(with_stiff)}


def na(token: str):
    """Numeric token, or None for 'N.A.' / 'NA' (with any footnote marker)."""
    return None if token.upper().startswith("N") else num(token)


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)}")


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(msg)
