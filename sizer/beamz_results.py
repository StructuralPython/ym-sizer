"""
Functions for reading factored demands out of beamz9000 analysis results.

The results are what the ymprint `_beam` block puts in the document's variables, or the
BeamResults that `beam.analyze()` returns in Python (beamz9000 0.17 or later), or its
`to_dict()`. Reactions are one entry per support, in order (beamz9000 0.13 or later). This
module does not import beamz9000.

All demands are returned in N and N*mm, as dicts keyed by load combination name.
"""

import math
from collections.abc import Mapping
from typing import Optional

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
            "analysis_results must be beamz9000 results (the `_beam` block's variable or "
            f"beam.analyze()), not {type(results).__name__}. Convert an AnalysisResult with "
            "beamz9000.results.results_dict(beam, result)."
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


def factored_bearings(
    results: Mapping, combos: Optional[list[str]] = None
) -> dict[str, float]:
    """
    Returns the largest upward support reaction (over all supports) for each load
    combination, in N. Uplift reactions do not cause bearing so they are ignored.
    """
    names = select_combos(results, combos)
    factor = force_factor(results)
    supports = supports_of(results)
    return {
        name: max([0.0, *(support[name]["Fy"] for support in supports)]) * factor
        for name in names
    }


def combo_cases(results: Mapping, name: str) -> list[str]:
    """
    Returns the load cases in the load combination, 'name', which are read from the
    analysed model in 'results' (or its exported JSON data). If 'name' is a load case then
    it is the only one.
    """
    if name in results["cases"]:
        return [name]
    model = results.get("model")
    exported = isinstance(model, dict)
    load_combos = model.get("load_combos") if exported else getattr(model, "load_combos", None)
    if not load_combos or name not in load_combos:
        raise ValueError(
            f"The load cases in {name!r} are not known because the analysis results do not "
            "include their 'model'. Keep the model in the results or provide K_D."
        )
    combo = load_combos[name]
    factors = combo["factors"] if exported else combo.factors
    return [case for case, factor in factors.items() if factor]


def total_load(results: Mapping, case: str, direction: str) -> float:
    """
    Returns the magnitude of the total load in 'case', taken as the sum of its reactions,
    in the units of 'results'.

    'direction': one of {'Fy', 'Fx'}, transverse to or along the member
    """
    return abs(sum(support[case][direction] for support in supports_of(results)))


def supports_of(results: Mapping) -> list:
    """
    Returns the reactions at each support, in order: {case or combination: {Fy, Mz, Fx}}
    """
    reactions = results["reactions"]
    if "by_node" not in reactions:
        raise ValueError(
            "The reactions are not in the form of beamz9000 0.13 or later (a 'by_node' list "
            "with one entry per support). Analyse the beam again with a current beamz9000."
        )
    return list(reactions["by_node"])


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
