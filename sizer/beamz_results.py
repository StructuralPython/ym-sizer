"""
Functions for reading factored demands out of beamz9000 analysis results.

The results are the BeamResults returned by beamz9000's beam.analyze() or the equivalent
plain dict, which is what the ymprint `_beam` block puts in the document's variables. This
module does not import beamz9000.

All demands are returned in N and N*mm, as dicts keyed by load combination name.
"""

import math
from collections.abc import Mapping
from typing import Any, Optional

import numpy as np

from sizer.lumber_ewp import calc_KD, calc_PS

FORCE_UNITS = {
    "N": 1.0,
    "kN": 1e3,
    "MN": 1e6,
    "lb": 4.4482216,
    "lbf": 4.4482216,
    "kip": 4448.2216,
}
LENGTH_UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "ft": 304.8}


def force_factor(results: Mapping) -> float:
    """
    Returns the factor that converts the forces in 'results' to N. Results without
    units are assumed to be in N and mm.
    """
    units = results["units"]
    return 1.0 if units is None else FORCE_UNITS[units["force"]]


def moment_factor(results: Mapping) -> float:
    """
    Returns the factor that converts the moments in 'results' to N*mm. Results without
    units are assumed to be in N and mm.
    """
    units = results["units"]
    if units is None:
        return 1.0
    force, length = units["moment"].split("·")
    return FORCE_UNITS[force] * LENGTH_UNITS[length]


def select_combos(results: Mapping, combos: Optional[list[str]] = None) -> list[str]:
    """
    Returns the names of the load combinations in 'results' to be checked.

    'combos': The combinations (or load cases) to use. If None, all of the force
        combinations are used or, if there are none, the loads without a load case,
        which beamz9000 takes to be already factored.
    """
    if not isinstance(results, Mapping):
        raise TypeError(
            "analysis_results must be a beamz9000 BeamResults or results dict, not "
            f"{type(results).__name__}. Get one with beam.analyze()."
        )
    available = results["combos"].get("forces", [])
    if combos is not None:
        known = [*available, *results["cases"]]
        unknown = [name for name in combos if name not in known]
        if unknown or not combos:
            raise ValueError(f"Load combinations {unknown} not in results: {known}")
        return list(combos)
    if available:
        return list(available)
    if results["cases"] == ["uncased"]:
        return ["uncased"]
    raise ValueError(
        f"The results have load cases {results['cases']} but no force combinations, so "
        "there are no factored loads. Add load_combos to the beam or name the (already "
        "factored) cases to use in 'combos'."
    )


def extreme_values(
    results: Mapping, quantity: str, combos: Optional[list[str]] = None
) -> dict[str, tuple[float, float]]:
    """
    Returns the (max, min) of 'quantity' along the member for each load combination, in
    the units and sign convention of 'results'.

    'quantity': one of {'shear', 'moment', 'axial'}
    """
    names = select_combos(results, combos)
    if quantity not in results:
        raise ValueError(
            f"The analysis results do not include {quantity!r}. Add it to the beam's "
            "'results' (note: 'forces' is shear and moment only, not axial)."
        )
    values = results[quantity]
    missing = [name for name in names if name not in values]
    if missing:
        raise ValueError(
            f"No {quantity} results for {missing}. When a beam has load combinations, "
            "beamz9000 only reports the combinations, not the load cases."
        )
    return {name: (values[name]["max"], values[name]["min"]) for name in names}


def factored_moments(
    results: Mapping, combos: Optional[list[str]] = None
) -> dict[str, float]:
    """
    Returns the largest moment magnitude for each load combination, in N*mm
    """
    extremes = extreme_values(results, "moment", combos)
    factor = moment_factor(results)
    return {k: max(abs(hi), abs(lo)) * factor for k, (hi, lo) in extremes.items()}


def factored_shears(
    results: Mapping, combos: Optional[list[str]] = None
) -> dict[str, float]:
    """
    Returns the largest shear magnitude for each load combination, in N
    """
    extremes = extreme_values(results, "shear", combos)
    factor = force_factor(results)
    return {k: max(abs(hi), abs(lo)) * factor for k, (hi, lo) in extremes.items()}


def factored_compressions(
    results: Mapping, combos: Optional[list[str]] = None
) -> dict[str, float]:
    """
    Returns the largest compression along the member for each load combination, in N.
    Tension is positive, so these are NEGATIVE, or 0.0 if there is no compression.
    """
    extremes = extreme_values(results, "axial", combos)
    factor = force_factor(results)
    return {k: min(lo, 0.0) * factor for k, (hi, lo) in extremes.items()}


