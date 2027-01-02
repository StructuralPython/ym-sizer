"""
ymprint blocks for wood members, designed to CSA O86 from the materials in sizer/data:

    _WoodSection       lumber, timber and EWP rectangular sections, as beams or columns
    _WoodJoistSection  lumber, EWP and I-joists at a set spacing (K_H from the spacing)
    _GlulamSection     glulam as a beam, column, joist or panel (on the flat)

Each block picks its material in order, with choices that narrow as you go: product
type, then manufacturer, then material, then grade, then the size and the options that
apply. With `analysis: $b1` (the variable of a beamz9000 `_beam` block) it checks the
member against the analysis; without it, it gives the member's capacities, with K_D = 1.0
unless another is chosen. `summary: quick` gives one table; `summary: detailed` adds the
strengths and every factor used.

    Header H1:
      - _WoodSection_h1:
          product: EWP
          manufacturer: Weyerhaeuser
          material: PSL
          grade: 2.2E
          width: 89
          depth: 356
          length: 4.8 m
          analysis: $header
          sustained_cases: [D]
          transient_cases: [S]
          bearing_length: 89
          support: S-P-F No. 1/No. 2
          summary: detailed

The blocks are found through the `ymprint.blocks` entry point.
"""

from __future__ import annotations

import functools
import math
import re
from collections.abc import Mapping
from typing import Any, Literal, Optional, Union

import yaml
from pydantic import BaseModel, ConfigDict, Field

from sizer import DATA_DIR, beamz_results
from sizer.wood_beam_columns import (
    GlulamBeamColumn,
    LumberBeamColumn,
    WoodBeamColumn,
    glulam_strengths,
)

# Sizes that the size choices offer, in mm. Lumber: CSA O141 dressed sizes. EWP: the
# depths in the manufacturers' tables. Glulam: the standard widths and depths of 38 mm
# laminations.
LUMBER_WIDTHS = [38, 64, 89]
LUMBER_DEPTHS = [89, 140, 184, 235, 286]
EWP_DEPTHS = [140, 184, 235, 241, 286, 292, 302, 356, 406, 457, 508, 559, 610]
GLULAM_WIDTHS = [80, 130, 175, 215, 265, 315, 365]
GLULAM_DEPTHS = [38 * n for n in range(4, 49)]
SPACINGS = {300: "300 mm (12 in)", 400: "400 mm (16 in)", 488: "488 mm (19.2 in)", 600: "600 mm (24 in)"}
DEFLECTION_LIMITS = [180, 240, 360, 480, 600]
LOAD_DURATIONS = {0.65: "0.65 (long term)", 1.0: "1.0 (standard term)", 1.15: "1.15 (short term)"}
FASTENINGS = ["nailed", "bolted", "split ring"]

CHECK_NAMES = {
    "moment": "Bending",
    "shear": "Shear",
    "compression": "Compression",
    "interaction": "Bending and axial",
    "bearing": "Bearing",
    "deflection": "Deflection",
}


def mm(inches: float) -> int:
    """Inches to whole mm, rounding halves up"""
    return int(inches * 25.4 + 0.5)


# The materials in sizer/data, as the choices offer them


