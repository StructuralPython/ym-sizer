import pathlib
import shutil
import subprocess
import sys

import beamz9000 as bz
import pytest

from sizer import blocks
from sizer.blocks import (
    GlulamSectionBlock,
    WoodJoistSectionBlock,
    WoodSectionBlock,
    build_glulam,
    build_joist,
    build_wood_section,
    capacity_rows,
    check_rows,
)


def analyse(loads, spans=("4.8 m",), supports=("pin", "roller"), combos=None):
    beam = bz.parse_beam({
        "spans": list(spans), "supports": list(supports), "ei": "1000 kN*m**2", "loads": loads,
        "load_combos": {
            "forces": combos or {"1.4D": {"D": 1.4}, "1.25D+1.5L": {"D": 1.25, "L": 1.5}},
            "deflections": {"D+L": {"D": 1.0, "L": 1.0}, "L only": {"L": 1.0}},
        },
        "results": ["forces", "deflections", "reactions", "arrays"],
    })
    return beam.analyze()


FLOOR = analyse([{"dist": {"w": "0.6 kN/m", "case": "D"}}, {"dist": {"w": "0.76 kN/m", "case": "L"}}])
SPF = dict(product="Lumber", manufacturer="CSA O86-19", material="S-P-F", grade="No. 1/No. 2")


# Choices


def test_choices_narrow_in_order():
    first = blocks.wood_section_choices({})
    assert first["product"] == ["Lumber", "Timber", "EWP"]
    assert first["manufacturer"]["note"] == "Pick the product first"
    ewp = blocks.wood_section_choices({"product": "EWP"})
    assert ewp["manufacturer"] == ["Roseburg", "West Fraser", "Weyerhaeuser"]
    psl = blocks.wood_section_choices({"product": "EWP", "manufacturer": "Weyerhaeuser", "material": "PSL"})
    assert psl["grade"] == ["1.8E", "2.2E"]
    assert psl["width"]["note"] == "Pick the grade first"
    picked = blocks.wood_section_choices(
        {"product": "EWP", "manufacturer": "Weyerhaeuser", "material": "PSL", "grade": "2.2E"})
    assert picked["width"] == [89, 133, 178]
    assert "S-P-F No. 1/No. 2" in picked["support"]


def test_timber_has_no_grades_yet():
    assert blocks.wood_section_choices({"product": "Timber"})["manufacturer"]["note"].startswith("There are none")


def test_joist_choices_offer_i_joist_depths_and_spacings():
    tji = blocks.wood_joist_choices(
        {"product": "I-joist", "manufacturer": "Weyerhaeuser", "material": "TJI", "grade": "TJI 210"})
    assert tji["depth"] == [241, 302, 356, 406]
    assert [c["value"] for c in tji["spacing"]] == [300, 400, 488, 600]


def test_glulam_choices():
    choices = blocks.glulam_choices({"manufacturer": "CSA O86-14", "material": "D.Fir-L"})
    assert set(choices["grade"]) == {"24f-EX", "24f-E", "16c-E"}


# Members


def test_capacities_without_an_analysis_use_K_D_of_1():
    built = build_wood_section(WoodSectionBlock(**SPF, width=38, depth=235, plies=2, length="3.6 m", bearing_length=89))
    rows, K_D = capacity_rows(built)
    assert K_D == 1.0
    values = {r[0]: r[1] for r in rows}
    # 2-ply 38 x 235: phi F_b S K_Zb = 0.9 * 11.8 * (76 * 235^2 / 6) * 1.1
    assert values["M_r"] == f"{0.9 * 11.8 * 76 * 235**2 / 6 * 1.1 / 1e6:.2f} kN·m"
    assert "P_r" not in values  # a beam


def test_wood_section_checks_a_psl_header_on_a_plate():
    header = analyse([{"dist": {"w": "3.0 kN/m", "case": "D"}}, {"dist": {"w": "7.2 kN/m", "case": "L"}}])
    built = build_wood_section(WoodSectionBlock(
        product="EWP", manufacturer="Weyerhaeuser", material="PSL", grade="2.2E", width=89, depth=356,
        analysis=header, sustained_cases=["D"], transient_cases=["L"], bearing_length=89,
        support="S-P-F No. 1/No. 2", live_deflection_combos=["L only"], total_deflection_combos=["D+L"],
    ))
    rows = {r[0]: r for r in check_rows(built)}
    assert set(rows) == {"Bending", "Shear", "Bearing", "Deflection"}  # no axial load
    assert rows["Bearing"][3].endswith("(support)")
    assert built.member.L == 4800


def test_joists_get_K_H_from_the_spacing():
    close = build_joist(WoodJoistSectionBlock(**SPF, width=38, depth=235, spacing=400, analysis=FLOOR,
                                              sustained_cases=["D"], transient_cases=["L"]))
    wide = build_joist(WoodJoistSectionBlock(**SPF, width=38, depth=235, spacing=800, analysis=FLOOR,
                                             sustained_cases=["D"], transient_cases=["L"]))
    assert (close.member.K_H, wide.member.K_H) == (1.1, 1.0)


