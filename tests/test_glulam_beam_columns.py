import copy
import math
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from sizer import glulam
from sizer.wood_beam_columns import create_glulam_beam_column

L = 10_000.0  # mm
W = 1.5 * 20.0 * L  # N, 20 N/mm (= kN/m) with a factor of 1.5


def make_results(with_arrays=True, n=241):
    """Results for a simple span with a factored uniform load of W, in kN and m"""
    x = np.linspace(0, L, n)
    V = W / 2 - W * x / L
    shear = {"max": W / 2e3, "x_max": 0.0, "min": -W / 2e3, "x_min": 10.0}
    arrays = {"x": (x / 1e3).tolist(), "shear": {"ULS": (V / 1e3).tolist()}}
    reaction = {"L": {"Fy": 100.0, "Fx": 0.0}, "ULS": {"Fy": 150.0, "Fx": 0.0}}
    return {
        "units": {"force": "kN", "moment": "kN·m", "x": "m"},
        "cases": ["L"],
        "combos": {"forces": ["ULS"]},
        "reactions": {"by_node": [reaction, reaction]},
        "shear": {"ULS": shear},
        "moment": {"ULS": {"max": W * L / 8e6, "min": 0.0}},
        "axial": {"ULS": {"max": -100.0, "min": -100.0}},
        "model": {"load_combos": {"ULS": {"factors": {"L": 1.5}}}},
        **({"arrays": arrays} if with_arrays else {}),
    }


# Quantities in a beamz9000 Beam are Physicals, with an SI 'value'
def si(value):
    return SimpleNamespace(value=value)


BEAM = SimpleNamespace(
    nodes=[si(0.0), si(10.0)],
    resolved_loads=[
        SimpleNamespace(
            kind="line", case="L", x1=si(0.0), x2=si(10.0), mag1=si(20e3), mag2=si(20e3), angle=0
        )
    ],
)
GLB = create_glulam_beam_column(
    "24f-Ex", 215, 1026, L, make_results(), BEAM, transient_cases=["L"], L_b=300
)

# C_V of a simple span with a uniform load, split at midspan where V = 0
CV_UNIFORM = 1.825 * (32 / 1.125) ** 0.2


# With and without a point exactly where V = 0
@pytest.mark.parametrize("n", [240, 241])
def test_Cv_uniform_load(n):
    x = np.linspace(0, L, n)
    V = W / 2 - W * x / L
    assert glulam.calc_Cv(np.array([x, V]), [0, L], W) == pytest.approx(CV_UNIFORM)
    # An extra location where nothing happens to V only improves the integration
    assert glulam.calc_Cv(np.array([x, V]), [0, L / 2, L], W) == pytest.approx(CV_UNIFORM)


@pytest.mark.parametrize("sign", [1, -1])
def test_Cv_midspan_point_load(sign):
    # |V| = W/2 throughout: C_V = 1.825 * (2**5 / 6)**0.2
    e = 0.01
    x = np.array([0, e, L / 2 - e, L / 2, L / 2 + e, L - e, L])
    V = sign * W / 2 * np.array([1, 1, 1, 1, -1, -1, -1])
    Cv = glulam.calc_Cv(np.array([x, V]), [0, L / 2, L], W)
    assert Cv == pytest.approx(1.825 * (32 / 6) ** 0.2)


def test_Cv_unequal_shears_use_every_segment():
    # Point load W at L/4: V = 0.75W over L/4, then -0.25W over 3L/4
    e = 0.01
    a = L / 4
    x = np.array([0, e, a - e, a, a + e, L - e, L])
    V = W * np.array([0.75, 0.75, 0.75, 0.75, -0.25, -0.25, -0.25])
    G = 6 * W**5 * (0.25 * 0.75**5 + 0.75 * 0.25**5)
    expected = 1.825 * W * G**-0.2
    assert glulam.calc_Cv(np.array([x, V]), [0, a, L], W) == pytest.approx(expected)


def test_Cv_splits_at_every_change_of_sign():
    # One period of a triangle wave between +1 and -1: six quarter-like linear pieces
    x = np.linspace(0, 4, 401)
    V = np.interp(x, [0, 1, 2, 3, 4], [1, -1, 1, -1, 1])
    pieces = glulam.shear_segments(np.array([x, V]), 0, 4)
    assert [(p[0][0], p[0][-1]) for p in pieces] == [
        pytest.approx(pair) for pair in [(0, 0.5), (0.5, 1.5), (1.5, 2.5), (2.5, 3.5), (3.5, 4)]
    ]