@functools.cache
def _records(pattern: str, key: str) -> list[dict]:
    out = []
    for path in sorted(DATA_DIR.glob(f"*/{pattern}")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for record in data[key]:
            out.append({**record, "_file": str(path.relative_to(DATA_DIR))})
    return out


def _grade_label(record: dict) -> str:
    """The grade as a choice shows it: Roseburg's LVL also names its species"""
    if record["manufacturer"] == "Roseburg" and record.get("species"):
        short = {"Douglas fir": "DF", "Southern pine": "SP"}.get(record["species"], record["species"])
        return f"{record['grade']} {short}"
    return record["grade"]


@functools.cache
def catalog() -> dict:
    """
    Returns {product: {manufacturer: {material: {grade: record}}}} for the lumber, timber,
    EWP and glulam grades, and the I-joists (grade = series)
    """
    tree: dict = {"Lumber": {}, "Timber": {}, "EWP": {}, "Glulam": {}, "I-joist": {}}
    for record in _records("*_specified_strengths.yml", "grades"):
        material = record["material"]
        if material == "sawn lumber":
            branch = tree["Lumber"].setdefault(record["manufacturer"], {}).setdefault(record["species"], {})
        elif material == "glulam":
            branch = tree["Glulam"].setdefault(record["manufacturer"], {}).setdefault("D.Fir-L", {})
        else:
            branch = tree["EWP"].setdefault(record["manufacturer"], {}).setdefault(material, {})
        branch[_grade_label(record)] = record
    for record in _records("*_joists.yml", "joists"):
        series = record["series"]
        name = series if series.startswith(record["product"]) else f"{record['product']} {series}"
        branch = tree["I-joist"].setdefault(record["manufacturer"], {}).setdefault(record["product"], {})
        branch.setdefault(name, []).append(record)
    return tree


@functools.cache
def system_factors() -> dict[str, dict]:
    data = yaml.safe_load((DATA_DIR / "csa_o86" / "system_factors.yml").read_text(encoding="utf-8"))
    return {entry["product"]: entry for entry in data["factors"]}


def support_strengths() -> dict[str, float]:
    """The f_cp of the lumber grades that a member may bear on, e.g. 'S-P-F No. 1/No. 2'"""
    out = {}
    for manufacturer, species in catalog()["Lumber"].items():
        for name, grades in species.items():
            for grade, record in grades.items():
                out[f"{name} {grade}"] = record["f_cp"]["MPa"]
    return out


# The block values


class _Common(BaseModel):
    """Fields that every block has, after the material and size"""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    length: Union[float, str, None] = Field(
        None, description="Member length: e.g. 4.8 m, 16 ft, or a number of mm. Default: the "
        "length of the analysed beam.",
    )
    analysis: Any = Field(
        None, description="The results of a beamz9000 `_beam` block, e.g. $b1. Without it, the "
        "block gives the member's capacities.",
    )
    combos: Optional[list[str]] = Field(None, description="The load combinations to check. Default: all.")
    sustained_cases: list[str] = Field(default_factory=list, description="Long-term load cases (e.g. D).")
    transient_cases: list[str] = Field(default_factory=list, description="Standard-term load cases (e.g. L, S).")
    short_term_cases: list[str] = Field(default_factory=list, description="Short-term load cases (e.g. W, E).")
    K_D: Optional[float] = Field(
        None, description="Load duration factor for every combination. Default: calculated from the "
        "load cases with an analysis, else 1.0.",
    )
    K_S: float = Field(1.0, description="Service condition factor.")
    K_T: float = Field(1.0, description="Treatment factor.")
    unsupported_length: Union[float, str, None] = Field(
        None, description="Laterally unsupported length of the compression edge, L_u. Default: fully supported.",
    )
    bearing_length: Union[float, str, None] = Field(None, description="Bearing length at the supports, L_b.")
    support: Optional[str] = Field(
        None, description="The lumber the member bears on (e.g. S-P-F No. 1/No. 2): its f_cp is also checked.",
    )
    live_deflection_combos: Optional[list[str]] = Field(None, description="Deflection combinations for live load.")
    total_deflection_combos: Optional[list[str]] = Field(None, description="Deflection combinations for total load.")
    live_deflection_limit: int = Field(360, description="n in L/n for live load.")
    total_deflection_limit: int = Field(240, description="n in L/n for total load.")
    summary: Literal["quick", "detailed"] = Field(
        "quick", description="quick: one table of the checks or capacities; detailed: also the "
        "strengths and every factor.",
    )
    title: Optional[str] = Field(None, description="A heading over the tables. Default: the member's description.")


class _WoodSectionFields(BaseModel):
    product: Optional[str] = Field(None, description="Lumber, Timber or EWP.")
    manufacturer: Optional[str] = Field(None, description="Whose grades: CSA O86 for lumber, else the manufacturer.")
    material: Optional[str] = Field(None, description="e.g. S-P-F, D-L, LVL, LSL, PSL.")
    grade: Optional[str] = Field(None, description="e.g. No. 1/No. 2, SS, 2.2E.")
    width: Optional[float] = Field(None, description="Width of one ply, in mm.")
    depth: Optional[float] = Field(None, description="Depth in the plane of bending, in mm.")
    plies: int = Field(1, description="Plies side by side.")
    fastening: Optional[str] = Field(None, description="How built-up lumber plies are fastened, for columns.")
    use: Literal["beam", "column"] = Field("beam", description="beam or column.")


class _WoodJoistFields(BaseModel):
    product: Optional[str] = Field(None, description="Lumber, EWP or I-joist.")
    manufacturer: Optional[str] = None
    material: Optional[str] = Field(None, description="e.g. S-P-F, LVL, or the I-joist product (TJI, RFPI, ...).")
    grade: Optional[str] = Field(None, description="e.g. No. 1/No. 2, 2.0E, or the I-joist series.")
    width: Optional[float] = Field(None, description="Width, in mm (not for I-joists).")
    depth: Optional[float] = Field(None, description="Depth, in mm.")
    spacing: Optional[float] = Field(None, description="Joist spacing, in mm. Sets K_H.")


class _GlulamFields(BaseModel):
    manufacturer: Optional[str] = None
    material: Optional[str] = None
    grade: Optional[str] = Field(None, description="e.g. 24f-EX, 16c-E.")
    use: Literal["beam", "column", "joist", "panel"] = Field(
        "beam", description="beam, column, joist, or panel (on the flat: bending about the weak axis).",
    )
    width: Optional[float] = Field(None, description="Glulam width, in mm (a panel's thickness).")
    depth: Optional[float] = Field(None, description="Glulam depth, in mm (a panel's width).")
    spacing: Optional[float] = Field(None, description="Joist spacing, in mm (use: joist). Sets K_H.")
    use_Cv: Optional[bool] = Field(None, description="Check shear with C_V. Default: from the volume (2.0 m³ or more).")


def _block_model(name: str, doc: str, fields: type[BaseModel]) -> type[_Common]:
    """A block model with the material and size fields first (they lead the card), then the rest"""
    from pydantic import create_model

    specs = {k: (f.annotation, f) for k, f in fields.model_fields.items()}
    specs.update({k: (f.annotation, f) for k, f in _Common.model_fields.items()})
    model = create_model(name, __config__=_Common.model_config, __doc__=doc, **specs)
    model.__module__ = __name__
    return model


WoodSectionBlock = _block_model(
    "WoodSectionBlock", "A lumber, timber or EWP section as a beam or column, to CSA O86.", _WoodSectionFields)
WoodJoistSectionBlock = _block_model(
    "WoodJoistSectionBlock", "Lumber, EWP or I-joists at a set spacing, to CSA O86. No point loads.",
    _WoodJoistFields)
GlulamSectionBlock = _block_model(
    "GlulamSectionBlock", "Glulam as a beam, column, joist or panel (on the flat), to CSA O86.", _GlulamFields)


# Choices


def _pick(options, value: dict, field: str, before: str):
    """Choices for 'field', or a note saying what to pick first"""
    if options is None:
        return {"choices": [], "note": f"Pick the {before} first"}
    options = list(options)
    if not options:
        return {"choices": [], "note": "There are none in ym-sizer's data yet"}
    return options


def _material_choices(value: dict, products: list[str]) -> tuple[dict, Any]:
    """The product, manufacturer, material and grade choices; returns (choices, the pick)"""
    tree = catalog()
    out: dict = {"product": products}
    makers = tree.get(value.get("product")) if value.get("product") in products else None
    out["manufacturer"] = _pick(makers, value, "manufacturer", "product")
    materials = makers.get(value.get("manufacturer")) if makers else None
    out["material"] = _pick(materials, value, "material", "manufacturer")
    grades = materials.get(value.get("material")) if materials else None
    out["grade"] = _pick(grades, value, "grade", "material")
    picked = grades.get(value.get("grade")) if grades else None
    return out, picked


def _options(out: dict, value: dict) -> dict:
    out["K_D"] = [{"value": k, "label": v} for k, v in LOAD_DURATIONS.items()]
    out["support"] = list(support_strengths())
    out["live_deflection_limit"] = DEFLECTION_LIMITS
    out["total_deflection_limit"] = DEFLECTION_LIMITS
    return out


def _ewp_widths(record: dict) -> list[int]:
    return [mm(w) for w in record.get("widths_in") or [1.75, 3.5]]


def wood_section_choices(value: dict) -> dict:
    out, record = _material_choices(value, ["Lumber", "Timber", "EWP"])
    product = value.get("product")
    if record is None:
        note = {"choices": [], "note": "Pick the grade first"}
        out["width"], out["depth"] = note, note
    elif product == "Lumber":
        out["width"], out["depth"] = LUMBER_WIDTHS, LUMBER_DEPTHS
    else:
        out["width"], out["depth"] = _ewp_widths(record), EWP_DEPTHS
    # A drop-down on every card: built-up lumber only
    out["fastening"] = FASTENINGS if product == "Lumber" else {"choices": [], "note": "Only for built-up lumber"}
    out["plies"] = [1, 2, 3, 4]
    return _options(out, value)


def wood_joist_choices(value: dict) -> dict:
    out, record = _material_choices(value, ["Lumber", "EWP", "I-joist"])
    product = value.get("product")
    if record is None:
        note = {"choices": [], "note": "Pick the grade first"}
        out["width"], out["depth"] = note, note
    elif product == "I-joist":
        out["width"] = {"choices": [], "note": "An I-joist's width is its flange's"}
        out["depth"] = sorted({r["depth"]["mm"] for r in record})
    elif product == "Lumber":
        out["width"], out["depth"] = LUMBER_WIDTHS, LUMBER_DEPTHS
    else:
        out["width"], out["depth"] = _ewp_widths(record), EWP_DEPTHS
    out["spacing"] = [{"value": k, "label": v} for k, v in SPACINGS.items()]
    return _options(out, value)


def glulam_choices(value: dict) -> dict:
    makers = catalog()["Glulam"]
    out: dict = {"manufacturer": list(makers)}
    materials = makers.get(value.get("manufacturer"))
    out["material"] = _pick(materials, value, "material", "manufacturer")
    grades = materials.get(value.get("material")) if materials else None
    # 24f-E is there for panels, which use its f_b_neg; members pick 24f-EX
    out["grade"] = _pick(grades, value, "grade", "material")
    out["width"], out["depth"] = GLULAM_WIDTHS, GLULAM_DEPTHS
    out["spacing"] = [{"value": k, "label": v} for k, v in SPACINGS.items()]
    return _options(out, value)


# Building the member


LENGTH = re.compile(r"^\s*([0-9]*\.?[0-9]+)\s*(mm|m|in|ft)?\s*$")
TO_MM = {"mm": 1.0, "m": 1000.0, "in": 25.4, "ft": 304.8, None: 1.0}


def to_mm(value: Union[float, str, None], name: str) -> Optional[float]:
    if value is None or isinstance(value, (int, float)):
        return value
    match = LENGTH.match(str(value))
    if not match:
        raise ValueError(f"{name}: {value!r} is not a length; write e.g. 4.8 m, 16 ft, 400 mm")
    return float(match.group(1)) * TO_MM[match.group(2)]


def capacity_results(L: float) -> dict:
    """A one-span analysis with a nominal load, for the capacities without an analysis"""
    import beamz9000 as bz

    beam = bz.parse_beam({
        "spans": [f"{L / 1000} m"], "supports": ["pin", "roller"], "ei": "1000 kN*m**2",
        "loads": [{"dist": {"w": "1 N/m", "case": "Capacity"}}],
        "load_combos": {"forces": {"Capacities": {"Capacity": 1.0}}},
        "results": ["forces", "reactions", "arrays", "axial"],
    })
    return beam.analyze()


def _member_length(block: _Common) -> float:
    L = to_mm(block.length, "length")
    if L is None and isinstance(block.analysis, Mapping) and "model" in block.analysis:
        model = block.analysis["model"]
        L = 1000.0 * float(model.node_locations[-1])
    if L is None:
        raise ValueError("length: give the member's length (e.g. 4.8 m), or an analysis to take it from")
    return L


def _common_kwargs(block: _Common, results: Mapping, has_analysis: bool) -> dict:
    support = None
    if block.support:
        strengths = support_strengths()
        if block.support not in strengths:
            raise ValueError(f"support: {block.support!r} isn't one of {list(strengths)}")
        support = strengths[block.support]
    K_D = block.K_D if block.K_D is not None or has_analysis else 1.0
    return dict(
        analysis_results=results,
        combos=block.combos if has_analysis else None,
        sustained_cases=block.sustained_cases,
        transient_cases=block.transient_cases,
        short_term_cases=block.short_term_cases,
        K_D=K_D,
        K_S=block.K_S,
        K_T=block.K_T,
        L_u=to_mm(block.unsupported_length, "unsupported_length"),
        L_b=to_mm(block.bearing_length, "bearing_length"),
        f_cp_support=support,
        live_deflection_combos=block.live_deflection_combos if has_analysis else None,
        total_deflection_combos=block.total_deflection_combos if has_analysis else None,
        live_deflection_limit=block.live_deflection_limit,
        total_deflection_limit=block.total_deflection_limit,
    )


class Built:
    """A member and what the tables say about it"""

    def __init__(self, member, description, has_analysis, notes, strengths):
        self.member = member
        self.description = description
        self.has_analysis = has_analysis
        self.notes = notes
        self.strengths = strengths  # [(property, value, source)]


def _results(block: _Common, L: float):
    if block.analysis is None:
        return capacity_results(L), False
    if not isinstance(block.analysis, Mapping) or "cases" not in block.analysis:
        raise ValueError("analysis: give the results of a `_beam` block, e.g. $b1")
    return block.analysis, True


def _strength_rows(record: dict, names=("f_b", "f_v", "f_c", "f_cp", "E")) -> list:
    src = f"{record['_file']}" + (f", p. {record['source_page']}" if record.get("source_page") else "")
    rows = []
    for name in names:
        value = record[name]["MPa"] if isinstance(record.get(name), dict) else record.get(name)
        if value is not None:
            rows.append((name, f"{value:g} MPa", src))
    return rows


def _picks(block) -> dict:
    return {k: getattr(block, k) for k in ("product", "manufacturer", "material", "grade")}


def _require(block, fields):
    missing = [f for f in fields if getattr(block, f) in (None, "")]
    if missing:
        raise ValueError(f"Pick the {', '.join(missing)}")


def build_wood_section(block: WoodSectionBlock) -> Built:
    _require(block, ["product", "manufacturer", "material", "grade", "width", "depth"])
    out, record = _material_choices(_picks(block), ["Lumber", "Timber", "EWP"])
    if record is None:
        raise ValueError(f"grade: {block.grade!r} isn't a {block.material} grade of {block.manufacturer}")
    L = _member_length(block)
    results, has_analysis = _results(block, L)
    kwargs = _common_kwargs(block, results, has_analysis)
    strengths = dict(
        f_b=record["f_b"]["MPa"], f_v=record["f_v"]["MPa"], f_c=record["f_c"]["MPa"],
        f_cp=record["f_cp"]["MPa"], E=record["E"]["MPa"],
    )
    notes = []
    if block.product == "Lumber":
        E_05 = record["E_05"]["MPa"]
        member = LumberBeamColumn(
            species=block.material, grade=block.grade, b=block.width * block.plies, d=block.depth, L=L,
            n_plies=block.plies, fastening=block.fastening if block.plies > 1 else None,
            E_05=E_05, **strengths, **kwargs,
        )
        rows = _strength_rows(record, ("f_b", "f_v", "f_c", "f_cp", "E", "E_05"))
    else:
        E_05 = 0.87 * record["E"]["MPa"]
        member = WoodBeamColumn(
            b=block.width * block.plies, d=block.depth, L=L, E_05=E_05, ewp=True,
            custom_factors=record, **strengths, **kwargs,
        )
        rows = _strength_rows(record) + [("E_05", f"{E_05:.0f} MPa", "0.87 E")]
        notes.append(f"{record['manufacturer']}'s factors are applied: "
                     + ", ".join(f.name for f in member.custom_factors if member.check_of(f.strength)))
    if block.use == "beam" and not has_analysis:
        member.f_c = None
    plies = f"{block.plies}-ply " if block.plies > 1 else ""
    description = (f"{plies}{block.width:g} × {block.depth:g} {block.material} {block.grade}"
                   f" ({record['manufacturer']}), {block.use}, L = {L / 1000:.2f} m")
    return Built(member, description, has_analysis, notes, rows)


def build_joist(block: WoodJoistSectionBlock) -> Built:
    _require(block, ["product", "manufacturer", "material", "grade", "depth", "spacing"])
    _, record = _material_choices(_picks(block), ["Lumber", "EWP", "I-joist"])
    if record is None:
        raise ValueError(f"grade: {block.grade!r} isn't a {block.material} grade of {block.manufacturer}")
    L = _member_length(block)
    results, has_analysis = _results(block, L)
    if has_analysis:
        cases = beamz_results.point_load_cases(results)
        if cases:
            raise ValueError(
                f"analysis: joists aren't designed for point (transfer) loads, and load case "
                f"{', '.join(repr(c) for c in cases)} has one. Use a `_WoodSection` (or "
                "`_GlulamSection`) beam for a member that carries point loads."
            )
    kwargs = _common_kwargs(block, results, has_analysis)
    product_key = {"Lumber": "lumber", "EWP": "ewp", "I-joist": "i-joist"}[block.product]
    system = system_factors()[product_key]
    K_H = system["K_H"] if block.spacing <= system["max_spacing_mm"] else 1.0
    notes = [f"K_H = {K_H:g} at {block.spacing:g} mm spacing: {system['source']} ({system['condition']})"]
    if block.product == "I-joist":
        joist = next((r for r in record if r["depth"]["mm"] == block.depth), None)
        if joist is None:
            raise ValueError(f"depth: {block.grade} doesn't come in {block.depth:g} mm")
        end = [r for r in joist["reactions"] if r["type"] == "end" and not r["web_stiffeners"]
               and r["resistance"]["N"] is not None]
        Q_r = end[0]["resistance"]["N"] if end else None
        L_b_pub = end[0]["bearing_length"]["mm"] if end else None
        kwargs.pop("f_cp_support")
        member = WoodBeamColumn(
            b=joist["flange_width"]["mm"], d=joist["depth"]["mm"], L=L, EI=joist["EI"]["N_mm2"],
            M_r=joist["M_r"]["N_mm"], V_r=joist["V_r"]["N"], Q_r=Q_r if kwargs["L_b"] else None,
            L_b_published=L_b_pub, ewp=True, **kwargs,
        )
        src = f"{joist['_file']}, p. {joist['source_page']}"
        rows = [
            ("M_r", f"{joist['M_r']['N_mm'] / 1e6:.2f} kN·m", src),
            ("V_r", f"{joist['V_r']['N'] / 1e3:.2f} kN", src),
            ("EI", f"{joist['EI']['N_mm2'] / 1e9:.0f} kN·m²", src),
        ]
        if Q_r:
            rows.append(("Q_r", f"{Q_r / 1e3:.2f} kN at {L_b_pub} mm end bearing", src))
        notes.append("The published resistances are for one joist, for standard term (K_D = 1.0); "
                     "only K_D is applied to them. Shear deflection isn't included.")
        description = f"{block.grade} × {block.depth:g} ({block.manufacturer}) @ {block.spacing:g} mm, L = {L / 1000:.2f} m"
    else:
        _require(block, ["width"])
        strengths = dict(f_b=record["f_b"]["MPa"], f_v=record["f_v"]["MPa"], f_cp=record["f_cp"]["MPa"], E=record["E"]["MPa"])
        if block.product == "Lumber":
            member = LumberBeamColumn(species=block.material, grade=block.grade, b=block.width, d=block.depth,
                                      L=L, K_H=K_H, **strengths, **kwargs)
            rows = _strength_rows(record, ("f_b", "f_v", "f_cp", "E"))
        else:
            member = WoodBeamColumn(b=block.width, d=block.depth, L=L, K_H=K_H, ewp=True,
                                    custom_factors=record, **strengths, **kwargs)
            rows = _strength_rows(record, ("f_b", "f_v", "f_cp", "E"))
        description = (f"{block.width:g} × {block.depth:g} {block.material} {block.grade} ({record['manufacturer']})"
                       f" @ {block.spacing:g} mm, L = {L / 1000:.2f} m")
    rows.append(("K_H", f"{K_H:g}", system["source"]))
    return Built(member, description, has_analysis, notes, rows)


def build_glulam(block: GlulamSectionBlock) -> Built:
    _require(block, ["manufacturer", "material", "grade", "width", "depth"])
    grades = catalog()["Glulam"].get(block.manufacturer, {}).get(block.material, {})
    record = grades.get(block.grade)
    if record is None:
        raise ValueError(f"grade: {block.grade!r} isn't one of {list(grades)}")
    L = _member_length(block)
    results, has_analysis = _results(block, L)
    kwargs = _common_kwargs(block, results, has_analysis)
    beam = beamz_results.beam_from_model(results)
    strengths = glulam_strengths(block.grade)
    notes, rows = [], _strength_rows(record, ("f_b", "f_b_neg", "f_v", "f_c", "f_cp", "E"))
    rows.append(("E_05", f"{strengths['E_05']:.0f} MPa", "0.87 E"))
    b, d, b_lam, use_Cv = block.width, block.depth, None, block.use_Cv
    K_H = 1.0
    if block.use == "joist":
        if block.spacing is None:
            raise ValueError("spacing: pick the joist spacing")
        system = system_factors()["glulam"]
        K_H = system["K_H"] if block.spacing <= system["max_spacing_mm"] else 1.0
        notes.append(f"K_H = {K_H:g} at {block.spacing:g} mm spacing: {system['source']} ({system['condition']})")
        rows.append(("K_H", f"{K_H:g}", system["source"]))
    if block.use == "panel":
        # On the flat: bending about the weak axis, with f_b_neg of the non-X grade
        flat_grade = block.grade[:-1] if block.grade.endswith("X") else block.grade
        flat = glulam_strengths(flat_grade) if flat_grade in grades else None
        if flat is None:
            raise ValueError(f"grade: a panel of {block.grade} uses f_b_neg of {flat_grade}, which isn't in the data")
        strengths = {**strengths, "f_b": flat["f_b_neg"], "f_b_neg": flat["f_b_neg"]}
        b, d, b_lam, use_Cv = block.depth, block.width, block.width, False
        notes.append(f"On the flat, f_b = f_b_neg of {flat_grade} = {flat['f_b_neg']:g} MPa, with the "
                     f"laminations ({block.width:g} mm wide) as the panel's thickness. Shear is checked "
                     "without C_V.")
        rows = [r for r in rows if r[0] not in ("f_b", "f_b_neg")]
        rows.insert(0, ("f_b (flat)", f"{flat['f_b_neg']:g} MPa", f"f_b_neg of {flat_grade}"))
    member = GlulamBeamColumn(
        grade=block.grade, b=b, d=d, L=L, beam=beam, b_lam=b_lam, use_Cv=use_Cv, K_H=K_H,
        **strengths, **kwargs,
    )
    if block.use in ("beam", "joist", "panel") and not has_analysis:
        member.f_c = None
    if block.use == "panel":
        description = (f"{block.width:g} mm thick {block.grade} panel, {block.depth:g} mm wide"
                       f" ({block.manufacturer}), L = {L / 1000:.2f} m")
    else:
        spacing = f" @ {block.spacing:g} mm" if block.use == "joist" else ""
        description = (f"{block.width:g} × {block.depth:g} {block.grade} glulam ({block.manufacturer}), "
                       f"{block.use}{spacing}, L = {L / 1000:.2f} m")
    return Built(member, description, has_analysis, notes, rows)


# Tables


def _has_axial(m) -> bool:
    try:
        return any(m.factored_compressions().values()) or any(m.factored_tensions().values())
    except (ValueError, KeyError):
        return False


def shown_checks(m) -> list[str]:
    """The supported checks, less compression and interaction when there's no axial load"""
    checks = m.supported_checks()
    if not _has_axial(m):
        checks = [c for c in checks if c not in ("compression", "interaction")]
    return checks


def check_rows(built: Built) -> list[list]:
    """[check, combo, demand, resistance, DCR, limit, result] for each check"""
    m = built.member
    rows = []
    shown = shown_checks(m)
    for check, result in m.check_results().items():
        if check not in shown:
            continue
        combo, dcr = result["combo"], result["dcr"]
        demand = resistance = ""
        if check == "moment":
            if isinstance(m, GlulamBeamColumn) and any(m.factored_negative_moments().values()):
                pos = m.factored_positive_moments()[combo] / m.factored_moment_resistances()[combo]
                neg = m.negative_moment_dcrs()[combo]
                if neg > pos:
                    demand = f"{abs(m.factored_negative_moments()[combo]) / 1e6:.1f} kN·m (−)"
                    resistance = f"{m.factored_negative_moment_resistances()[combo] / 1e6:.1f} kN·m"
                else:
                    demand = f"{m.factored_positive_moments()[combo] / 1e6:.1f} kN·m"
                    resistance = f"{m.factored_moment_resistances()[combo] / 1e6:.1f} kN·m"
            else:
                demand = f"{m.factored_moments()[combo] / 1e6:.1f} kN·m"
                resistance = f"{m.factored_moment_resistances()[combo] / 1e6:.1f} kN·m"
        elif check == "shear":
            uses_Cv = isinstance(m, GlulamBeamColumn) and "C_V" in m.factors.get("shear", {}).get(combo, {})
            if uses_Cv:
                demand = f"W_f {m.factored_total_loads()[combo] / 1e3:.1f} kN"
                resistance = f"W_r {m.factored_total_load_resistances()[combo] / 1e3:.1f} kN"
            else:
                demand = f"{m.factored_shears()[combo] / 1e3:.1f} kN"
                resistance = f"{m.factored_shear_resistances()[combo] / 1e3:.1f} kN"
        elif check == "compression":
            demand = f"{abs(m.factored_compressions()[combo]) / 1e3:.1f} kN"
            resistance = f"{m.factored_compressive_resistances()[combo] / 1e3:.1f} kN"
        elif check == "bearing":
            demand = f"{m.factored_bearings()[combo] / 1e3:.1f} kN"
            resistance = f"{m.factored_bearing_resistances()[combo] / 1e3:.1f} kN"
            if m.f_cp_support is not None and m.bearing_governed_by()[combo] == "support":
                resistance += " (support)"
        elif check == "deflection":
            table = m.deflection_table()
            row = table[table["Combo"] == combo].sort_values("Ratio").iloc[-1]
            demand = f"{row['Deflection']:.1f} mm"
            resistance = f"{row['Allowed']:.1f} mm ({row['Limit']})"
        rows.append([CHECK_NAMES[check], combo, demand, resistance, f"{dcr:.3f}",
                     f"{1 + result['tolerance']:.2f}", "PASS" if result["passes"] else "FAIL"])
    return rows


def capacity_rows(built: Built) -> list[list]:
    """[resistance, value, notes] without an analysis"""
    m = built.member
    combo = next(iter(m.load_duration_factors()))
    K_D = m.load_duration_factors()[combo]
    rows = [["M_r", f"{m.factored_moment_resistances()[combo] / 1e6:.2f} kN·m",
             "fully supported" if m.L_u is None else f"L_u = {m.L_u:g} mm"]]
    if isinstance(m, GlulamBeamColumn) and m.f_b_neg is not None and m.f_b_neg != m.f_b:
        rows.append(["M_r (−)", f"{m.factored_negative_moment_resistances()[combo] / 1e6:.2f} kN·m", "negative moment"])
    rows.append(["V_r", f"{m.factored_shear_resistances()[combo] / 1e3:.2f} kN",
                 "C_V needs an analysis" if isinstance(m, GlulamBeamColumn) and m.volume() >= 2.0 else ""])
    if m.f_c is not None and m.E_05 is not None:
        rows.append(["P_r", f"{m.factored_compressive_resistances()[combo] / 1e3:.2f} kN",
                     f"L = {m.L / 1000:.2f} m, k = {m.k_x:g}"])
    if m.Q_r is not None or (m.L_b is not None and (m.f_cp is not None or m.f_cp_support is not None)):
        note = f"L_b = {m.L_b:g} mm"
        if m.f_cp_support is not None and m.bearing_governed_by()[combo] == "support":
            note += ", support governs"
        rows.append(["Q_r", f"{m.factored_bearing_resistances()[combo] / 1e3:.2f} kN", note])
    rows.append(["EI", f"{m.bending_stiffness() / 1e9:.0f} kN·m²", ""])
    return rows, K_D


# Rendering: tables in the style of the ym-sizer demo pages

INK, MUTED, RULE, HEAD, LINE = "#1d2422", "#5a6662", "#d5dbd8", "#eef1ef", "#e6eae8"
PASS, FAIL, ACCENT = "#1f6b3a", "#a12a1c", "#2f5d50"


def _mono() -> str:
    from reportlab.pdfbase.pdfmetrics import getRegisteredFontNames

    try:
        from ymprint.fonts import bundled_families, known_to_reportlab, register_family

        if not known_to_reportlab("DejaVuSansMono"):
            register_family("DejaVuSansMono", bundled_families()["DejaVuSansMono"])
        return "DejaVuSansMono"
    except Exception:
        return "Courier" if "DejaVuSansMono" not in getRegisteredFontNames() else "DejaVuSansMono"


def _table(title: str, header: list[str], rows: list[list], width: float, numeric=(), status=None):
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, Table, TableStyle

    font = _mono()
    bold = f"{font}-Bold" if font == "DejaVuSansMono" else "Courier-Bold"
    cell = ParagraphStyle("cell", fontName=font, fontSize=7.5, leading=9.5, textColor=colors.HexColor(INK))
    head = ParagraphStyle("head", parent=cell, fontName=bold)
    titled = ParagraphStyle("title", parent=head, fontSize=8, textColor=colors.HexColor(INK))
    num = ParagraphStyle("num", parent=cell, alignment=2)
    numhead = ParagraphStyle("numhead", parent=head, alignment=2)
    passed = ParagraphStyle("pass", parent=cell, fontName=bold, textColor=colors.HexColor(PASS))
    failed = ParagraphStyle("fail", parent=cell, fontName=bold, textColor=colors.HexColor(FAIL))
    data = [[Paragraph(title, titled)] + [""] * (len(header) - 1)]
    data.append([Paragraph(h, numhead if j in numeric else head) for j, h in enumerate(header)])
    for row in rows:
        line = []
        for j, v in enumerate(row):
            style = num if j in numeric else cell
            if status is not None and j == status:
                style = passed if v == "PASS" else failed
            line.append(Paragraph(str(v), style))
        data.append(line)
    t = Table(data, colWidths=_col_widths(header, rows, width, title), repeatRows=2, hAlign="LEFT")
    style = [
        ("SPAN", (0, 0), (-1, 0)),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(HEAD)),
        ("LINEBEFORE", (0, 0), (0, 0), 2.5, colors.HexColor(ACCENT)),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor(HEAD)),
        ("LINEBELOW", (0, 1), (-1, 1), 0.6, colors.HexColor(RULE)),
        ("LINEBELOW", (0, 2), (-1, -2), 0.4, colors.HexColor(LINE)),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor(RULE)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    t.setStyle(TableStyle(style))
    return t


