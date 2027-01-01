import math
import pathlib
from dataclasses import replace

import pytest
import yaml

from sizer import factors, lumber_ewp
from sizer.factors import CustomFactor, FactorError, factors_for
from sizer.wood_beam_columns import FactorRecord, WoodBeamColumn

ROOT = pathlib.Path(__file__).parent.parent
TESTS = pathlib.Path(__file__).parent
RESULTS = yaml.safe_load((TESTS / "data" / "beamz_beam_column.yml").read_text(encoding="utf-8"))


def grades(path):
    return yaml.safe_load((ROOT / "data" / path).read_text(encoding="utf-8"))["grades"]


def grade(path, **match):
    found = [g for g in grades(path) if all(g[k] == v for k, v in match.items())]
    assert len(found) == 1
    return found[0]


PSL = grade("weyerhaeuser/scl_specified_strengths.yml", product="Parallam PSL", grade="2.2E")
RIGIDLAM_SP = grade("roseburg/rigidlam_lvl_specified_strengths.yml", grade="2.1E", mill="1125")


# The evaluator


def test_evaluates_arithmetic_comparisons_and_functions():
    values = {"a": 2.0, "b": 8.0}
    assert factors.evaluate("(b / a) ** 0.5 + 1", values) == pytest.approx(3.0)
    assert factors.evaluate("min(a, b) * max(a, 1) - sqrt(b * a)", values) == pytest.approx(0.0)
    assert factors.evaluate("log10(b * 12.5)", values) == pytest.approx(2.0)
    assert factors.evaluate("a < b and not b <= a", values) is True
    assert factors.evaluate("a > b or 1 < a < 3", values) is True
    assert factors.evaluate("-a", values) == -2.0


@pytest.mark.parametrize(
    "formula, message",
    [
        ("__import__('os')", "calls '__import__'"),
        ("open(a)", "calls 'open'"),
        ("a.real", "Attribute"),
        ("a[0]", "Subscript"),
        ("lambda: 1", "Lambda"),
        ("'text'", "only numbers"),
        ("True", "only numbers"),
        ("a % 2", "Mod"),
        ("a if a else 1", "IfExp"),
        ("[a]", "List"),
        ("a = 1", "not a valid formula"),
        ("", "non-empty"),
    ],
)
def test_refuses_what_is_not_allowed(formula, message):
    with pytest.raises(FactorError, match=message):
        factors.evaluate(formula, {"a": 1.0})


def test_names_a_missing_value():
    with pytest.raises(FactorError, match="'d', which has no value"):
        factors.evaluate("12 / d", {})
    with pytest.raises(FactorError, match="'L_u', which is None"):
        factors.evaluate("L_u * 2", {"L_u": None})


def test_division_by_zero_is_a_factor_error():
    with pytest.raises(FactorError, match="could not be evaluated"):
        factors.evaluate("1 / d", {"d": 0})


# Reading factors


def entry(**changes):
    base = {
        "name": "K_X",
        "strength": "f_b",
        "mode": "multiply",
        "cases": [{"when": "d > d_ref", "formula": "0.9"}, {"formula": "1.0"}],
        "constants": {"d_ref": 300},
    }
    return {**base, **changes}


def test_reads_constants_as_a_list_or_a_mapping():
    as_mapping = CustomFactor.from_data(entry())
    as_list = CustomFactor.from_data(
        entry(constants=[{"name": "d_ref", "value": 300, "published": "11.8 in."}])
    )
    assert as_mapping.evaluate(d=400).value == as_list.evaluate(d=400).value == 0.9
    assert as_list.constants[0].published == "11.8 in."


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"mode": "add"}, "mode must be one of"),
        ({"name": "K X"}, "must be a symbol"),
        ({"cases": []}, "at least one case"),
        ({"cases": "1.0"}, "must be a list"),
        ({"cases": [{"formula": "1.0"}, {"formula": "0.9"}]}, "case 1 has no 'when'"),
        ({"cases": [{"formula": "d_ref / z"}]}, r"uses \['z'\]"),
        ({"cases": [{"formula": "open(d)"}]}, "calls 'open'"),
        ({"constants": {"d": 1}}, "reserved names"),
        ({"constants": {"d_ref": "12 in."}}, "must be a number"),
        ({"units": "mm"}, "unknown keys"),
    ],
)
def test_checks_each_factor_as_it_is_read(changes, message):
    with pytest.raises(FactorError, match=message):
        CustomFactor.from_data(entry(**changes))


