# ym-sizer

Lumber and engineered wood product (EWP) member design summaries, written as
[ymprint](https://github.com/StructuralPython/ymprint) documents and backed by
Python resistance calculations to CSA O86.

> **Work in progress.** The values in the documents and partials are
> placeholders, and the calculations are not yet connected to the tables.
> Verify all results independently before using them in design.

## Contents

| Path | Description |
| --- | --- |
| `ym-sizer.ymprint.yml` | Project config: named partials and the documents to build |
| `summary.yml` | Member summary document |
| `partials/design_summary.yml` | Combines the three partials below |
| `partials/forces_table.yml` | Demand, capacity, DCR and critical combo for shear, moment, axial and interaction |
| `partials/deflection_table.yml` | Live, dead and total load deflections |
| `partials/k_values.yml` | Specified strengths and modification factors |
| `sizer/lumber_ewp.py` | CSA O86 resistances for lumber and EWP: moment, shear, bearing, compression, combined bending and axial, and K_D |
| `sizer/wood_beam_columns.py` | `WoodBeamColumn`: demands, resistances and DCRs per load combination from beamz9000 results, with every modification factor recorded. Subclasses `LumberBeamColumn` (single or built-up sawn lumber) and `GlulamBeamColumn` (C_V shear, positive and negative moment), with `create_lumber_beam_column()` and `create_glulam_beam_column()` to look up O86 strengths |
| `sizer/glulam.py` | CSA O86 glulam resistances: shear with C_V and moment with K_Zbg |
| `sizer/data/` | The material data, as YAML: the source of truth for every material in the package (CSA O86 lumber and glulam grades, manufacturer EWP grades and I-joists). See `sizer/data/README.md` |
| `sizer/factors.py` | Custom (manufacturer or situation-specific) modification factors stored as data, with a safe formula evaluator |
| `sizer/beamz_results.py` | Reads factored demands and K_D out of beamz9000 results (the `_beam` block's variable or `beam.analyze()`) |
| `sizer/section_calcs.py` | Rectangular section properties and the Euler buckling load |
| `tests/report.yml` | Document that exercises the partials |
| `tests/test_*.py` | Tests of the `sizer` calculations; `tests/data/` holds their beamz9000 results |
| `sizer/data/` | EWP reference data (specified strengths, I-joist properties) as YAML; see `sizer/data/README.md` |
| `tools/` | Scripts that extract `sizer/data/` from the manufacturer PDFs in `raw_materials/` (`uv sync --extra tools`) |
| `pyproject.toml`, `uv.lock` | The uv project: dependencies and the `test` and `tools` extras |

## Usage

ym-sizer is a uv project (Python 3.14+). Its dependencies (ymprint, forallpeople and
pandas) are in `pyproject.toml`; the `test` and `tools` extras add what the tests and the
data extraction scripts need.

```bash
uv sync --extra test
```

Render one document, or build the whole project:

```bash
uv run ym convert tests/report.yml
uv run ym build
```

Run the calculation tests:

```bash
uv run pytest tests
```

## Passing the checks

`passes()` runs every check that the member's attributes support (moment and shear
always; compression and interaction when the results include axial forces and `f_c`,
`E_05` and `E` are given; bearing when `Q_r`, or `L_b` and `f_cp` or `f_cp_support`, are given) and returns
True if all of them pass. Each check has a tolerance, so that a DCR up to 1 + tolerance
passes:

```python
member = WoodBeamColumn(..., mr_tol=0.05)   # M_f / M_r = 1.035 passes
member.passes()                              # True or False
member.check_results()                       # {"moment": {"combo", "dcr", "tolerance", "passes"}, ...}
```

The tolerances are `mr_tol`, `vr_tol`, `pr_tol`, `qr_tol`, `interaction_tol` and
`deflection_tol`, all 0.0 by default. A negative tolerance tightens a check, for margin
early in design: `mr_tol=-0.1` requires M_f / M_r <= 0.90.

### Deflection

Name the deflection combinations for live and total load and deflection becomes one of
the checks. Each span is held to L/360 (live) and L/240 (total), and a cantilever to 2L/n:

```python
member = WoodBeamColumn(
    ...,
    live_deflection_combos=["S"],      # deflection combinations (or cases) in the results
    total_deflection_combos=["D+S"],
    live_deflection_limit=360,         # the defaults
    total_deflection_limit=240,
)
member.deflection_table()   # every span and combination: length, limit, allowed, deflection, ratio
member.deflection_dcrs()    # the critical span's ratio, per combination
```

The deflections from beamz9000 are scaled by the analysis EI over the member's EI, so a
beam analysed once, with any EI, can check every trial section. Analyse with pycba (the
default), put `deflections` (and `arrays`, for more than one span) in the beam's
`results`, and keep the model in the results. Shear deformation (`g` and `a` on the
beam) is refused, because it doesn't scale with EI.

### Bearing on the supporting material

A bearing crushes the member and whatever it sits on. Give the supporting material's
`f_cp` and both are checked, and the lesser Q_r governs. For example, a PSL beam
(f_cp = 7.83 MPa) on an S-P-F No. 1/No. 2 top plate (5.3 MPa):

```python
member = WoodBeamColumn(..., f_cp=7.83, L_b=89, f_cp_support=5.3)
member.bearing_dcrs()          # Q_f / Q_r, with the plate's Q_r
member.bearing_governed_by()   # {"ULS1": "support", ...}
member.factor_table("bearing") # includes the f_cp used, and whose it is
```

Without `f_cp_support`, only the member's `f_cp` (or published `Q_r`) is used. The
support's Q_r uses the member's `b`, `L_b`, K_D, `K_S` and `K_T`, and none of the member's
custom factors, which are for the member's own material.

## ymprint blocks

Three blocks size members in ymprint documents and YmStudio, from the materials in
`sizer/data`. Install ym-sizer with the `blocks` extra next to ymprint; the blocks are found
through the `ymprint.blocks` entry point.

| Block | For |
| --- | --- |
| `_WoodSection` | lumber, timber and EWP rectangular sections, as beams or columns |
| `_WoodJoistSection` | lumber, EWP and I-joists at a set spacing; K_H comes from the spacing (`sizer/data/csa_o86/system_factors.yml`), and an analysis with point loads is refused |
| `_GlulamSection` | glulam as a beam, column, joist, or panel on the flat (f_b = f_b_neg of the non-X grade) |

Pick `product`, `manufacturer`, `material` and `grade` in that order (YmStudio's lists
narrow as you go), then the size and options. With `analysis: $b1` (a `_beam` block's
variable) the block checks the member; without it, it gives the capacities with K_D = 1.0.
`summary: quick` gives one table; `summary: detailed` adds the strengths and every factor.

```yaml
Header H1:
  - _WoodSection_h1:
      product: EWP
      manufacturer: Weyerhaeuser
      material: PSL
      grade: 2.2E
      width: 89
      depth: 356
      analysis: $header
      sustained_cases: [D]
      transient_cases: [S]
      bearing_length: 89
      support: S-P-F No. 1/No. 2
      summary: detailed
```

`_help: _WoodSection` lists every field.

## Custom modification factors

A grade in a specified-strength data file carries a `factors` list: the manufacturer's
factors, such as the depth factor on f_b, with their formulas as text (see
`sizer/data/README.md`). Give the grade to `WoodBeamColumn` and they are applied:

The data files are installed with the package, in `sizer.DATA_DIR`:

```python
import yaml
from sizer import DATA_DIR

grades = yaml.safe_load((DATA_DIR / "weyerhaeuser" / "scl_specified_strengths.yml").read_text())["grades"]
grade = next(g for g in grades if g["product"] == "Parallam PSL")

member = WoodBeamColumn(..., ewp=True, custom_factors=grade)
member.factored_moment_resistances()     # uses the grade's K_Zb in place of O86's
member.factors["moment"]["ULS2"]["K_Zb"] # FactorRecord: value, origin, formula, substituted, ...
member.factor_table("moment")            # pandas DataFrame, for the governing combination
```

In a document, show the table with `_table: {data: $table}`.

A factor can also be written by hand for a loading situation:

```python
custom_factors=[{
    "name": "K_X", "strength": "f_v", "mode": "multiply",
    "cases": [{"when": "K_D > 1.0", "formula": "0.9"}, {"formula": "1.0"}],
    "source": "Project criteria, section 4",
}]
```

`replace` factors take the place of the O86 factor of the same name (K_Zb or K_L in
bending, K_Zv in shear, K_Zc in compression, K_B or K_Zcp in bearing; for glulam, K_Zbg
or K_L in bending, and only `multiply` in shear); `multiply`
factors multiply the specified strength, as K_D, K_H, K_S and K_T do. Formulas may use
the constants and the member's b, d, t (= b), L, L_u, L_x, L_y, L_b, K_D, K_H, K_S
and K_T, in N, mm and MPa. Lengths in the data files are whole mm (3-1/2 in. = 89 mm).

## Including partials

Include a partial in a document and set its parameters:

```yaml
Beam B1:
  - _include:
      path: deflection_table
      with:
        live_abs_delta: 8
        live_ratio: 450
```

## License

[MIT](LICENSE)