def _col_widths(header, rows, width, title=""):
    """Each column as wide as its content, the table no wider than 'width', and wide enough for the title"""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    font = _mono()
    bold = f"{font}-Bold" if font == "DejaVuSansMono" else "Courier-Bold"
    natural = []
    for j, h in enumerate(header):
        longest = max([stringWidth(str(h), bold, 7.5)] + [stringWidth(str(r[j]), font, 7.5) for r in rows])
        natural.append(longest + 12)
    need = min(stringWidth(title, bold, 8) + 14, width)
    if sum(natural) < need:
        natural[-1] += need - sum(natural)
    total = sum(natural)
    if total <= width:
        return natural
    # Squeeze the widest column (usually the calculation or note)
    widest = max(range(len(natural)), key=natural.__getitem__)
    natural[widest] = max(40, natural[widest] - (total - width))
    return natural


def _paragraph(text: str, context: dict, style: str = "body"):
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph
    from ymprint.blocks import section

    try:
        sheet = context["styles"]["families"][section(context)["text_style"]]["rl"]
        base = sheet[style] if style in sheet else sheet["body"]
    except (KeyError, TypeError):
        base = ParagraphStyle("base", fontName="Helvetica", fontSize=9, leading=12)
    if style == "note":
        return Paragraph(text, ParagraphStyle("note", parent=base, fontSize=base.fontSize * 0.85,
                                              leading=base.leading * 0.85, textColor=colors.HexColor(MUTED)))
    return Paragraph(text, base)