def test_missing_keys_are_named():
    with pytest.raises(FactorError, match=r"missing \['strength'\]"):
        CustomFactor.from_data({k: v for k, v in entry().items() if k != "strength"})


def test_factors_for_a_grade_a_list_or_none():
    assert [f.name for f in factors_for(PSL)] == ["K_Zb"]
    assert [f.name for f in factors_for(RIGIDLAM_SP)] == ["K_Zb", "K_Zb_flat", "K_Zt"]
    assert factors_for(None) == []
    assert len(factors_for([entry(), entry(name="K_Y")])) == 2
    with pytest.raises(FactorError, match="more than once"):
        factors_for([entry(), entry()])


def test_the_first_case_that_holds_is_used():
    evaluation = CustomFactor.from_data(entry()).evaluate(d=400)
    assert evaluation.when == "d > d_ref"
    assert evaluation.substituted == "0.9"
    assert CustomFactor.from_data(entry()).evaluate(d=200).when is None


def test_no_case_applies():
    factor = CustomFactor.from_data(entry(cases=[{"when": "d > 1000", "formula": "1"}]))
    with pytest.raises(FactorError, match="none of its cases"):
        factor.evaluate(d=400)


# The migrated data, against hand calculations


def test_every_grade_has_factors_that_load():
    # Manufacturer grades all have a depth factor; CSA O86 glulam factors are calculated
    for path in (ROOT / "data").glob("*/*_specified_strengths.yml"):
        if path.parent.name == "csa_o86":
            continue
        for record in yaml.safe_load(path.read_text(encoding="utf-8"))["grades"]:
            assert any(f.name == "K_Zb" and f.strength == "f_b" for f in factors_for(record))
            assert not {"f_b_size_factor", "f_b_flat_size_factor", "f_t_length_factor"} & set(record)


def test_weyerhaeuser_depth_factors():
    # TJ-9505 p. 4, note 3: (12 in. / d)^exponent, with lengths in whole mm (12 in. = 305 mm)
    for product, exponent in (
        ("TimberStrand LSL", 0.092),
        ("Microllam LVL", 0.136),
        ("Parallam PSL", 0.111),
    ):
        for record in grades("weyerhaeuser/scl_specified_strengths.yml"):
            if record["product"] == product:
                (K_Zb,) = factors_for(record)
                assert K_Zb.mode == "replace"
                for d in (89, 241, 305, 356, 610):
                    assert K_Zb.evaluate(d=d).value == pytest.approx((305 / d) ** exponent)
                assert K_Zb.evaluate(d=241).value > 1.0  # no upper limit in the source


def test_psl_7x14_depth_factor():
    (K_Zb,) = factors_for(PSL)
    evaluation = K_Zb.evaluate(d=356)
    assert evaluation.value == pytest.approx((305 / 356) ** 0.111)
    assert evaluation.substituted == "(305 / 356) ** 0.111"
    assert K_Zb.note is None


def test_west_fraser_depth_factors():
    exponents = {"2.0E": 1 / 9, "1.9E": 1 / 7.35, "1.8E": 1 / 7.35}
    for record in grades("westfraser/lvl_specified_strengths.yml"):
        (K_Zb,) = factors_for(record)
        assert K_Zb.evaluate(d=406).value == pytest.approx(
            (305 / 406) ** exponents[record["grade"]], rel=1e-5
        )


def test_rigidlam_factors():
    # Roseburg Residential Design Guide p. 36, notes 4 to 6
    for mill, exponent, small in (("1055", 1 / 8, 1.17), ("1125", 1 / 5, 1.28)):
        record = grade("roseburg/rigidlam_lvl_specified_strengths.yml", grade="1.6E", mill=mill)
        K_Zb, K_Zb_flat, K_Zt = factors_for(record)
        # Lengths in whole mm: 12 in. = 305, 3-1/2 in. = 89, 1-3/4 in. = 44, 20 ft = 6096, 4 ft = 1219
        assert K_Zb.evaluate(d=457).value == pytest.approx((305 / 457) ** exponent)
        assert K_Zb.evaluate(d=89).value == pytest.approx((305 / 89) ** exponent)  # 3-1/2 in.
        assert K_Zb.evaluate(d=3.5 * 25.4).value == small  # 88.9 mm is under 89 mm
        assert K_Zb.evaluate(d=76).value == small
        assert K_Zb_flat.evaluate(t=38).value == 1.0
        assert K_Zb_flat.evaluate(t=44).value == 1.0
        assert K_Zb_flat.evaluate(t=89).value == pytest.approx((44 / 89) ** 0.2)
        assert K_Zt.evaluate(L=914).value == 1.196
        assert K_Zt.evaluate(L=1219).value == pytest.approx((6096 / 1219) ** (1 / 9), rel=1e-5)
        assert K_Zt.evaluate(L=3048).value == pytest.approx((20 / 10) ** (1 / 9), rel=1e-5)


