import copy
import dataclasses
import math
import pathlib
from dataclasses import dataclass, replace

import pytest
import yaml

from sizer import beamz_results, lumber_ewp
from sizer.wood_beam_columns import WoodBeamColumn

# beamz9000's results (the `_beam` block's variable) for a 3 m pin-roller member:
#   1.5 kN/m (W) + axial compression of 20 kN (D) and 10 kN (L)
#   ULS1: 1.4D, ULS2: 1.25D + 1.5L + 0.4W, ULS3: 0.9D + 1.4W
# Made by data/make_beamz_beam_column.py.
DATA = pathlib.Path(__file__).parent / "data"
RESULTS = yaml.safe_load((DATA / "beamz_beam_column.yml").read_text(encoding="utf-8"))

# 140x140 S-P-F No. 1/2
WBC = WoodBeamColumn(
    analysis_results=RESULTS["kn"],
    L=3000,
    b=140,
    d=140,
    f_b=11.8,
    f_v=1.5,
    f_c=11.5,
    f_cp=5.3,
    E=9500,
    E_05=6500,
    L_b=89,
    K_D=1.0,
)

# K_D calculated from the results
CALC = replace(
    WBC, K_D=None, sustained_cases=["D"], transient_cases=["L"], short_term_cases=["W"]
)


def test_demands_keep_tension_positive():
    assert WBC.factored_compressions() == pytest.approx(
        {"ULS1": -28e3, "ULS2": -40e3, "ULS3": -18e3}
    )
    assert WBC.factored_tensions() == {"ULS1": 0, "ULS2": 0, "ULS3": 0}
    # wL^2/8 with w = 1.4 * 1.5 kN/m
    assert WBC.factored_moments()["ULS3"] == pytest.approx(2.3625e6, rel=1e-4)
    assert WBC.factored_shears()["ULS3"] == pytest.approx(3150)
    assert WBC.factored_bearings()["ULS3"] == pytest.approx(3150)


def test_demands_do_not_depend_on_result_units():
    kip = replace(WBC, analysis_results=RESULTS["kip"])
    assert kip.factored_moments() == pytest.approx(WBC.factored_moments(), rel=1e-4)
    assert kip.interaction_dcrs() == pytest.approx(WBC.interaction_dcrs(), rel=1e-4)


def test_resistances():
    # Hand calculated. K_Zb = K_Zv = 1.3 for 140x140
    assert WBC.factored_moment_resistances()["ULS2"] == pytest.approx(
        0.9 * 11.8 * 1.3 * 140**3 / 6
    )
    assert WBC.factored_shear_resistances()["ULS2"] == pytest.approx(
        0.9 * 1.5 * 1.3 * 2 / 3 * 140**2
    )
    assert WBC.factored_bearing_resistances()["ULS2"] == pytest.approx(0.8 * 5.3 * 140 * 89)
    # C_c = 21.43, K_Zc = 1.1705, K_C = 0.6321
    assert WBC.factored_compressive_resistances()["ULS2"] == pytest.approx(133.4e3, rel=1e-3)
    # pi^2 * 6500 * 32.013e6 / 3000^2
    assert WBC.critical_buckling_load() == pytest.approx(228.2e3, rel=1e-3)


def test_phi_v_is_applied():
    assert replace(WBC, phi_v=0.45).factored_shear_resistances()["ULS2"] == pytest.approx(
        WBC.factored_shear_resistances()["ULS2"] / 2
    )


def test_system_factor_does_not_apply_to_bearing():
    system = replace(WBC, K_H=1.1)
    assert system.factored_bearing_resistances()["ULS2"] == WBC.factored_bearing_resistances()["ULS2"]
    assert system.factored_moment_resistances()["ULS2"] > WBC.factored_moment_resistances()["ULS2"]


