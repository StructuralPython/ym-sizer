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
| `py/lumber_ewp.py` | Moment, shear and perpendicular-to-grain bearing resistances |
| `tests/report.yml` | Document that exercises the partials |
| `data/` | EWP reference data (specified strengths, I-joist properties) as JSON; see `data/README.md` |
| `tools/` | Scripts that extract `data/` from the manufacturer PDFs in `raw_materials/` |

## Usage

Install ymprint (requires Python 3.14+):

```bash
uv tool install ymprint
```

Render one document, or build the whole project:

```bash
ym convert tests/report.yml
ym build
```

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