# Factors in WoodBeamColumn


def psl_member(**changes):
    # 7 x 14 Parallam PSL 2.2E
    fields = dict(
        analysis_results=RESULTS["kn"],
        L=3000,
        b=178,
        d=356,
        f_b=PSL["f_b"]["MPa"],
        f_v=PSL["f_v"]["MPa"],
        f_c=PSL["f_c"]["MPa"],
        f_cp=PSL["f_cp"]["MPa"],
        E=PSL["E"]["MPa"],
        E_05=0.87 * PSL["E"]["MPa"],
        L_b=89,
        ewp=True,
        sustained_cases=["D"],
        transient_cases=["L"],
        short_term_cases=["W"],
        custom_factors=PSL,
    )
    return WoodBeamColumn(**{**fields, **changes})


def test_a_replace_factor_takes_the_place_of_the_o86_factor():
    member = psl_member()
    without = psl_member(custom_factors=None)
    M_r = member.factored_moment_resistances()
    S = 178 * 356**2 / 6
    for combo, K_D in member.load_duration_factors().items():
        assert M_r[combo] == pytest.approx(0.9 * 36.96 * K_D * S * (305 / 356) ** 0.111)
        assert M_r[combo] / without.factored_moment_resistances()[combo] == pytest.approx(
            (305 / 356) ** 0.111
        )
    # Shear, compression and bearing are unchanged
    assert member.factored_shear_resistances() == without.factored_shear_resistances()
    assert member.factored_compressive_resistances() == without.factored_compressive_resistances()


def test_every_factor_is_recorded_per_combination():
    member = psl_member()
    member.factored_moment_resistances()
    K_Ds = member.load_duration_factors()
    assert set(member.factors["moment"]) == set(K_Ds)
    for combo, K_D in K_Ds.items():
        records = member.factors["moment"][combo]
        assert list(records) == ["K_D", "K_H", "K_S", "K_T", "K_Zb", "K_L"]
        assert records["K_D"].value == K_D and records["K_D"].mode == "O86"
        assert records["K_H"] == FactorRecord("K_H", 1.0, "input", "input")
        K_Zb = records["K_Zb"]
        assert K_Zb.mode == "replace"
        assert K_Zb.value == pytest.approx((305 / 356) ** 0.111)
        assert K_Zb.replaced == 1.0
        assert K_Zb.formula == "(d_ref / d) ** exponent"
        assert K_Zb.substituted == "(305 / 356) ** 0.111"
        assert "TJ-9505" in K_Zb.origin
        assert records["K_L"].origin == "CSA O86 cl. 6.5.3.2"


def test_factor_table():
    member = psl_member()
    table = member.factor_table("moment")
    assert list(table.columns) == ["Factor", "Value", "Applied as", "Source", "Calculation"]
    row = table.set_index("Factor").loc["K_Zb"]
    assert row["Value"] == 0.983
    assert row["Applied as"] == "replaces 1.000"
    assert row["Calculation"] == "(305 / 356) ** 0.111"
    # The governing combination by default, or the one asked for
    governing = max(member.moment_dcrs(), key=member.moment_dcrs().get)
    K_D = member.load_duration_factors()[governing]
    assert table.set_index("Factor").loc["K_D", "Value"] == round(K_D, 3)
    assert member.factor_table("bearing", combo="ULS1").set_index("Factor").loc["K_H", "Value"] == 1.0
    with pytest.raises(ValueError, match="not one of the load combinations"):
        member.factor_table("moment", combo="ULS9")
    with pytest.raises(ValueError, match="check must be one of"):
        member.factor_table("tension")


def test_factor_table_for_published_resistances():
    member = psl_member(custom_factors=None, M_r=100e6)
    table = member.factor_table("moment", combo="ULS1")
    assert list(table["Factor"]) == ["K_D"]
    assert "published resistance" in table.loc[0, "Calculation"]