def _factor_frame_rows(df) -> list[list]:
    return [[r["Factor"], f"{r['Value']:.3f}", r["Applied as"], r["Source"], r["Calculation"]]
            for _, r in df.iterrows()]


def render(built: Built, block, context: dict) -> list:
    from reportlab.platypus import KeepTogether, Spacer
    from ymprint.blocks import content_box

    width = content_box(context)["width"]
    m = built.member
    head = [_paragraph(f"<b>{block.title or built.description}</b>", context)]
    if block.title:
        head.append(_paragraph(built.description, context, "note"))
    head.append(Spacer(1, 4))
    if built.has_analysis:
        rows = check_rows(built)
        verdict = "passes" if all(r[-1] == "PASS" for r in rows) else "does not pass"
        head.append(_table(f"Checks: the member {verdict}",
                           ["Check", "Combo", "Demand", "Resistance", "DCR", "Limit", "Result"],
                           rows, width, numeric=(4, 5), status=6))
    else:
        rows, K_D = capacity_rows(built)
        head.append(_table(f"Capacities, K_D = {K_D:g} (no analysis given)", ["Resistance", "Value", "Notes"],
                           rows, width, numeric=(1,)))
    out = [KeepTogether(head)]
    for note in built.notes:
        out.append(Spacer(1, 2))
        out.append(_paragraph(note, context, "note"))
    if block.summary == "detailed":
        out.append(Spacer(1, 8))
        out.append(_table("Section and material", ["Property", "Value", "Source"],
                          [[f"b × d", f"{m.b:g} × {m.d:g} mm", "input"], ["L", f"{m.L:g} mm", "input"]]
                          + [list(r) for r in built.strengths], width))
        checks = [c for c in (shown_checks(m) if built.has_analysis else m.supported_checks())
                  if c in m.checks and c != "interaction"]
        if isinstance(m, GlulamBeamColumn) and any(m.factored_negative_moments().values()) and built.has_analysis:
            checks.insert(1, "negative_moment")
        for check in checks:
            try:
                df = m.factor_table(check)
            except ValueError:
                continue
            combo = next(iter(m.factors.get(check, {})), "")
            if built.has_analysis:
                dcrs = getattr(m, f"{check}_dcrs")()
                combo = beamz_results.governing_dcr(dcrs)[0]
            out.append(Spacer(1, 6))
            title = {"negative_moment": "Negative moment"}.get(check, CHECK_NAMES.get(check, check))
            out.append(KeepTogether(_table(
                f"{title} factors ({combo})", ["Factor", "Value", "Applied as", "Source", "Calculation"],
                _factor_frame_rows(df), width, numeric=(1,))))
        if built.has_analysis and "deflection" in m.supported_checks():
            df = m.deflection_table()
            out.append(Spacer(1, 6))
            out.append(KeepTogether(_table(
                "Deflection by span", list(df.columns),
                [[r["Combo"], r["Load"], r["Span"], "yes" if r["Cantilever"] else "no", f"{r['Length']:.0f}",
                  r["Limit"], f"{r['Allowed']:.1f}", f"{r['Deflection']:.1f}", f"{r['Ratio']:.3f}"]
                 for _, r in df.iterrows()], width, numeric=(4, 6, 7, 8))))
    out.append(Spacer(1, 10))
    return out