def test_Cv_without_shear_or_load():
    x = np.linspace(0, L, 11)
    assert glulam.calc_Cv(np.array([x, 0 * x]), [0, L], 0) == math.inf
    with pytest.raises(ValueError, match="no total transverse load"):
        glulam.calc_Cv(np.array([x, 0 * x + 1]), [0, L], 0)


def test_Cv_does_not_print(capsys):
    test_Cv_uniform_load(241)
    assert capsys.readouterr().out == ""


def test_shear_with_Cv():
    volume = 0.215 * 1.026 * 10
    assert GLB.volume() == pytest.approx(volume)  # Over 2.0 m3, so C_V is required
    assert GLB.factored_total_loads()["ULS"] == pytest.approx(W)
    W_r = 0.9 * 2.0 * 0.48 * 215 * 1026 * CV_UNIFORM * volume**-0.18
    assert GLB.factored_total_load_resistances()["ULS"] == pytest.approx(W_r)
    assert GLB.shear_dcrs()["ULS"] == pytest.approx(W / W_r)
    with pytest.raises(ValueError, match="C_V is required"):
        replace(GLB, use_Cv=False).shear_dcrs()


def test_shear_of_a_small_volume():
    small = replace(GLB, b=130, d=380)
    V_r = 0.9 * 2.0 * 2 / 3 * 130 * 380
    assert small.shear_dcrs()["ULS"] == pytest.approx(W / 2 / V_r)
    assert replace(small, use_Cv=True).shear_dcrs() != small.shear_dcrs()


def test_moment_resistance():
    # No L_u: the size factor governs
    K_Zbg = (130 / 215 * 610 / 1026 * 9100 / L) ** 0.1
    S = 215 * 1026**2 / 6
    assert GLB.factored_moment_resistances()["ULS"] == pytest.approx(0.9 * 30.6 * S * K_Zbg)
    narrow = replace(GLB, b_lam=89)
    assert narrow.factored_moment_resistances()["ULS"] > (
        GLB.factored_moment_resistances()["ULS"]
    )
    # K_L governs, and is not multiplied by K_Zbg
    C_b = math.sqrt(1.92 * 7000 * 1026 / 215**2)
    C_k = math.sqrt(0.97 * 12800 / 30.6)
    K_L = 1 - (C_b / C_k) ** 4 / 3
    assert 10 < C_b < C_k and K_L < K_Zbg
    assert replace(GLB, L_u=7000).factored_moment_resistances()["ULS"] == pytest.approx(
        0.9 * 30.6 * S * K_L
    )


def test_glulam_KL_applies_above_a_ratio_of_2_5():
    args = dict(b=100, d=350, E=12800, F_b=30.6, L_u=20_000)
    assert glulam.calc_KL(**args) == 1.0  # The lumber limit of 4, unchanged
    assert glulam.calc_KL(**args, max_ratio=2.5) < 1.0


def test_negative_moment_needs_its_own_strength():
    results = make_results()
    results["moment"]["ULS"]["min"] = -375.0
    unbalanced = replace(GLB, analysis_results=results, f_b_neg=30.6 / 2)
    assert unbalanced.moment_dcrs()["ULS"] == pytest.approx(2 * GLB.moment_dcrs()["ULS"])
    assert unbalanced.interaction_dcrs()["ULS"] > GLB.interaction_dcrs()["ULS"]
    with pytest.raises(ValueError, match="f_b_neg"):
        replace(unbalanced, f_b_neg=None).moment_dcrs()


def test_compression_and_interaction():
    volume = GLB.volume()
    K_Zcg = 0.68 * volume**-0.13
    C_c = L / 215
    K_C = 1 / (1 + 30.2 * K_Zcg * C_c**3 / (35 * 0.87 * 12800))
    P_r = 0.8 * 30.2 * 215 * 1026 * K_Zcg * K_C
    assert GLB.factored_compressive_resistances()["ULS"] == pytest.approx(P_r)
    P_E = math.pi**2 * 0.87 * 12800 * 215 * 1026**3 / 12 / L**2
    expected = (100e3 / P_r) ** 2 + GLB.moment_dcrs()["ULS"] / (1 - 100e3 / P_E)
    assert GLB.interaction_dcrs()["ULS"] == pytest.approx(expected)


def test_arrays_must_match_the_extremes():
    results = make_results()
    results["arrays"]["shear"]["ULS"] = [2 * v for v in results["arrays"]["shear"]["ULS"]]
    # Without a live model to use instead: wrong, missing, and with one station inside
    for bad in (results, make_results(with_arrays=False), make_results(n=3)):
        with pytest.raises(ValueError, match="Add 'arrays'"):
            replace(GLB, analysis_results=bad).shear_dcrs()