def factored_tensions(
    results: Mapping, combos: Optional[list[str]] = None
) -> dict[str, float]:
    """
    Returns the largest tension along the member for each load combination, in N.
    Tension is positive. The value is 0.0 if there is no tension.
    """
    extremes = extreme_values(results, "axial", combos)
    factor = force_factor(results)
    return {k: max(hi, 0.0) * factor for k, (hi, lo) in extremes.items()}


def support_reactions(results: Mapping) -> list[Mapping]:
    """
    Returns the reactions of each support, left to right, keyed by load case and combination
    """
    reactions = results["reactions"]
    if "by_node" in reactions:
        return reactions["by_node"]
    # beamz9000 before 0.13.0 keyed the reactions by support label
    return list(reactions.values())


def factored_bearings(
    results: Mapping, combos: Optional[list[str]] = None
) -> dict[str, float]:
    """
    Returns the largest upward support reaction (over all supports) for each load
    combination, in N. Uplift reactions do not cause bearing so they are ignored.
    """
    names = select_combos(results, combos)
    factor = force_factor(results)
    supports = support_reactions(results)
    return {
        name: max([0.0, *(support[name]["Fy"] for support in supports)]) * factor
        for name in names
    }


def combo_factors(results: Mapping, name: str) -> dict[str, float]:
    """
    Returns the factor on each load case in the load combination, 'name', which are read
    from the analysed model in 'results' (or its exported JSON data). If 'name' is a load
    case then it is the only one.
    """
    if name in results["cases"]:
        return {name: 1.0}
    model = results.get("model")
    exported = isinstance(model, dict)
    load_combos = model.get("load_combos") if exported else getattr(model, "load_combos", None)
    if not load_combos or name not in load_combos:
        raise ValueError(
            f"The load cases in {name!r} are not known because the analysis results do not "
            "include their 'model'. Keep the model in the results (or, if only K_D is "
            "needed, provide K_D)."
        )
    combo = load_combos[name]
    factors = combo["factors"] if exported else combo.factors
    return {case: factor for case, factor in factors.items() if factor}


def combo_cases(results: Mapping, name: str) -> list[str]:
    """
    Returns the load cases in the load combination, 'name'
    """
    return list(combo_factors(results, name))


def total_load(results: Mapping, case: str, direction: str) -> float:
    """
    Returns the magnitude of the total load in 'case', taken as the sum of its reactions,
    in the units of 'results'.

    'direction': one of {'Fy', 'Fx'}, transverse to or along the member
    """
    return abs(sum(support[case][direction] for support in support_reactions(results)))


def load_duration_factors(
    results: Mapping,
    sustained_cases: list[str],
    transient_cases: list[str],
    short_term_cases: list[str],
    combos: Optional[list[str]] = None,
) -> dict[str, float]:
    """
    Returns K_D for each load combination, calculated from the total specified load in
    each of its load cases.

    The ratio of sustained to transient load can differ between the transverse and axial
    directions, so K_D is the lesser of the two (ignoring a direction without load).
    """
    names = select_combos(results, combos)
    classified = [*sustained_cases, *transient_cases, *short_term_cases]
    unknown = [case for case in classified if case not in results["cases"]]
    if unknown:
        raise ValueError(
            f"Load cases {unknown} are not in the analysis results: {results['cases']}"
        )
    if len(set(classified)) != len(classified):
        raise ValueError(f"Load cases can only be classified once: {classified}")

    K_Ds = {}
    for name in names:
        cases = combo_cases(results, name)
        unclassified = [case for case in cases if case not in classified]
        if unclassified:
            raise ValueError(
                f"Load cases {unclassified} in {name!r} must be in one of sustained_cases, "
                "transient_cases, or short_term_cases to calculate K_D."
            )
        directions = []
        for direction in ("Fy", "Fx"):
            loads = {case: total_load(results, case, direction) for case in cases}
            P_L = sum(loads[case] for case in cases if case in sustained_cases)
            P_S = calc_PS([loads[case] for case in cases if case in transient_cases])
            short_term = any(loads[case] > 0 for case in cases if case in short_term_cases)
            directions.append((P_L, P_S, short_term))
        any_short_term = any(short_term for _, _, short_term in directions)
        K_Ds[name] = min(
            [
                calc_KD(P_L, P_S, any_short_term)
                for P_L, P_S, short_term in directions
                if P_L or P_S or short_term
            ],
            default=calc_KD(0.0, 0.0),
        )
    return K_Ds