# The converters


def _converter(code: str, schema, build, choices):
    from ymprint.errors import BlockError

    def convert(block_key: str, block_value, context: dict) -> list:
        block = block_value if isinstance(block_value, schema) else schema.model_validate(block_value or {})
        try:
            built = build(block)
            return render(built, block, context)
        except (ValueError, NotImplementedError) as err:
            raise BlockError(block_key, f"Block {block_key!r}: {err}") from err

    convert.__name__ = f"{code[1:].lower()}_block"
    convert.__doc__ = __doc__
    convert.ym_schema = schema
    convert.ym_choices = choices
    return convert


wood_section_block = _converter("_WoodSection", WoodSectionBlock, build_wood_section, wood_section_choices)
wood_section_block.__doc__ = "A lumber, timber or EWP section as a beam or column, to CSA O86.\n\n" + __doc__
wood_joist_section_block = _converter("_WoodJoistSection", WoodJoistSectionBlock, build_joist, wood_joist_choices)
wood_joist_section_block.__doc__ = ("Lumber, EWP and I-joists at a set spacing (K_H from the spacing), to CSA "
                                    "O86. Point loads are refused.\n\n" + __doc__)
glulam_section_block = _converter("_GlulamSection", GlulamSectionBlock, build_glulam, glulam_choices)
glulam_section_block.__doc__ = ("Glulam as a beam, column, joist or panel (on the flat), to CSA O86.\n\n" + __doc__)