def test_weak_axis_governs_unless_braced():
    stud = replace(WBC, b=38)
    assert stud.factored_compressive_resistances()["ULS2"] == 0  # C_c = 79 > 50
    assert stud.compression_dcrs()["ULS1"] == math.inf
    braced = replace(stud, L_y=600)
    assert braced.factored_compressive_resistances()["ULS2"] > 0


def test_interaction_is_per_combination():
    dcrs = WBC.interaction_dcrs()
    P_r = WBC.factored_compressive_resistances()["ULS2"]
    M_r = WBC.factored_moment_resistances()["ULS2"]
    P_E = WBC.critical_buckling_load()
    assert dcrs["ULS1"] == pytest.approx((28e3 / P_r) ** 2)
    assert dcrs["ULS3"] == pytest.approx(
        (18e3 / P_r) ** 2 + 2.3625e6 / M_r / (1 - 18e3 / P_E), rel=1e-4
    )
    assert WBC.governing_dcrs()["interaction"] == ("ULS3", dcrs["ULS3"])
    assert WBC.governing_dcrs()["compression"][0] == "ULS2"


def test_combos_selects_combinations():
    assert list(replace(WBC, combos=["ULS1"]).interaction_dcrs()) == ["ULS1"]
    with pytest.raises(ValueError, match="ULS9"):
        replace(WBC, combos=["ULS9"]).moment_dcrs()


def test_calc_KD():
    assert lumber_ewp.calc_KD(1, 1) == 1.0
    assert lumber_ewp.calc_KD(2, 1) == pytest.approx(0.8495, abs=1e-4)
    assert lumber_ewp.calc_KD(100, 1) == 0.65
    assert lumber_ewp.calc_KD(1, 0) == 0.65
    assert lumber_ewp.calc_KD(100, 1, short_term=True) == 1.15
    assert lumber_ewp.calc_PS([10, 4]) == 12
    assert lumber_ewp.calc_PS([]) == 0


@pytest.mark.parametrize("units", ["kn", "kip"])
def test_KD_from_reactions(units):
    # ULS1: D only. ULS2 and ULS3 include W.
    member = replace(CALC, analysis_results=RESULTS[units])
    assert member.load_duration_factors() == {"ULS1": 0.65, "ULS2": 1.15, "ULS3": 1.15}
    ratios = [
        member.factored_moment_resistances()[k] / WBC.factored_moment_resistances()[k]
        for k in ("ULS1", "ULS2", "ULS3")
    ]
    assert ratios == pytest.approx([0.65, 1.15, 1.15])


def test_KD_from_the_ratio_of_sustained_to_transient_load():
    # With W's reactions removed, ULS2 has D = 20 kN and L = 10 kN along the member
    results = copy.deepcopy(RESULTS["kn"])
    for support in results["reactions"]["by_node"]:
        support["W"] = {"Fy": 0.0, "Mz": 0.0, "Fx": 0.0}
    member = replace(CALC, analysis_results=results)
    assert member.load_duration_factors()["ULS2"] == pytest.approx(1 - 0.5 * math.log10(2))
    # The worse of the two directions governs
    results["reactions"]["by_node"][0]["D"]["Fy"] = 30.0
    results["reactions"]["by_node"][0]["L"]["Fy"] = 10.0
    assert member.load_duration_factors()["ULS2"] == pytest.approx(1 - 0.5 * math.log10(3))


def test_load_cases_must_match_the_results():
    with pytest.raises(ValueError, match=r"\['S'\] are not in"):
        replace(CALC, transient_cases=["L", "S"]).load_duration_factors()
    with pytest.raises(ValueError, match=r"\['W'\] in 'ULS2' must be in"):
        replace(CALC, short_term_cases=[]).load_duration_factors()
    with pytest.raises(ValueError, match="only be classified once"):
        replace(CALC, transient_cases=["L", "D"]).load_duration_factors()
    no_model = {k: v for k, v in RESULTS["kn"].items() if k != "model"}
    with pytest.raises(ValueError, match="'model'"):
        replace(CALC, analysis_results=no_model).load_duration_factors()