def test_a_multiply_factor_multiplies_the_strength():
    wet = {
        "name": "K_wet",
        "strength": "f_v",
        "mode": "multiply",
        "cases": [{"formula": "0.8"}],
        "source": "example",
    }
    member = psl_member(custom_factors=[wet])
    without = psl_member(custom_factors=None)
    assert member.factored_shear_resistances()["ULS1"] == pytest.approx(
        0.8 * without.factored_shear_resistances()["ULS1"]
    )
    record = member.factors["shear"]["ULS1"]["K_wet"]
    assert record.mode == "multiply" and record.replaced is None
    assert member.factor_table("shear", combo="ULS1").set_index("Factor").loc[
        "K_wet", "Applied as"
    ] == "multiplies f_v"


def test_a_factor_may_depend_on_the_load_combination():
    short_term_only = {
        "name": "K_X",
        "strength": "f_b",
        "mode": "multiply",
        "cases": [{"when": "K_D > 1.0", "formula": "0.9"}, {"formula": "1.0"}],
    }
    member = psl_member(custom_factors=[short_term_only])
    member.factored_moment_resistances()
    values = {c: r["K_X"].value for c, r in member.factors["moment"].items()}
    K_Ds = member.load_duration_factors()
    assert values == {c: 0.9 if K_D > 1.0 else 1.0 for c, K_D in K_Ds.items()}
    assert 0.9 in values.values() and 1.0 in values.values()


def test_factors_for_other_strengths_are_kept_but_not_applied():
    record = grade("roseburg/rigidlam_lvl_specified_strengths.yml", grade="2.1E", mill="1055")
    member = psl_member(custom_factors=record)
    assert [f.name for f in member.inapplicable_factors] == ["K_Zb_flat", "K_Zt"]
    K_Zb = member.factor_table("moment", combo="ULS1").set_index("Factor").loc["K_Zb", "Value"]
    assert K_Zb == round((305 / 356) ** (1 / 8), 3)


def test_the_small_depth_case_is_reported():
    record = grade("roseburg/rigidlam_lvl_specified_strengths.yml", grade="2.1E", mill="1125")
    member = psl_member(custom_factors=record, b=44, d=76)
    row = member.factor_table("moment", combo="ULS1").set_index("Factor").loc["K_Zb"]
    assert row["Value"] == 1.28
    assert row["Calculation"] == "1.28  (where d < d_small)"


def test_factors_that_cannot_apply_are_refused():
    with pytest.raises(FactorError, match="can replace"):
        psl_member(custom_factors=[entry(mode="replace")])
    with pytest.raises(FactorError, match="already uses"):
        psl_member(custom_factors=[entry(name="K_L")])
    with pytest.raises(FactorError, match="published resistance"):
        psl_member(M_r=100e6)


def test_a_missing_member_variable_is_named():
    needs_L_u = entry(cases=[{"formula": "min(1.0, 5000 / L_u)"}], constants=None)
    member = psl_member(custom_factors=[needs_L_u])
    with pytest.raises(FactorError, match="'K_X' \\(moment\\).*'L_u', which is None"):
        member.factored_moment_resistances()
    assert replace(member, L_u=10000).factored_moment_resistances()


def test_details_functions_match_and_accept_overrides():
    args = dict(b=89, d=235, f_b=11.8, E=9500, K_D=0.65, L_u=3000, ewp=False)
    M_r, used = lumber_ewp.moment_resistance_details(**args)
    assert M_r == lumber_ewp.calculate_moment_resistance(**args)
    assert used["K_Zb"] == 1.2
    M_r_1, used_1 = lumber_ewp.moment_resistance_details(**args, overrides={"K_Zb": 1.0})
    assert M_r_1 == pytest.approx(M_r / 1.2)
    assert used_1["K_Zb"] == 1.0
    with pytest.raises(ValueError, match="Cannot override"):
        lumber_ewp.moment_resistance_details(**args, overrides={"K_Zv": 1.0})
    V_r, _ = lumber_ewp.shear_resistance_details(89, 235, 1.5, multipliers={"K_X": 0.5})
    assert V_r == pytest.approx(0.5 * lumber_ewp.calculate_shear_resistance(89, 235, 1.5))
    assert math.isfinite(
        lumber_ewp.compressive_resistance_details(89, 235, 11.5, 6500, 3000, 3000, 3000)[0]
    )
