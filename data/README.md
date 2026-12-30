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
| `apa/pri_400_residential_joists.json` | APA PRI-20 to PRI-90 | **US ASD (NDS), not CSA O86** |
| `apa/pri_405_commercial_joists.json` | APA C1–C3, 11-7/8" to 30" | **US ASD (NDS), not CSA O86** |

## Format

Every quantity is stored as published (imperial) and converted to the units used by
`sizer/lumber_ewp.py`: N, mm, MPa (moments in N·mm, EI in N·mm², K in N).

- **Specified strength files** have a `grades` list. Keys: `E`, `G`, `f_b`, `f_t`,
  `f_cp`, `f_c`, `f_v`, `SG`, and `f_b_size_factor` (`f_b * (d_ref / d) ** exponent`).
  Values a manufacturer does not publish are `null`. Some products add keys such as
  `E_apparent`, `E_min`, `f_b_flat`, `f_v_flat`, `f_cp_flat`.
- **I-joist files** have a `joists` list. Keys: `series`, `depth`, `flange_width`,
  `weight`, `EI`, `M_r`, `V_r`, `shear_deflection_K`, and `reactions` keyed by bearing
  type and length (e.g. `end_1.75in`, `intermediate_3.5in`), each with
  `no_web_stiffeners` / `with_web_stiffeners` (`null` = N.A.).
- **APA files** use `M_allow`, `V_allow`, `reactions_allow` and `VLC_allow` because they
  are allowable (ASD) values, not factored resistances.

Shear deflection for all I-joists: `delta = 5 w l^4 / (384 EI) + w l^2 / K`
(simple span, uniform load). For TJI joists `K` is derived from Weyerhaeuser's
published coefficient; see the file notes.