def test_combo_cases_from_a_live_model():
    class Combo:
        factors = {"D": 1.25, "L": 1.5, "W": 0.0}

    class Model:
        load_combos = {"ULS2": Combo()}

    results = {**RESULTS["kn"], "model": Model()}
    assert beamz_results.combo_cases(results, "ULS2") == ["D", "L"]
    assert beamz_results.combo_cases(results, "D") == ["D"]


def test_interaction_without_axial_load_is_the_moment_ratio():
    # P_r = 0 (past the slenderness limit) does not matter when there is no axial load
    assert lumber_ewp.calc_axial_bending_interaction(0, 0, 3, 5, 10) == pytest.approx(0.6)
    assert lumber_ewp.calc_axial_bending_interaction(0, 20, 3, 5, 10) == pytest.approx(0.6)
    assert lumber_ewp.calc_axial_bending_interaction(1, 0, 3, 5, 10) == math.inf
    assert lumber_ewp.calc_axial_bending_interaction(0, 20, 3, 0, 10) == math.inf


def test_interaction_at_or_over_euler_load():
    assert lumber_ewp.calc_axial_bending_interaction(10, 20, 1, 5, 10) == math.inf


def test_EI():
    assert WBC.bending_stiffness() == pytest.approx(9500 * 140**4 / 12)
    assert replace(WBC, b=70).bending_stiffness() == WBC.bending_stiffness() / 2
    stiffer = replace(WBC, EI=2 * WBC.bending_stiffness())
    assert stiffer.critical_buckling_load() == pytest.approx(
        2 * WBC.critical_buckling_load()
    )
    with pytest.raises(ValueError, match="E must be provided to calculate EI"):
        replace(WBC, E=None)


def test_composite_member():
    joist = WoodBeamColumn(
        analysis_results=RESULTS["kn"],
        L=3000,
        EI=1e12,
        M_r=10e6,
        V_r=8e3,
        Q_r=9e3,
        L_b_published=89,
        L_b=44.5,
        K_D=0.65,
    )
    assert joist.factored_moment_resistances()["ULS1"] == pytest.approx(6.5e6)
    assert joist.factored_shear_resistances()["ULS1"] == pytest.approx(5.2e3)
    assert joist.factored_bearing_resistances()["ULS1"] == pytest.approx(0.65 * 4.5e3)
    longer = replace(joist, L_b=200)
    assert longer.factored_bearing_resistances()["ULS1"] == pytest.approx(0.65 * 9e3)
    # P_r is not applicable, so axial load is an error and not ignored
    with pytest.raises(ValueError, match="cause axial load"):
        joist.governing_dcrs()
    results = copy.deepcopy(RESULTS["kn"])
    for values in results["axial"].values():
        values.update(max=0.0, min=0.0)  # The combinations and their envelope
    beam = replace(joist, analysis_results=results)
    assert beam.governing_dcrs()["compression"][1] == 0
    assert beam.interaction_dcrs() == beam.moment_dcrs()
    with pytest.raises(ValueError, match="to calculate M_r"):
        replace(joist, M_r=None)


def test_unusable_results_raise():
    no_axial = copy.deepcopy(RESULTS["kn"])
    del no_axial["axial"]
    beam = replace(WBC, analysis_results=no_axial)
    assert beam.moment_dcrs()
    with pytest.raises(ValueError, match="axial"):
        beam.interaction_dcrs()

    unfactored = copy.deepcopy(RESULTS["kn"])
    unfactored["combos"] = {"forces": [], "deflections": []}
    with pytest.raises(ValueError, match="no force combinations"):
        replace(WBC, analysis_results=unfactored).moment_dcrs()

    tension = copy.deepcopy(RESULTS["kn"])
    tension["axial"]["ULS3"] = {"max": 5.0, "x_max": 0, "min": 5.0, "x_min": 0}
    member = replace(WBC, analysis_results=tension)
    assert member.factored_tensions()["ULS3"] == pytest.approx(5e3)
    with pytest.raises(NotImplementedError, match="ULS3"):
        member.interaction_dcrs()

    with pytest.raises(TypeError, match="beam.analyze"):
        replace(WBC, analysis_results=object()).moment_dcrs()