def calculate_dcrs(
    demands: dict[str, float], resistances: dict[str, float]
) -> dict[str, float]:
    """
    Returns the demand/capacity ratio for each load combination in 'demands', using the
    magnitude of each demand. A ratio is math.inf if there is demand but no resistance.
    """
    dcrs = {}
    for name, demand in demands.items():
        if resistances[name] > 0:
            dcrs[name] = abs(demand) / resistances[name]
        else:
            dcrs[name] = math.inf if demand else 0.0
    return dcrs


def governing_dcr(dcrs: dict[str, float]) -> tuple[str, float]:
    """
    Returns the name of the governing load combination and its demand/capacity ratio
    """
    return max(dcrs.items(), key=lambda item: item[1])


### Shear along the member, for the glulam C_V. 'beam' is a beamz9000 scheme Beam.

def shear_arrays(
    results: Mapping, beam: Any, combos: Optional[list[str]] = None
) -> dict[str, np.ndarray]:
    """
    Returns a 2xn array of x (mm) and shear force (N) along the member for each load
    combination.

    The arrays are read from results["arrays"], which beamz9000 includes when the beam's
    'results' list has 'arrays'. If they are not there, or have too few stations to describe
    the shear between the loads and supports, they are calculated by the live model.
    """
    extremes = extreme_values(results, "shear", combos)
    to_N = force_factor(results)
    breaks = shear_break_locations(beam, results)
    arrays = {}
    for name, (hi, lo) in extremes.items():
        array = result_shear_array(results, name)
        if array is None or not describes_shear(array, breaks, hi * to_N, lo * to_N):
            array = model_shear_array(results, breaks, name)
            if not describes_shear(array, breaks, hi * to_N, lo * to_N):
                raise ValueError(
                    f"The shear along the member in {name!r} does not match its max and min "
                    "in the analysis results. If the model was read from a file, analyse the "
                    "beam again with 'arrays' in its 'results'."
                )
        arrays[name] = array
    return arrays


def result_shear_array(results: Mapping, name: str) -> Optional[np.ndarray]:
    """
    Returns the 2xn array of x (mm) and shear force (N) for one load combination in
    results["arrays"], or None if it is not there
    """
    arrays = results.get("arrays")
    if arrays is None or name not in arrays.get("shear", {}):
        return None
    units = results["units"]
    to_mm = 1.0 if units is None else LENGTH_UNITS[units["x"]]
    x, V = np.array(arrays["x"], dtype=float), np.array(arrays["shear"][name], dtype=float)
    return np.array([x * to_mm, V * force_factor(results)])


def describes_shear(array: np.ndarray, breaks: list[float], hi: float, lo: float) -> bool:
    """
    Returns True if 'array' has the max and min shear, 'hi' and 'lo' (within 1%), and at
    least two stations inside of each segment between 'breaks'
    """
    x, V = array
    margin = 1e-7 * (breaks[-1] - breaks[0])
    counts = [
        np.count_nonzero((x > start + margin) & (x < end - margin))
        for start, end in zip(breaks, breaks[1:])
    ]
    tolerance = 0.01 * max(abs(hi), abs(lo))
    return min(counts) >= 2 and np.allclose(
        [V.max(), V.min()], [hi, lo], rtol=0, atol=tolerance
    )


def model_shear_array(
    results: Mapping, breaks: list[float], name: str
) -> tuple[np.ndarray, np.ndarray]:
    """
    Returns x (mm) and shear force (N) from the live model in 'results', including at points
    just to each side of 'breaks' (mm).
    """
    model = results.get("model")
    if model is None or isinstance(model, dict):
        raise ValueError(
            "The analysis results do not include arrays of the shear along the member with "
            "enough stations, or the live model to calculate them from. Add 'arrays' to "
            "the beam's 'results'."
        )
    # The models are in N and m or, without units, in the same units as the results
    m_to_mm = 1.0 if results["units"] is None else 1000.0
    L = breaks[-1]
    offset = 1e-6 * L
    x = np.concatenate([np.linspace(0, L, 241), *([a - offset, a + offset] for a in breaks)])
    x = np.unique(x[(x >= 0) & (x <= L)])
    member = next(iter(model.members.values()))
    V = member.shear_array("Fy", len(x), name, x_array=x / m_to_mm)[1]
    return x, np.asarray(V, dtype=float)


def si_magnitude(value: Any) -> float:
    """
    Returns 'value' in SI base units if it is a forallpeople Physical, otherwise as a float
    """
    return float(getattr(value, "value", value))