def test_Cv_with_a_station_at_a_jump():
    # Evenly spaced stations, with the one at the point load off by floating point error
    x = np.linspace(0, L, 9)
    V = np.where(x < L / 2, W / 2, -W / 2)
    expected = 1.825 * (1 / (6 * 0.5**5)) ** 0.2
    for error in (-1e-9, 0, 1e-9):
        for V_at_load in (W / 2, 0, -W / 2):
            x[4], V[4] = L / 2 + error, V_at_load
            Cv = glulam.calc_Cv(np.array([x, V]), [0, L / 2, L], W)
            assert Cv == pytest.approx(expected)


def test_beam_must_match_the_results():
    other = copy.deepcopy(BEAM)
    other.resolved_loads[0].case = "S"
    with pytest.raises(ValueError, match="Are the results from this beam"):
        replace(GLB, beam=other).shear_dcrs()


def test_grades():
    assert (GLB.f_b, GLB.f_b_neg, GLB.E_05) == (30.6, 30.6, 0.87 * 12800)
    with pytest.raises(ValueError, match="No glulam data"):
        create_glulam_beam_column("99f", 130, 380, L, make_results(), BEAM)


# Modification factors recorded by ym-sizer


def test_glulam_factors_are_recorded():
    moment = GLB.factor_table("moment").set_index("Factor")
    K_Zbg = (130 / 215 * 610 / 1026 * 9100 / L) ** 0.1
    assert moment.loc["K_Zbg", "Value"] == round(K_Zbg, 3)
    assert moment.loc["K_Zbg", "Source"] == "CSA O86 cl. 7.5.6.5"
    assert moment.loc["K_L", "Source"] == "CSA O86 cl. 7.5.6.4"
    shear = GLB.factor_table("shear").set_index("Factor")
    assert shear.loc["C_V", "Value"] == round(CV_UNIFORM, 3)
    assert shear.loc["Z", "Value"] == round((0.215 * 1.026 * 10) ** -0.18, 3)
    # A small volume is checked with V_r, which uses K_Zv
    small = replace(GLB, b=130, d=380)
    assert "K_Zv" in small.factor_table("shear")["Factor"].tolist()


def test_glulam_custom_factors():
    size = {"name": "K_Zbg", "strength": "f_b", "mode": "replace", "cases": [{"formula": "1.0"}]}
    member = replace(GLB, custom_factors=[size])
    S = 215 * 1026**2 / 6
    assert member.factored_moment_resistances()["ULS"] == pytest.approx(0.9 * 30.6 * S)
    wet = {"name": "K_X", "strength": "f_v", "mode": "multiply", "cases": [{"formula": "0.5"}]}
    member = replace(GLB, custom_factors=[wet])
    assert member.factored_total_load_resistances()["ULS"] == pytest.approx(
        0.5 * GLB.factored_total_load_resistances()["ULS"]
    )
    with pytest.raises(ValueError, match="can replace \\[\\]"):
        replace(GLB, custom_factors=[{**size, "name": "K_Zv", "strength": "f_v"}])


def test_negative_moment_factors():
    results = make_results()
    results["moment"]["ULS"]["min"] = -375.0
    neg = {"name": "K_X", "strength": "f_b_neg", "mode": "multiply", "cases": [{"formula": "0.5"}]}
    member = replace(GLB, analysis_results=results, custom_factors=[neg])
    table = member.factor_table("negative_moment").set_index("Factor")
    assert table.loc["K_X", "Applied as"] == "multiplies f_b_neg"
    assert "K_X" not in member.factor_table("moment")["Factor"].tolist()


def test_glulam_strengths_come_from_the_data_file():
    # sizer/data/csa_o86/glulam_specified_strengths.yml: the values eng_module's o86_glulam.py held
    from sizer.wood_beam_columns import glulam_strengths

    assert glulam_strengths("24f-EX") == {
        "f_b": 30.6, "f_b_neg": 30.6, "f_v": 2.0, "f_c": 30.2, "f_cp": 7.0, "E": 12800,
        "E_05": 0.87 * 12800,
    }
    assert glulam_strengths("16c-e")["f_cp"] is None
    assert glulam_strengths("16c-E")["E"] == 12400


def test_glulam_passes():
    results = GLB.check_results()
    assert results["moment"]["dcr"] == max(GLB.moment_dcrs().values())
    assert results["shear"]["dcr"] == max(GLB.shear_dcrs().values())
    assert GLB.passes() is all(r["dcr"] <= 1.0 for r in results.values())