def test_can_be_subclassed_with_required_fields():
    @dataclass(kw_only=True)
    class Lumber(WoodBeamColumn):
        grade: str

    fields = {f.name: getattr(WBC, f.name) for f in dataclasses.fields(WBC) if f.init}
    assert Lumber(**fields, grade="SS").moment_dcrs() == WBC.moment_dcrs()


def test_reactions_keyed_by_support_label():
    # As in beamz9000 before 0.13.0
    results = copy.deepcopy(RESULTS["kn"])
    results["reactions"] = dict(zip("AB", results["reactions"]["by_node"]))
    member = replace(CALC, analysis_results=results)
    assert member.load_duration_factors() == CALC.load_duration_factors()
    assert member.factored_bearings() == CALC.factored_bearings()


def test_beam_results_from_python():
    # beam.analyze() gives the same results as the block, with the live model
    bz = pytest.importorskip("beamz9000")
    pytest.importorskip("pycba_tools")
    if not hasattr(bz, "analyze"):
        pytest.skip("BeamResults needs beamz9000 0.17 or later")
    import sys

    sys.path.insert(0, str(DATA))
    from make_beamz_beam_column import BEAM

    results = bz.parse_beam(BEAM).analyze()
    member = replace(CALC, analysis_results=results)
    assert member.load_duration_factors() == {"ULS1": 0.65, "ULS2": 1.15, "ULS3": 1.15}
    assert member.governing_dcrs() == replace(CALC, analysis_results=RESULTS["kn"]).governing_dcrs()


# Passing the checks, with tolerances


def test_passes_runs_every_supported_check():
    assert WBC.supported_checks() == ["moment", "shear", "compression", "interaction", "bearing"]
    results = WBC.check_results()
    governing = WBC.governing_dcrs()
    for check, result in results.items():
        assert (result["combo"], result["dcr"]) == governing[check]
        assert result["tolerance"] == 0.0 and result["passes"]
    assert WBC.passes() is True


def test_tolerance_passes_a_dcr_within_it():
    # f_b reduced until M_f / M_r = 1.035
    target = 1.035
    member = replace(WBC, f_b=WBC.f_b * WBC.governing_dcrs()["moment"][1] / target)
    assert member.check_results()["moment"]["dcr"] == pytest.approx(target)
    assert member.passes() is False
    member = replace(member, mr_tol=0.05, interaction_tol=0.5)
    assert member.check_results()["moment"] == {
        "combo": "ULS3", "dcr": pytest.approx(target), "tolerance": 0.05, "passes": True,
    }
    assert member.passes() is True
    assert replace(member, mr_tol=0.03).passes() is False


def test_each_check_has_its_own_tolerance():
    member = replace(WBC, f_v=WBC.f_v * WBC.governing_dcrs()["shear"][1] / 1.02)
    assert member.passes() is False
    assert replace(member, mr_tol=0.05).passes() is False
    assert replace(member, vr_tol=0.05).passes() is True


def test_checks_without_data_are_not_run():
    no_axial = {k: v for k, v in RESULTS["kn"].items() if k != "axial"}
    member = replace(WBC, analysis_results=no_axial, L_b=None)
    assert member.supported_checks() == ["moment", "shear"]
    assert set(member.check_results()) == {"moment", "shear"}
    assert member.passes() is True
    # With no E_05, P_r cannot be calculated
    assert replace(WBC, E_05=None).supported_checks() == ["moment", "shear", "bearing"]


def test_axial_load_without_f_c_is_not_passed_over():
    # The compression check still runs with f_c = None, and the axial load is an error
    with pytest.raises(ValueError, match="axial resistance"):
        replace(WBC, f_c=None).passes()