def test_joists_refuse_point_loads():
    loaded = analyse([{"dist": {"w": "0.6 kN/m", "case": "D"}}, {"point": {"p": "4 kN", "loc": "2.4 m", "case": "L"}}])
    with pytest.raises(ValueError, match="point \\(transfer\\) loads"):
        build_joist(WoodJoistSectionBlock(**SPF, width=38, depth=235, spacing=400, analysis=loaded,
                                          sustained_cases=["D"], transient_cases=["L"]))


def test_i_joists_use_the_published_resistances():
    built = build_joist(WoodJoistSectionBlock(
        product="I-joist", manufacturer="Weyerhaeuser", material="TJI", grade="TJI 210", depth=302,
        spacing=400, length="4.8 m"))
    values = {r[0]: r[1] for r in capacity_rows(built)[0]}
    assert built.member.M_r is not None and built.member.K_H == 1.0
    assert values["M_r"] == f"{built.member.M_r / 1e6:.2f} kN·m"


def test_glulam_panel_uses_f_b_neg_of_the_non_x_grade():
    panel = build_glulam(GlulamSectionBlock(manufacturer="CSA O86-14", material="D.Fir-L", grade="24f-EX",
                                            use="panel", width=130, depth=608, length="4.2 m"))
    assert (panel.member.f_b, panel.member.b, panel.member.d) == (23.0, 608, 130)
    assert panel.member.use_Cv is False


def test_glulam_beam_uses_C_V_from_the_analysis():
    roof = analyse([{"dist": {"w": "3.5 kN/m", "case": "D"}}, {"dist": {"w": "8 kN/m", "case": "L"}}],
                   spans=("9 m", "9 m", "2.4 m"), supports=("pin", "roller", "roller", "free"))
    built = build_glulam(GlulamSectionBlock(manufacturer="CSA O86-14", material="D.Fir-L", grade="24f-EX",
                                            width=175, depth=760, analysis=roof, sustained_cases=["D"],
                                            transient_cases=["L"], bearing_length=200))
    shear = {r[0]: r for r in check_rows(built)}["Shear"]
    assert shear[2].startswith("W_f")


def test_missing_picks_are_named():
    with pytest.raises(ValueError, match="Pick the grade, width, depth"):
        build_wood_section(WoodSectionBlock(product="Lumber", manufacturer="CSA O86-19", material="S-P-F"))


# A whole document


@pytest.mark.skipif(shutil.which("ym", path=str(pathlib.Path(sys.executable).parent)) is None,
                    reason="ymprint's ym command isn't installed")
def test_blocks_render_in_a_document(tmp_path):
    doc = tmp_path / "doc.yml"
    doc.write_text("""
Floor:
  - _beam_floor:
      beam:
        spans: [4.8 m]
        supports: [pin, roller]
        loads:
          - dist: {w: 0.6 kN/m, case: D}
          - dist: {w: 0.76 kN/m, case: L}
        load_combos:
          forces: {1.25D+1.5L: {D: 1.25, L: 1.5}}
        results: [forces, reactions, arrays]
  - _WoodJoistSection_j1:
      product: Lumber
      manufacturer: CSA O86-19
      material: S-P-F
      grade: No. 1/No. 2
      width: 38
      depth: 286
      spacing: 400
      analysis: $floor
      sustained_cases: [D]
      transient_cases: [L]
      summary: detailed
  - _GlulamSection_c1:
      manufacturer: CSA O86-14
      material: D.Fir-L
      grade: 16c-E
      use: column
      width: 175
      depth: 190
      length: 3.6 m
""", encoding="utf-8")
    ym = pathlib.Path(sys.executable).parent / "ym"
    result = subprocess.run([str(ym), "convert", str(doc)], capture_output=True, text=True, cwd=tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "doc.pdf").exists()


def test_tables_fit_their_content():
    """A table is as wide as its columns need, not the frame, but fits its title"""
    widths = blocks._col_widths(["Check", "DCR"], [["Bending", "0.5"]], 450)
    assert sum(widths) < 150
    titled = blocks._col_widths(["A", "B"], [["1", "2"]], 450, "A much longer title over a narrow table")
    assert sum(titled) > sum(blocks._col_widths(["A", "B"], [["1", "2"]], 450))
    assert sum(blocks._col_widths(["Source"], [["x" * 400]], 450)) <= 450


def test_fastening_is_always_a_list():
    """Fastening is a drop-down on every card: the fastenings for lumber, else a note"""
    assert blocks.wood_section_choices({"product": "Lumber"})["fastening"] == blocks.FASTENINGS
    ewp = blocks.wood_section_choices({"product": "EWP"})["fastening"]
    assert ewp["choices"] == [] and "lumber" in ewp["note"]
