import json
from dataclasses import replace

import pytest

bz = pytest.importorskip("beamz9000")

from sizer import beamz_results  # noqa: E402
from sizer.wood_beam_columns import WoodBeamColumn, create_glulam_beam_column  # noqa: E402

# The analysis EI need not be the member's: deflections are scaled to the member's EI
ANALYSIS_EI = "1000 kN*m**2"  # 1e12 N*mm**2


def simple_span(results=("forces", "deflections", "reactions"), **beam):
    return bz.parse_beam({
        "spans": ["4.8 m"],
        "supports": ["pin", "roller"],
        "ei": ANALYSIS_EI,
        "loads": [
            {"dist": {"w": "3.0 kN/m", "case": "D"}},
            {"dist": {"w": "7.2 kN/m", "case": "S"}},
        ],
        "load_combos": {
            "forces": {"1.25D+1.5S": {"D": 1.25, "S": 1.5}},
            "deflections": {"D+S": {"D": 1.0, "S": 1.0}, "S only": {"S": 1.0}},
        },
        "results": list(results),
        **beam,
    })


def member(results, **kwargs):
    fields = dict(
        analysis_results=results, L=4800, b=89, d=356, f_b=36.96, f_v=3.72, E=15168,
        ewp=True, K_D=1.0, live_deflection_combos=["S only"], total_deflection_combos=["D+S"],
    )
    return WoodBeamColumn(**{**fields, **kwargs})


def uniform(w, L, EI):
    return 5 * w * L**4 / (384 * EI)


RESULTS = simple_span().analyze()
PSL = member(RESULTS)
EI = 15168 * 89 * 356**3 / 12


def test_deflection_is_scaled_to_the_member_EI():
    table = PSL.deflection_table()
    assert list(table["Combo"]) == ["S only", "D+S"]
    assert list(table["Limit"]) == ["L/360", "L/240"]
    assert table["Allowed"].tolist() == pytest.approx([4800 / 360, 4800 / 240])
    assert table["Deflection"].tolist() == pytest.approx(
        [uniform(7.2, 4800, EI), uniform(10.2, 4800, EI)], rel=1e-3
    )
    assert PSL.deflection_dcrs() == pytest.approx({
        "S only": uniform(7.2, 4800, EI) / (4800 / 360),
        "D+S": uniform(10.2, 4800, EI) / (4800 / 240),
    }, rel=1e-3)


def test_the_analysis_EI_does_not_matter():
    stiffer = simple_span(ei="50000 kN*m**2").analyze()
    assert member(stiffer).deflection_dcrs() == pytest.approx(PSL.deflection_dcrs(), rel=1e-5)  # results are rounded to 6 figures
    # Nor do the result units
    kip = simple_span().analyze(units={"force": "kip", "deflection": "in"})
    assert kip["units"]["deflection"] == "in"
    assert member(kip).deflection_dcrs() == pytest.approx(PSL.deflection_dcrs(), rel=1e-4)


def test_exported_results_are_read():
    from ymprint import exports
    from ymprint.plugins import load_plugins

    load_plugins()
    exported = json.loads(exports.dumps(RESULTS.to_dict()))
    assert member(exported).deflection_dcrs() == pytest.approx(PSL.deflection_dcrs())


def test_deflection_is_one_of_the_checks():
    assert "deflection" in PSL.supported_checks()
    result = PSL.check_results()["deflection"]
    assert result["combo"] == "S only"
    assert result["dcr"] == pytest.approx(max(PSL.deflection_dcrs().values()))
    # Without deflection combinations it is not checked
    no_deflection = member(RESULTS, live_deflection_combos=None, total_deflection_combos=None)
    assert "deflection" not in no_deflection.supported_checks()


def test_deflection_tolerance_and_limits():
    shallow = member(RESULTS, d=302)  # live load ratio 1.2
    dcr = shallow.check_results()["deflection"]["dcr"]
    assert dcr == pytest.approx(1.205, abs=0.01)
    assert not shallow.check_results()["deflection"]["passes"]
    assert replace(shallow, deflection_tol=0.25).check_results()["deflection"]["passes"]
    assert replace(shallow, live_deflection_limit=240).deflection_dcrs()["S only"] == pytest.approx(
        dcr * 240 / 360
    )
    with pytest.raises(ValueError, match="live_deflection_limit"):
        member(RESULTS, live_deflection_limit=0)


def test_cantilever_uses_2L_and_each_span_is_checked():
    beam = bz.parse_beam({
        "spans": ["6 m", "1.8 m"],
        "supports": ["pin", "roller", "free"],
        "ei": ANALYSIS_EI,
        "loads": [{"dist": {"w": "5 kN/m", "case": "L"}}],
        "load_combos": {"deflections": {"LL": {"L": 1.0}}},
        "results": ["deflections", "arrays"],
    })
    overhang = member(beam.analyze(), L=7800, live_deflection_combos=["LL"], total_deflection_combos=None)
    table = overhang.deflection_table()
    assert table["Cantilever"].tolist() == [False, True]
    assert table["Limit"].tolist() == ["L/360", "2L/360"]
    assert table["Allowed"].tolist() == pytest.approx([6000 / 360, 2 * 1800 / 360])
    # The critical span governs
    assert overhang.deflection_dcrs()["LL"] == pytest.approx(table["Ratio"].max())


def test_multi_span_deflection_needs_arrays():
    beam = bz.parse_beam({
        "spans": ["6 m", "6 m"],
        "supports": ["pin", "roller", "roller"],
        "ei": ANALYSIS_EI,
        "loads": [{"dist": {"w": "5 kN/m", "case": "L"}}],
        "results": ["deflections"],
    })
    two_span = member(beam.analyze(), L=12000, live_deflection_combos=["L"], total_deflection_combos=None)
    with pytest.raises(ValueError, match="arrays"):
        two_span.deflection_dcrs()


def test_deflection_needs_the_results():
    no_deflection = simple_span(results=("forces", "reactions")).analyze()
    with pytest.raises(ValueError, match="deflections"):
        member(no_deflection).deflection_dcrs()
    with pytest.raises(ValueError, match="not known|model"):
        member({k: v for k, v in RESULTS.items() if k != "model"}).deflection_dcrs()


def test_shear_deformation_is_refused():
    timoshenko = simple_span(g="0.6 GPa", a="25000 mm**2").analyze()
    with pytest.raises(ValueError, match="shear deformation"):
        member(timoshenko).deflection_dcrs()


def test_glulam_deflection():
    beam = simple_span(results=("forces", "deflections", "reactions", "arrays"))
    results = beam.analyze()
    glb = create_glulam_beam_column(
        "24f-EX", 130, 304, 4800, results, beam, K_D=1.0,
        live_deflection_combos=["S only"], total_deflection_combos=["D+S"],
    )
    EI_glb = 12800 * 130 * 304**3 / 12
    assert glb.deflection_dcrs()["S only"] == pytest.approx(
        uniform(7.2, 4800, EI_glb) / (4800 / 360), rel=1e-3
    )
    assert "deflection" in glb.supported_checks()


def test_spans_from_the_model():
    assert beamz_results.spans(RESULTS) == [(0.0, 4800.0, False)]
    assert beamz_results.analysis_EI(RESULTS) == pytest.approx(1e12)