def test_negative_tolerance_tightens_the_check():
    dcr = WBC.governing_dcrs()["moment"][1]  # 0.374
    assert replace(WBC, mr_tol=-0.6).passes() is True
    tight = replace(WBC, mr_tol=-0.7)
    assert tight.check_results()["moment"]["passes"] is False
    assert tight.passes() is False
    assert dcr > 1 - 0.7


def test_tolerance_must_leave_a_positive_limit():
    with pytest.raises(ValueError, match="mr_tol must be more than -1"):
        replace(WBC, mr_tol=-1.0)


# Bearing on a supporting material, e.g. a PSL beam on an S-P-F No. 1/No. 2 top plate


def test_weaker_support_governs_bearing():
    # PSL 2.2E: f_cp = 1,135 psi = 7.83 MPa; the S-P-F plate's 5.3 MPa governs
    psl = replace(WBC, f_cp=7.83, f_cp_support=5.3)
    assert psl.factored_bearing_resistances()["ULS2"] == pytest.approx(0.8 * 5.3 * 140 * 89)
    assert set(psl.bearing_governed_by().values()) == {"support"}
    table = psl.factor_table("bearing").set_index("Factor")
    assert table.loc["f_cp", "Value"] == 5.3
    assert table.loc["f_cp", "Source"] == "supporting material"
    assert psl.bearing_dcrs() == pytest.approx(WBC.bearing_dcrs())


def test_stronger_support_does_not_govern():
    member = replace(WBC, f_cp_support=7.83)
    assert member.factored_bearing_resistances() == WBC.factored_bearing_resistances()
    assert set(member.bearing_governed_by().values()) == {"member"}
    record = member.factors["bearing"]["ULS2"]["f_cp"]
    assert (record.value, record.origin) == (5.3, "member")


def test_without_a_support_strength_bearing_is_unchanged():
    assert set(WBC.bearing_governed_by().values()) == {"member"}
    assert "f_cp" not in WBC.factors["bearing"]["ULS2"]


def test_support_strength_alone_supports_bearing():
    plate_only = replace(WBC, f_cp=None, f_cp_support=5.3)
    assert "bearing" in plate_only.supported_checks()
    assert plate_only.factored_bearing_resistances() == pytest.approx(
        WBC.factored_bearing_resistances()
    )
    assert set(plate_only.bearing_governed_by().values()) == {"support"}


def test_support_uses_the_load_duration_factor():
    plate = replace(CALC, f_cp=7.83, f_cp_support=5.3)
    assert plate.factored_bearing_resistances() == pytest.approx(CALC.factored_bearing_resistances())


def test_member_custom_factors_do_not_apply_to_the_support():
    doubled = {"name": "K_X", "strength": "f_cp", "mode": "multiply", "cases": [{"formula": "2.0"}]}
    member = replace(WBC, custom_factors=[doubled])
    assert member.factored_bearing_resistances()["ULS2"] == pytest.approx(2 * 0.8 * 5.3 * 140 * 89)
    on_plate = replace(member, f_cp_support=5.3)
    assert on_plate.factored_bearing_resistances()["ULS2"] == pytest.approx(0.8 * 5.3 * 140 * 89)
    assert "K_X" not in on_plate.factors["bearing"]["ULS2"]


def test_support_governs_over_a_published_Q_r():
    joist = replace(WBC, f_cp=None, Q_r=200e3, f_cp_support=5.3)
    assert joist.factored_bearing_resistances()["ULS2"] == pytest.approx(0.8 * 5.3 * 140 * 89)
    strong = replace(joist, Q_r=20e3)
    assert strong.factored_bearing_resistances()["ULS2"] == pytest.approx(20e3)
    assert strong.factors["bearing"]["ULS2"]["Q_r"].origin == "member"
    assert set(strong.bearing_governed_by().values()) == {"member"}