def shear_break_locations(beam: Any, results: Mapping) -> list[float]:
    """
    Returns the sorted locations, in mm, of the ends and supports of 'beam', its point
    loads, and the ends of its distributed loads
    """
    to_mm = 1.0 if results["units"] is None else 1000.0
    locations = [si_magnitude(node) for node in beam.nodes]
    for load in beam.resolved_loads:
        if load.kind == "point":
            locations.append(si_magnitude(load.x1))
        elif load.kind == "line":
            locations += [si_magnitude(load.x1), si_magnitude(load.x2)]
    # Rounded to remove duplicates that differ by floating point error
    return sorted({round(location * to_mm, 6) for location in locations})


def check_beam_matches(beam: Any, results: Mapping) -> None:
    """
    Raises a ValueError if the load cases of 'beam' are not those in 'results'
    """
    cases = {"uncased" if load.case is None else load.case for load in beam.resolved_loads}
    if not set(results["cases"]) <= cases:
        raise ValueError(
            f"The beam has load cases {sorted(cases)} but the analysis results have "
            f"{sorted(results['cases'])}. Are the results from this beam?"
        )


def factored_total_loads(
    results: Mapping, beam: Any, combos: Optional[list[str]] = None
) -> dict[str, float]:
    """
    Returns W_f, the sum of the magnitudes of the factored transverse loads on 'beam', for
    each load combination, in N
    """
    check_beam_matches(beam, results)
    totals = {}
    for name in select_combos(results, combos):
        factors = combo_factors(results, name)
        total = 0.0
        for load in beam.resolved_loads:
            factor = factors.get("uncased" if load.case is None else load.case, 0.0)
            if load.kind == "point":
                P = si_magnitude(load.mag1) * math.cos(math.radians(load.angle))
            elif load.kind == "line":
                w = (si_magnitude(load.mag1) + si_magnitude(load.mag2)) / 2
                P = w * (si_magnitude(load.x2) - si_magnitude(load.x1))
            else:
                P = 0.0
            total += abs(factor * P)
        # cos(90 degrees) is not exactly 0
        totals[name] = total if total > 1e-9 else 0.0
    return totals


def factored_signed_moments(
    results: Mapping, sign: str, combos: Optional[list[str]] = None
) -> dict[str, float]:
    """
    Returns the magnitude of the largest positive (sagging) or negative (hogging) moment for
    each load combination, in N*mm

    'sign': one of {'positive', 'negative'}
    """
    if sign not in ("positive", "negative"):
        raise ValueError("sign must be one of {'positive', 'negative'}.")
    extremes = extreme_values(results, "moment", combos)
    factor = moment_factor(results)
    if sign == "positive":
        return {k: max(hi, 0.0) * factor for k, (hi, lo) in extremes.items()}
    return {k: max(-lo, 0.0) * factor for k, (hi, lo) in extremes.items()}


### Deflection, scaled to the member's stiffness. Needs the analysed model (pycba).


def model_value(results: Mapping, name: str) -> Any:
    """
    Returns the attribute 'name' of the analysed model in 'results', whether it is the live
    model or its exported data
    """
    model = results.get("model")
    value = model.get(name) if isinstance(model, dict) else getattr(model, name, None)
    if value is None:
        raise ValueError(
            f"The deflection check reads {name!r} from the analysed model, which the analysis "
            "results do not include. Keep the model in the results and analyse with pycba "
            "(beamz9000's default engine)."
        )
    return value


def analysis_EI(results: Mapping) -> float:
    """
    Returns the bending stiffness that the analysis used, in N*mm**2. Raises a ValueError if
    it is not the same in every span, or if the model includes shear deformation, since the
    deflections could then not be scaled to another EI.
    """
    EIs = [float(EI) for EI in model_value(results, "EI")]
    if max(EIs) - min(EIs) > 1e-9 * max(EIs):
        raise ValueError(
            f"The analysis used a different EI in each span ({EIs}), so its deflections "
            "cannot be scaled to the member's EI."
        )
    model = results.get("model")
    GAv = model.get("GAv") if isinstance(model, dict) else getattr(model, "GAv", None)
    if GAv is not None:
        raise ValueError(
            "The analysis includes shear deformation, so its deflections cannot be scaled to "
            "the member's EI. Analyse without 'g' and 'a'."
        )
    # The models are in N and m or, without units, in the same units as the results
    return EIs[0] * (1.0 if results["units"] is None else 1e6)


