# Material data

The source of truth for every material in ym-sizer: CSA O86 sawn lumber and glulam grades,
and design values for engineered wood products, extracted from the manufacturer PDFs in
`raw_materials/` by the scripts in `tools/` (`uv run python tools/extract_all.py`, after `uv sync --extra tools`).
The CSA O86 lumber and glulam grades have no PDF: their values are entered in `tools/write_csa_o86.py`.
Do not edit these files by hand: fix the script and regenerate.

> Verify values against the source document before use in design. Each file records
> its source document, edition and page.

## Files

| File | Contents | Basis |
| --- | --- | --- |
| `weyerhaeuser/scl_specified_strengths.yml` | TimberStrand LSL, Microllam LVL, Parallam PSL | CSA O86 specified strengths |
| `weyerhaeuser/tji_joists.yml` | TJI 110–560D, 9-1/2" to 24" | CSA O86 factored resistances |
| `roseburg/rigidlam_lvl_specified_strengths.yml` | RigidLam LVL 1.6E, 2.1E, 2.3E (per mill) | CSA O86 specified strengths |
| `roseburg/rfpi_joists.yml` | RFPI 20–90, 9-1/2" to 16" | CSA O86 factored resistances |
| `westfraser/lvl_specified_strengths.yml` | West Fraser LVL 2.0E, 1.9E, 1.8E | CSA O86 specified strengths |
| `csa_o86/glulam_specified_strengths.yml` | Glulam 24f-EX, 24f-E, 16c-E (manufacturer `CSA O86-14`); read by `create_glulam_beam_column()` | CSA O86 specified strengths, from ASET_Template, not yet checked against the O86-14 table |
| `csa_o86/system_factors.yml` | K_H for members at a set spacing, by product type; read by the joist blocks | CSA O86-19 Table 6.4.4 (lumber); the EWP and glulam values are placeholders to check |
| `csa_o86/lumber_specified_strengths.yml` | Sawn lumber D-L and S-P-F, SS and No. 1/No. 2, 38–89 mm thick (manufacturer `CSA O86-19`); read by `create_lumber_beam_column()` | CSA O86 specified strengths, carried over from the former `sizer/section_data`, not yet checked against the O86-19 table |
| `pinkwood/pki_joists.yml` | PKI 10–50, 9-1/2" to 24" | CSA O86 factored resistances |
| `nordic/ni_joists.yml` | NI-20 to NI-90, NI-80x, 9-1/2" to 24" | CSA O86 factored resistances |

## Format

Every quantity is stored as published (imperial) and converted to the units used by
`sizer/lumber_ewp.py`: N, mm, MPa (moments in N·mm, EI in N·mm², K in N). Lengths are
converted to whole mm, rounding halves up (3-1/2 in. = 89 mm, 12 in. = 305 mm, 2-1/2 in. = 64 mm).
CSA O86 values are published in MPa, so their `psi` leaves are null.

**Every file of a kind has exactly the same shape**, checked by `tools/check_shapes.py`
(run automatically by `extract_all.py`). Nothing is ever omitted: a value a manufacturer
does not publish keeps its keys with null leaves, e.g. `G: {psi: null, MPa: null, note: null}`,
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
| `orientation` | `beam` \| `column` \| null | null for sawn lumber, whose strengths apply either way |
| `widths_in` | list of numbers \| null | |
| `E`, `E_apparent`, `E_min`, `E_05`, `G` | `{psi, MPa, note}` | `E_05` is the 5th-percentile modulus CSA O86 gives for sawn lumber |
| `f_b`, `f_b_flat`, `f_b_neg`, `f_t`, `f_cp`, `f_cp_flat`, `f_c`, `f_v`, `f_v_flat` | `{psi, MPa, note}` | `f_b`, `f_cp`, `f_v` are edgewise (beam); `f_b_neg` is glulam negative-moment bending |
| `SG` | `{value, note}` | |
| `factors` | list of factor records (below) | the manufacturer's modification factors; empty for CSA O86 grades |
| `source_page` | int \| null | |

### Factor record (`grades[].factors[]`)

Read by `sizer/factors.py` and applied by `WoodBeamColumn(custom_factors=grade)`.

| Key | Shape | Notes |
| --- | --- | --- |
| `name` | string | the factor's symbol: `K_Zb` (edgewise depth), `K_Zb_flat` (flatwise thickness), `K_Zt` (tension length) |
| `strength` | string | the specified strength it modifies: `f_b`, `f_b_flat`, `f_t`, ... |
| `mode` | `replace` \| `multiply` | `replace`: used instead of the CSA O86 factor of the same name; `multiply`: multiplies the strength |
| `description` | string | |
| `cases` | list of `{when, formula}` | the first case whose `when` holds is used; the last has `when: null` |
| `constants` | list of `{name, value, published}` | `value` in N, mm, MPa; `published` as the source gives it, e.g. `12 in.` or `1/8` |
| `source` | string | document, page and note |
| `note` | string \| null | |

Formulas use the constants and the member variables `b`, `d`, `t` (= b), `L`, `L_u`,
`L_x`, `L_y`, `L_b`, `K_D`, `K_H`, `K_S`, `K_T`, with arithmetic, comparisons, `and`,
`or`, `not`, `min`, `max`, `sqrt` and `log10`. Example (Weyerhaeuser Parallam PSL 2.2E):

```yaml
factors:
- name: K_Zb
  strength: f_b
  mode: replace
  description: Depth factor for edgewise bending (f_b is for a 12 in. depth)
  cases:
  - when: null
    formula: (d_ref / d) ** exponent
  constants:
  - {name: d_ref, value: 305, published: 12 in.}
  - {name: exponent, value: 0.111, published: '0.111'}
  source: Weyerhaeuser TJ-9505, p. 4, note 3
  note: null
```

No upper limit is stated for this factor, so it applies at all depths (above 1.0 under
12 in.).
