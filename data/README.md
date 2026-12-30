# EWP reference data

Design values for engineered wood products, extracted from the manufacturer PDFs in
`raw_materials/` by the scripts in `tools/` (`python tools/extract_all.py`). Do not
edit these files by hand: fix the extraction script and regenerate.

> Verify values against the source document before use in design. Each file records
> its source document, edition and page.

## Files

| File | Contents | Basis |
| --- | --- | --- |
| `weyerhaeuser/scl_specified_strengths.json` | TimberStrand LSL, Microllam LVL, Parallam PSL | CSA O86 specified strengths |
| `weyerhaeuser/tji_joists.json` | TJI 110–560D, 9-1/2" to 24" | CSA O86 factored resistances |
| `roseburg/rigidlam_lvl_specified_strengths.json` | RigidLam LVL 1.6E, 2.1E, 2.3E (per mill) | CSA O86 specified strengths |
| `roseburg/rfpi_joists.json` | RFPI 20–90, 9-1/2" to 16" | CSA O86 factored resistances |
| `westfraser/lvl_specified_strengths.json` | West Fraser LVL 2.0E, 1.9E, 1.8E | CSA O86 specified strengths |
| `pinkwood/pki_joists.json` | PKI 10–50, 9-1/2" to 24" | CSA O86 factored resistances |
| `nordic/ni_joists.json` | NI-20 to NI-90, NI-80x, 9-1/2" to 24" | CSA O86 factored resistances |

## Format

Every quantity is stored as published (imperial) and converted to the units used by
`sizer/lumber_ewp.py`: N, mm, MPa (moments in N·mm, EI in N·mm², K in N).

**Every file of a kind has exactly the same shape**, checked by `tools/check_shapes.py`
(run automatically by `extract_all.py`). Nothing is ever omitted: a value a manufacturer
does not publish keeps its keys with null leaves, e.g. `"G": {"psi": null, "MPa": null, "note": null}`,
so a path such as `G.MPa` always resolves.

All files: `{source, basis, notes, <records>}` where `source` is
`{document, doc_id, edition, file, pages[], table, evaluation, cross_checked_against}`.

### I-joist record (`joists[]`)

| Key | Shape | Notes |
| --- | --- | --- |
| `manufacturer`, `product`, `series` | string | |
| `application` | string \| null | e.g. Nordic `residential` / `light commercial` |
| `depth`, `flange_width`, `flange_thickness` | `{in, mm}` | |
| `flange_material`, `web` | string \| null | |
| `weight` | `{plf, kg_per_m}` | |
| `EI` | `{lb_in2, N_mm2}` | |
| `M_r` | `{ft_lbs, N_mm}` | factored |
| `V_r` | `{lbs, N}` | factored |
| `VLC` | `{plf, N_per_mm}` | factored vertical (bearing) load capacity |
| `shear_deflection_K` | `{lbs, N, derived}` | `derived: true` = not published (TJI) |
| `shear_deflection_coefficient` | number \| null | Weyerhaeuser's published C |
| `web_stiffeners_required` | bool \| null | |
| `reactions` | list of `{type, bearing_length{in, mm}, web_stiffeners, resistance{lbs, N}}` | `type` is `end` or `intermediate`; `resistance` null leaves = N.A.; empty list if none published |
| `source_page` | int | |

Deflection: `delta = 5 w l^4 / (384 EI) + w l^2 / K` (simple span, uniform load).

### Specified-strength record (`grades[]`)

| Key | Shape | Notes |
| --- | --- | --- |
| `manufacturer`, `product`, `material`, `grade` | string | |
| `stress_class`, `mill`, `species` | string \| null | |
| `orientation` | `beam` \| `column` | |
| `widths_in` | list of numbers \| null | |
| `E`, `E_apparent`, `E_min`, `G` | `{psi, MPa, note}` | |
| `f_b`, `f_b_flat`, `f_t`, `f_cp`, `f_cp_flat`, `f_c`, `f_v`, `f_v_flat` | `{psi, MPa, note}` | `f_b`, `f_cp`, `f_v` are edgewise (beam) |
| `SG` | `{value, note}` | |
| `f_b_size_factor` | `{formula, d_ref_in, d_ref_mm, exponent, exponent_published, d_less_than_3.5in_factor}` | |
| `f_b_flat_size_factor` | `{formula, t_ref_in, t_ref_mm, exponent, exponent_published}` | |
| `f_t_length_factor` | `{formula, L_ref_ft, L_ref_mm, exponent, exponent_published, L_less_than_4ft_factor}` | |
| `source_page` | int | |