def spans(results: Mapping) -> list[tuple[float, float, bool]]:
    """
    Returns (start, end, cantilever) for each span of the analysed model, in mm. An end
    span is a cantilever if its outer end has no vertical support.
    """
    m_to_mm = 1.0 if results["units"] is None else 1000.0
    nodes = [float(x) * m_to_mm for x in model_value(results, "node_locations")]
    restraints = list(model_value(results, "R"))
    free = [restraints[2 * i] == 0 for i in range(len(nodes))]
    n = len(nodes) - 1
    return [
        (nodes[i], nodes[i + 1], (i == 0 and free[0]) or (i == n - 1 and free[-1]))
        for i in range(n)
    ]


def span_deflections(results: Mapping, name: str) -> list[float]:
    """
    Returns the largest deflection magnitude in each span for the load combination (or
    case), 'name', in mm, as analysed. Uses results["arrays"]; for a single span, the
    'deflection' extremes are enough.
    """
    units = results["units"]
    to_mm = 1.0 if units is None else LENGTH_UNITS[units["deflection"]]
    x_to_mm = 1.0 if units is None else LENGTH_UNITS[units["x"]]
    member_spans = spans(results)
    arrays = results.get("arrays")
    if arrays is not None and name in arrays.get("deflection", {}):
        x = np.asarray(arrays["x"], dtype=float) * x_to_mm
        delta = np.abs(np.asarray(arrays["deflection"][name], dtype=float)) * to_mm
        margin = 1e-9 * member_spans[-1][1]
        return [
            float(delta[(x >= start - margin) & (x <= end + margin)].max())
            for start, end, _ in member_spans
        ]
    if "deflection" not in results or name not in results["deflection"]:
        raise ValueError(
            f"The analysis results do not include the deflection for {name!r}. Add "
            "'deflections' to the beam's 'results', with EI (or E and I) on the beam."
        )
    if len(member_spans) > 1:
        raise ValueError(
            "The deflection in each span of a multi-span beam needs the deflection arrays. "
            "Add 'arrays' to the beam's 'results'."
        )
    extremes = results["deflection"][name]
    return [max(abs(extremes["max"]), abs(extremes["min"])) * to_mm]


### The loads of the analysed beam, from the model in the results


def model_loads(results: Mapping) -> dict[str, list[list]]:
    """
    Returns the load matrix of each load case in the model in 'results' (pycba's
    [span, type, ...] lists), e.g. {'D': [[1, 1, 2000.0]], 'L': [[1, 2, 5000.0, 2.0]]}
    """
    model = results.get("model")
    if model is None or isinstance(model, dict) or not hasattr(model, "load_cases"):
        raise ValueError(
            "The analysis results do not include the live pycba model, so the loads on the "
            "beam are not known. Analyse the beam in this document (with the default pycba "
            "engine) rather than reading results from a file."
        )
    return {name: [list(load) for load in loads] for name, loads in model.load_cases.items()}


def point_load_cases(results: Mapping) -> list[str]:
    """
    Returns the load cases in 'results' that include a point load (pycba load type 2)
    """
    return [name for name, loads in model_loads(results).items() if any(l[1] == 2 for l in loads)]


def beam_from_model(results: Mapping) -> Any:
    """
    Returns an object with the 'nodes' and 'resolved_loads' of a beamz9000 Beam, built
    from the pycba model in 'results', for the glulam C_V (see shear_arrays and
    factored_total_loads). Lengths in m and forces in N, as the model's.
    """
    from types import SimpleNamespace

    model = results["model"]
    nodes = [float(x) for x in model.node_locations]
    loads = []
    for case, matrix in model_loads(results).items():
        for span, kind, *values in matrix:
            x0, x_end = nodes[span - 1], nodes[span]
            common = dict(case=case, angle=0.0)
            if kind == 1:
                loads.append(SimpleNamespace(kind="line", x1=x0, x2=x_end, mag1=values[0], mag2=values[0], **common))
            elif kind == 2:
                P, a = values[:2]
                loads.append(SimpleNamespace(kind="point", x1=x0 + a, mag1=P, **common))
            elif kind == 3:
                w, a, c = values[:3]
                loads.append(SimpleNamespace(kind="line", x1=x0 + a, x2=x0 + a + c, mag1=w, mag2=w, **common))
            elif kind == 4:
                M, a = values[:2]
                loads.append(SimpleNamespace(kind="moment", x1=x0 + a, mag1=M, **common))
            elif kind == 5:
                w1, w2 = values[:2]
                a, c = (values[2], values[3]) if len(values) >= 4 else (0.0, x_end - x0)
                loads.append(SimpleNamespace(kind="line", x1=x0 + a, x2=x0 + a + c, mag1=w1, mag2=w2, **common))
            else:
                raise ValueError(f"Load type {kind} in case {case!r} is not supported for the glulam C_V")
    return SimpleNamespace(nodes=nodes, resolved_loads=loads)
