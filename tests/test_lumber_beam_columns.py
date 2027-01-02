import dataclasses
import pathlib
from dataclasses import replace

import pytest
import yaml

from sizer.wood_beam_columns import (
    LumberBeamColumn,
    WoodBeamColumn,
    create_lumber_beam_column,
)

RESULTS = yaml.safe_load(
    (pathlib.Path(__file__).parent / "data" / "beamz_beam_column.yml").read_text(
        encoding="utf-8"
    )
)["kn"]

# (3) 38x140 S-P-F No. 1/2, nailed
POST = create_lumber_beam_column(
    "S-P-F", "No. 1/No. 2", 38, 140, 3000, RESULTS,
    n_plies=3, fastening="nailed", K_D=1.0, L_b=89,
)


def P_r(member):
    return member.factored_compressive_resistances()["ULS1"]


def test_strengths_are_looked_up():
    assert (POST.f_b, POST.f_v, POST.f_c, POST.f_cp) == (11.8, 1.5, 11.5, 5.3)
    assert (POST.E, POST.E_05) == (9500, 6500)
    assert (POST.b, POST.ply_width()) == (114, 38)
    with pytest.raises(ValueError, match="No lumber data"):
        create_lumber_beam_column("S-P-F", "No. 9", 38, 140, 3000, RESULTS)
    with pytest.raises(ValueError, match="89 mm"):
        create_lumber_beam_column("S-P-F", "SS", 140, 140, 3000, RESULTS)


def test_single_ply_matches_the_base_class():
    single = create_lumber_beam_column(
        "S-P-F", "SS", 89, 140, 3000, RESULTS, L_b=89, L_u=3000,
        sustained_cases=["D"], transient_cases=["L"], short_term_cases=["W"],
    )
    base_fields = {
        f.name: getattr(single, f.name) for f in dataclasses.fields(WoodBeamColumn) if f.init
    }
    base = WoodBeamColumn(**base_fields)
    for check, (combo, dcr) in base.governing_dcrs().items():
        assert single.governing_dcrs()[check] == (combo, pytest.approx(dcr))


def test_size_factors_are_of_one_ply():
    # K_Zb = K_Zv = 1.4 for 38x140, not 1.3 for 114x140
    assert POST.factored_moment_resistances()["ULS1"] == pytest.approx(
        0.9 * 11.8 * 1.4 * 114 * 140**2 / 6
    )
    assert POST.factored_shear_resistances()["ULS1"] == pytest.approx(
        0.9 * 1.5 * 1.4 * 2 / 3 * 114 * 140
    )


def test_builtup_compressive_resistance():
    # Hand calculated for a solid 114x140 buckling in the direction of 114:
    F_c, L = 11.5, 3000
    K_Zc = 6.3 * (114 * L) ** -0.13
    K_C = 1 / (1 + F_c * K_Zc * (L / 114) ** 3 / (35 * 6500))
    solid = 0.8 * F_c * 114 * 140 * K_Zc * K_C
    assert P_r(POST) == pytest.approx(0.60 * solid)
    assert P_r(replace(POST, fastening="bolted")) == pytest.approx(0.75 * solid)
    # Unfastened plies have C_c = 3000 / 38 = 79 > 50
    assert P_r(replace(POST, fastening=None)) == 0


def test_no_builtup_reduction_when_the_plies_are_braced():
    # Braced at 300 mm, the independent plies exceed 0.60 x solid
    # and buckling in the direction of d governs, without a reduction
    braced = replace(POST, L_y=300)
    assert P_r(braced) == pytest.approx(3 * P_r(replace(braced, b=38, n_plies=1)))


def test_overall_width_is_used_for_lateral_stability_only_if_fastened():
    beam = create_lumber_beam_column(
        "S-P-F", "No. 1/No. 2", 38, 286, 5000, RESULTS,
        n_plies=2, fastening="nailed", K_D=1.0, L_u=5000,
    )
    fastened = beam.factored_moment_resistances()["ULS1"]
    loose = replace(beam, fastening=None).factored_moment_resistances()["ULS1"]
    assert fastened == pytest.approx(0.9 * 11.8 * 76 * 286**2 / 6)  # d/b < 4: K_L = 1
    assert loose < fastened


def test_published_resistances_are_still_used():
    assert replace(POST, M_r=5e6).factored_moment_resistances()["ULS1"] == 5e6


@pytest.mark.parametrize("bad", [{"n_plies": 0}, {"n_plies": 2.5}, {"fastening": "glued"}])
def test_invalid_plies(bad):
    with pytest.raises(ValueError):
        replace(POST, **bad)


def test_lumber_is_never_ewp():
    assert LumberBeamColumn.__dataclass_fields__["ewp"].init is False
    assert POST.ewp is False


# Modification factors recorded by ym-sizer


def test_builtup_factors_are_recorded():
    moment = POST.factor_table("moment", combo="ULS1").set_index("Factor")["Value"]
    assert moment["K_Zb"] == 1.4  # one 38x140 ply
    POST.factored_compressive_resistances()
    compression = POST.factors["compression"]["ULS1"]
    assert compression["K_built_up"].value == 0.60
    assert compression["K_built_up"].origin == "CSA O86 cl. 6.5.5"
    braced = replace(POST, L_y=300)
    braced.factored_compressive_resistances()
    assert "K_built_up" not in braced.factors["compression"]["ULS1"]


def test_custom_factors_apply_to_builtup_members():
    wet = {"name": "K_X", "strength": "f_b", "mode": "multiply", "cases": [{"formula": "0.5"}]}
    member = replace(POST, custom_factors=[wet])
    assert member.factored_moment_resistances()["ULS1"] == pytest.approx(
        0.5 * POST.factored_moment_resistances()["ULS1"]
    )
    size = {"name": "K_Zb", "strength": "f_b", "mode": "replace", "cases": [{"formula": "1.0"}]}
    member = replace(POST, custom_factors=[size])
    assert member.factors == {}
    assert member.factored_moment_resistances()["ULS1"] == pytest.approx(
        POST.factored_moment_resistances()["ULS1"] / 1.4
    )
    assert member.factors["moment"]["ULS1"]["K_Zb"].replaced == 1.4


def test_lumber_strengths_come_from_the_data_file():
    # sizer/data/csa_o86/lumber_specified_strengths.yml: the values sizer/section_data held
    from sizer.wood_beam_columns import LUMBER_DATA, lumber_grades, lumber_strengths

    assert LUMBER_DATA.name == "lumber_specified_strengths.yml"
    assert {r["manufacturer"] for r in lumber_grades()} == {"CSA O86-19"}
    assert {(r["species"], r["grade"]) for r in lumber_grades()} == {
        ("D-L", "SS"), ("D-L", "No. 1/No. 2"), ("S-P-F", "SS"), ("S-P-F", "No. 1/No. 2"),
    }
    assert lumber_strengths("D-L", "SS") == {
        "f_b": 16.5, "f_v": 1.9, "f_c": 19.0, "f_cp": 7.0, "E": 12500, "E_05": 8500,
    }
