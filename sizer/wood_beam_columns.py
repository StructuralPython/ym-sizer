import functools
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, ClassVar, Optional

import numpy as np
import yaml

from sizer import DATA_DIR, beamz_results, glulam, lumber_ewp
from sizer.factors import CustomFactor, Evaluation, FactorError, factors_for
from sizer.section_calcs import area_rect, calculate_EI, moi_rect

# The check each specified strength is used in, and the CSA O86 factors of that check that
# a custom factor in 'replace' mode may take the place of
CHECKS = {"moment": "f_b", "shear": "f_v", "compression": "f_c", "bearing": "f_cp"}
REPLACEABLE = {
    "moment": ("K_Zb", "K_L"),
    "shear": ("K_Zv",),
    "compression": ("K_Zc",),
    "bearing": ("K_B", "K_Zcp"),
}
GENERAL_FACTORS = ("K_D", "K_H", "K_S", "K_T")

# The CSA O86 clause that each factor is calculated to in sizer.lumber_ewp, with ewp=False
# and ewp=True
O86_ORIGINS = {
    "K_Zb": ("CSA O86 cl. 6.4.5.1", "CSA O86 cl. 6.4.5.3"),
    "K_Zv": ("CSA O86 cl. 6.4.5.1", "CSA O86 cl. 6.4.5.3"),
    "K_L": ("CSA O86 cl. 6.5.3.2", "CSA O86 cl. 6.5.3.2"),
    "K_Zc": ("CSA O86 cl. 6.5.5", "CSA O86 cl. 7.5.8"),
    "K_C": ("CSA O86 cl. 6.5.5", "CSA O86 cl. 6.5.5"),
    "K_B": ("CSA O86 cl. 6.5.6.5", "CSA O86 cl. 6.5.6.5"),
    "K_Zcp": ("CSA O86 cl. 6.5.6.4", "CSA O86 cl. 6.5.6.4"),
    "K_built_up": ("CSA O86 cl. 6.5.5", "CSA O86 cl. 6.5.5"),
}


@dataclass(frozen=True)
class FactorRecord:
    """
    One modification factor used in a resistance, kept for review.

    'mode': 'O86' (calculated to CSA O86), 'input' (given to the member), 'replace' (a
        custom factor used instead of the O86 factor of the same name) or 'multiply' (a
        custom factor that multiplies the specified strength)
    'origin': the CSA O86 clause, 'input', or the custom factor's source
    'formula': the custom factor's formula as stored, 'when': the condition of the case used
    'substituted': the formula with the values put in
    'replaced': the O86 value that a 'replace' factor took the place of
    """

    name: str
    value: float
    mode: str
    origin: Optional[str] = None
    formula: Optional[str] = None
    substituted: Optional[str] = None
    when: Optional[str] = None
    replaced: Optional[float] = None
    note: Optional[str] = None


@dataclass(kw_only=True)
class WoodBeamColumn:
    """
    A class to describe a rectangular wood member subject to strong-axis bending, shear,
    axial compression, and bearing, designed to CSA O86. Intended to be subclassed
    for specific products (e.g. lumber, EWP, glulam).

    All values are plain numbers in N, mm, and MPa. Demands are converted to N and N*mm
    from the units stated in 'analysis_results'. Tension is positive (as in beamz9000), so
    factored compressive loads are negative. Resistances and DCRs are always positive.

    'analysis_results': beamz9000 results: the variable populated by the ymprint `_beam`
        block, or in Python the BeamResults of `beam.analyze()` (beamz9000 0.17 or later)
        or its `to_dict()`. Reactions keyed by support label (beamz9000 before 0.13) are
        also read. Must include 'axial' for the axial and interaction checks, and
        'model' to calculate K_D.
    'L': overall member length
    'f_b', 'f_v', 'f_c', 'f_cp': specified strengths in bending, longitudinal shear,
        compression parallel to grain, and compression perpendicular to grain
    'E_05': 5th percentile elastic modulus
    'b', 'd', 'E': width, depth (in the plane of bending), and mean elastic modulus.
        Required unless 'EI', 'M_r', and 'V_r' are provided. The size factors assume d >= b.
    'EI': strong-axis bending stiffness (e.g. for composite members). If None, it is
        calculated from 'b', 'd', and 'E'. If provided, it is used for the Euler buckling
        load.
    'M_r', 'V_r', 'Q_r': published factored resistances FOR K_D = 1.0 (e.g. for composite
        members), used instead of calculating them. They are adjusted by K_D only.
    'L_b_published': bearing length that the published 'Q_r' is for. If provided, 'Q_r' is
        reduced in proportion for a shorter 'L_b'.
    'f_c': if None, P_r is not applicable and the member must not have any axial load
    'L_u': laterally unsupported length for bending. If None, K_L = 1.0.
    'L_x', 'L_y': unsupported lengths for buckling about each axis (default = L)
    'k_x', 'k_y': effective length factors
    'L_b': bearing length at the supports
    'f_cp_support': specified strength in compression perpendicular to grain of the
        material that the member bears on (e.g. 5.3 MPa for an S-P-F No. 1/No. 2 top plate
        under a PSL beam). Bearing is then checked on the member and on the support, and
        the lesser Q_r governs. If None, only the member's 'f_cp' is used. The support's
        Q_r uses the member's b, L_b, K_S and K_T and none of its custom factors.
    'sustained_cases', 'transient_cases', 'short_term_cases': names of the load cases in
        'analysis_results' that are of long-term (e.g. dead), standard-term (e.g. live and
        snow), and short-term (e.g. wind and earthquake) duration. Used to calculate K_D for
        each load combination, so every load case in the combinations must be listed.
        Any short-term load in a combination, including a companion load, gives K_D = 1.15.
        It is the engineer's responsibility to also include the combination without the
        short-term load.
    'K_D': load duration factor. If provided, it is used for every load combination
        instead of being calculated.
    'K_H', 'K_S', 'K_T': system, service, and treatment factors. One value of each is
        applied to every strength.
    'ewp': if True, the lumber size factors are not used
    'combos': the load combinations to check (default = all force combinations)
    'custom_factors': manufacturer or situation-specific modification factors (see
        sizer/factors.py): a grade record from a data file (its 'factors' are used), or a
        list of CustomFactors or of factor mappings. A factor for f_b, f_v, f_c or f_cp is
        applied in the moment, shear, compression or bearing resistance. Factors for other
        strengths (e.g. f_t, f_b_flat) are kept in 'inapplicable_factors' and not applied.
        Custom factors cannot be used with a published M_r, V_r or Q_r.
    'mr_tol', 'vr_tol', 'pr_tol', 'qr_tol', 'interaction_tol': the tolerance on the
        moment, shear, compression, bearing, and interaction checks in passes(): a check
        passes if its DCR is at most 1 + tolerance (e.g. mr_tol = 0.05 passes
        M_f / M_r = 1.035). A negative tolerance tightens the check (e.g. mr_tol = -0.1
        requires M_f / M_r <= 0.90), which is useful early in design. Default 0.0.
    'live_deflection_combos', 'total_deflection_combos': the deflection combinations (or
        load cases) in 'analysis_results' for live and total load, e.g. ['S'] and ['D+S'].
        If neither is given, deflection is not checked.
    'live_deflection_limit', 'total_deflection_limit': n in the limit L/n (default 360 for
        live load and 240 for total load). A cantilever is limited to 2L/n.
    'deflection_tol': the tolerance on the deflection check, as for the others

    Deflection: the analysis results must include the deflections (analysed with pycba,
    with EI on the beam and without shear deformation) and the model. They are scaled by
    the EI of the analysis over the member's EI, so the analysis can use any EI, and each
    span is checked against its own length. 'deflection_table()' gives every span.

    'passes()' runs every check that the attributes support and returns True if they all
    pass; 'check_results()' gives the governing DCR of each.

    After a resistance is calculated, 'factors[check][combo][name]' holds a FactorRecord for
    every modification factor used ('check' is one of 'moment', 'shear', 'compression',
    'bearing'), and 'factor_table(check)' gives them as a table.
    """

    analysis_results: Mapping
    L: float
    f_b: Optional[float] = None
    f_v: Optional[float] = None
    f_c: Optional[float] = None
    f_cp: Optional[float] = None
    E_05: Optional[float] = None
    b: Optional[float] = None
    d: Optional[float] = None
    E: Optional[float] = None
    EI: Optional[float] = None
    M_r: Optional[float] = None
    V_r: Optional[float] = None
    Q_r: Optional[float] = None
    L_b_published: Optional[float] = None
    L_u: Optional[float] = None
    L_x: Optional[float] = None
    L_y: Optional[float] = None
    k_x: float = 1.0
    k_y: float = 1.0
    L_b: Optional[float] = None
    f_cp_support: Optional[float] = None
    sustained_cases: list[str] = field(default_factory=list)
    transient_cases: list[str] = field(default_factory=list)
    short_term_cases: list[str] = field(default_factory=list)
    K_D: Optional[float] = None
    K_H: float = 1.0
    K_S: float = 1.0
    K_T: float = 1.0
    phi_b: float = 0.9
    phi_v: float = 0.9
    phi_c: float = 0.8
    phi_cp: float = 0.8
    ewp: bool = False
    combos: Optional[list[str]] = None
    tag: Optional[str] = None
    custom_factors: Any = None
    mr_tol: float = 0.0
    vr_tol: float = 0.0
    pr_tol: float = 0.0
    qr_tol: float = 0.0
    interaction_tol: float = 0.0
    live_deflection_combos: Optional[list[str]] = None
    total_deflection_combos: Optional[list[str]] = None
    live_deflection_limit: float = 360.0
    total_deflection_limit: float = 240.0
    deflection_tol: float = 0.0
    factors: dict = field(init=False, default_factory=dict, repr=False, compare=False)
    inapplicable_factors: list = field(init=False, default_factory=list, repr=False, compare=False)

    # The strength each check uses, the O86 factors in each check that a custom factor in
    # 'replace' mode may take the place of, and where factors other than those of
    # O86_ORIGINS come from. Subclasses change these.
    checks: ClassVar[dict[str, str]] = CHECKS
    replaceable_factors: ClassVar[dict[str, tuple[str, ...]]] = REPLACEABLE
    origins: ClassVar[dict[str, str]] = {}

    def __post_init__(self):
        self.custom_factors = factors_for(self.custom_factors)
        self.inapplicable_factors = [
            f for f in self.custom_factors if self.check_of(f.strength) is None
        ]
        published = {"moment": self.M_r, "shear": self.V_r, "bearing": self.Q_r}
        REPLACEABLE = self.replaceable_factors
        for factor in self.custom_factors:
            check = self.check_of(factor.strength)
            if check is None:
                continue
            if published.get(check) is not None:
                raise FactorError(
                    f"Custom factor {factor.name!r} modifies {factor.strength}, but a published "
                    f"resistance is given for the {check} check"
                )
            if factor.mode == "replace" and factor.name not in REPLACEABLE[check]:
                raise FactorError(
                    f"Custom factor {factor.name!r} replaces a factor that the {check} check does "
                    f"not use; it can replace {list(REPLACEABLE[check])}, or use mode: multiply"
                )
            if factor.mode == "multiply" and factor.name in GENERAL_FACTORS + REPLACEABLE[check]:
                raise FactorError(
                    f"Custom factor {factor.name!r} has the name of a factor the {check} check "
                    "already uses; give it another name, or use mode: replace"
                )
        for limit in ("live_deflection_limit", "total_deflection_limit"):
            if getattr(self, limit) <= 0:
                raise ValueError(f"{limit} must be more than 0.")
        for tolerance_name, _ in self.capacity_checks.values():
            if getattr(self, tolerance_name) <= -1:
                raise ValueError(f"{tolerance_name} must be more than -1.")
        if self.EI is None:
            require_values("EI", b=self.b, d=self.d, E=self.E)
        if self.M_r is None:
            require_values("M_r", b=self.b, d=self.d, E=self.E, f_b=self.f_b)
        if self.V_r is None:
            require_values("V_r", b=self.b, d=self.d, f_v=self.f_v)

    # Section properties

    def area(self) -> float:
        """
        Returns the gross cross-sectional area
        """
        require_values("area", b=self.b, d=self.d)
        return area_rect(self.b, self.d)

    def moment_of_inertia(self, axis: str) -> float:
        """
        Returns the moment of inertia of the gross b x d section (not of 'EI')

        axis: One of {'x', 'y'}
        """
        require_values("moment of inertia", b=self.b, d=self.d)
        if axis.lower() not in ("x", "y"):
            raise ValueError("Axis argument must be one of {'x', 'y'}.")
        elif axis.lower() == "x":
            return moi_rect(self.b, self.d)
        else:
            return moi_rect(self.d, self.b)

    def bending_stiffness(self) -> float:
        """
        Returns 'EI' if it was provided, otherwise E * I_x of the b x d section
        """
        if self.EI is not None:
            return self.EI
        return calculate_EI(self.b, self.d, self.E)

    # Resistances, keyed by load combination (because K_D is)

    def load_duration_factors(self) -> dict[str, float]:
        """
        Returns K_D for each load combination: 'K_D' if it was provided, otherwise
        calculated from the total sustained and transient loads in the reactions
        """
        if self.K_D is not None:
            return dict.fromkeys(
                beamz_results.select_combos(self.analysis_results, self.combos), self.K_D
            )
        return beamz_results.load_duration_factors(
            self.analysis_results,
            self.sustained_cases,
            self.transient_cases,
            self.short_term_cases,
            self.combos,
        )

    def factored_moment_resistances(self) -> dict[str, float]:
        """
        Returns M_r about the strong axis for each load combination, in N*mm
        """
        if self.M_r is not None:
            return self._published("moment", self.M_r)
        return self._calculate(
            "moment",
            lumber_ewp.moment_resistance_details,
            b=self.b,
            d=self.d,
            f_b=self.f_b,
            E=self.E,
            K_H=self.K_H,
            K_S=self.K_S,
            K_T=self.K_T,
            phi=self.phi_b,
            L_u=self.L_u,
            ewp=self.ewp,
        )

    def factored_shear_resistances(self) -> dict[str, float]:
        """
        Returns V_r for each load combination, in N
        """
        if self.V_r is not None:
            return self._published("shear", self.V_r)
        return self._calculate(
            "shear",
            lumber_ewp.shear_resistance_details,
            b=self.b,
            d=self.d,
            f_v=self.f_v,
            K_H=self.K_H,
            K_S=self.K_S,
            K_T=self.K_T,
            phi=self.phi_v,
            ewp=self.ewp,
        )

    def factored_compressive_resistances(self) -> dict[str, float]:
        """
        Returns P_r about the governing axis for each load combination, in N
        """
        require_values("P_r", b=self.b, d=self.d, f_c=self.f_c, E_05=self.E_05)
        return self._calculate(
            "compression",
            lumber_ewp.compressive_resistance_details,
            b=self.b,
            d=self.d,
            f_c=self.f_c,
            E_05=self.E_05,
            L=self.L,
            L_x=default_length(self.L_x, self.L),
            L_y=default_length(self.L_y, self.L),
            k_x=self.k_x,
            k_y=self.k_y,
            K_H=self.K_H,
            K_S=self.K_S,
            K_T=self.K_T,
            phi=self.phi_c,
            ewp=self.ewp,
        )

    def factored_bearing_resistances(self) -> dict[str, float]:
        """
        Returns Q_r at the supports for each load combination, in N. K_H does not apply to
        compression perpendicular to grain.

        With 'f_cp_support', Q_r is the lesser of the member's and the support's, and
        self.factors["bearing"] records the governing one, with the strength it used as
        'f_cp' (see bearing_governed_by()).
        """
        if self.f_cp_support is not None and self.Q_r is None and self.f_cp is None:
            return self._support_bearing_resistances()
        member = self._member_bearing_resistances()
        if self.f_cp_support is None:
            return member
        member_records = self.factors["bearing"]
        support = self._support_bearing_resistances()
        support_records = self.factors["bearing"]
        resistances, records = {}, {}
        for combo in member:
            if support[combo] < member[combo]:
                resistances[combo], records[combo] = support[combo], support_records[combo]
            else:
                resistances[combo] = member[combo]
                strength = self._strength_record("member")
                records[combo] = {strength.name: strength, **member_records[combo]}
        self.factors["bearing"] = records
        return resistances

    def bearing_governed_by(self) -> dict[str, str]:
        """
        Returns 'member' or 'support' for each load combination: the material whose
        bearing resistance governs. Always 'member' without 'f_cp_support'.
        """
        self.factored_bearing_resistances()
        return {
            combo: "support"
            if any(r.origin == "supporting material" for r in records.values())
            else "member"
            for combo, records in self.factors["bearing"].items()
        }

    def _member_bearing_resistances(self) -> dict[str, float]:
        """
        Returns the member's own Q_r for each load combination, in N
        """
        if self.Q_r is not None:
            return self._published(
                "bearing",
                lumber_ewp.calc_Qr_from_published(self.Q_r, self.L_b_published, self.L_b),
            )
        require_values("Q_r", b=self.b, L_b=self.L_b, f_cp=self.f_cp)
        return self._calculate(
            "bearing",
            lumber_ewp.perp_compressive_resistance_details,
            b=self.b,
            d=self.L_b,
            f_cp=self.f_cp,
            K_H=1.0,
            K_S=self.K_S,
            K_T=self.K_T,
            phi=self.phi_cp,
            ewp=self.ewp,
            L_b=self.L_b,
        )

    def _support_bearing_resistances(self) -> dict[str, float]:
        """
        Returns the Q_r of the supporting material under the bearing for each load
        combination, in N, with O86 factors only (the member's custom factors are for the
        member's material), and records its factors in self.factors["bearing"]
        """
        require_values("Q_r of the support", b=self.b, L_b=self.L_b)
        resistances, records = {}, {}
        strength = self._strength_record("support")
        for combo, K_D in self.load_duration_factors().items():
            resistance, used = lumber_ewp.perp_compressive_resistance_details(
                b=self.b, d=self.L_b, f_cp=self.f_cp_support, K_D=K_D, K_H=1.0,
                K_S=self.K_S, K_T=self.K_T, phi=self.phi_cp, ewp=self.ewp, L_b=self.L_b,
            )
            resistances[combo] = resistance
            records[combo] = {
                "f_cp": strength,
                **{n: self._record("bearing", n, v, None, None) for n, v in used.items()},
            }
        self.factors["bearing"] = records
        return resistances

    def _strength_record(self, material: str) -> FactorRecord:
        """
        Returns the record of the f_cp used in bearing: the 'member' or 'support' strength
        """
        if material == "support":
            return FactorRecord(
                "f_cp", self.f_cp_support, "input", "supporting material",
                note="f_cp of the supporting material"
                + (" (the member's f_cp is not given)" if self.f_cp is None and self.Q_r is None else " governs"),
            )
        if self.Q_r is not None:
            return FactorRecord(
                "Q_r", self.Q_r, "input", "member",
                note=f"the member's published Q_r governs over f_cp = {self.f_cp_support} of the support",
            )
        return FactorRecord(
            "f_cp", self.f_cp, "input", "member",
            note=f"f_cp of the member governs over {self.f_cp_support} of the support",
        )

    # Modification factors

    def check_of(self, strength: str) -> Optional[str]:
        """
        Returns the check that 'strength' is used in, or None
        """
        for check, used in self.checks.items():
            if used == strength:
                return check
        return None

    def _calculate(
        self,
        check: str,
        details: Callable,
        per_combo: Optional[dict[str, dict]] = None,
        **kwargs,
    ) -> dict[str, float]:
        """
        Returns the resistance from 'details' (a *_details function of sizer.lumber_ewp or
        sizer.glulam) for each load combination, with the custom factors for 'check'
        applied, and records every factor used in self.factors[check]

        'per_combo': arguments of 'details' that differ by load combination
        'kwargs': the arguments that do not; K_D, overrides, and multipliers are added
        """
        resistances, records = {}, {}
        for combo, K_D in self.load_duration_factors().items():
            args = {**kwargs, **(per_combo or {}).get(combo, {})}
            custom = self._evaluate_custom(check, K_D, args["K_H"])
            overrides = {n: e.value for n, (f, e) in custom.items() if f.mode == "replace"}
            multipliers = {n: e.value for n, (f, e) in custom.items() if f.mode == "multiply"}
            resistance, used = details(
                K_D=K_D, overrides=overrides, multipliers=multipliers, **args
            )
            o86 = details(K_D=K_D, multipliers=multipliers, **args)[1] if overrides else used
            resistances[combo] = resistance
            records[combo] = {
                name: self._record(check, name, value, custom.get(name), o86.get(name))
                for name, value in used.items()
            }
        self.factors[check] = records
        return resistances

    def _published(self, check: str, resistance: float) -> dict[str, float]:
        """
        Returns a published resistance (for K_D = 1.0) scaled by K_D for each load
        combination, and records K_D in self.factors[check]
        """
        K_Ds = self.load_duration_factors()
        self.factors[check] = {
            combo: {
                "K_D": FactorRecord(
                    "K_D", K_D, *self._general_origin("K_D"),
                    note="on the published resistance (for K_D = 1.0)",
                )
            }
            for combo, K_D in K_Ds.items()
        }
        return scale_by_KD(resistance, K_Ds)

    def member_variables(self, K_D: Optional[float] = None, K_H: Optional[float] = None) -> dict:
        """
        Returns the values of the member variables that custom factor formulas may use
        (sizer.factors.VARIABLES)
        """
        return {
            "b": self.b,
            "d": self.d,
            "t": self.b,
            "L": self.L,
            "L_u": self.L_u,
            "L_x": default_length(self.L_x, self.L),
            "L_y": default_length(self.L_y, self.L),
            "L_b": self.L_b,
            "K_D": K_D,
            "K_H": self.K_H if K_H is None else K_H,
            "K_S": self.K_S,
            "K_T": self.K_T,
        }

    def _evaluate_custom(
        self, check: str, K_D: float, K_H: float
    ) -> dict[str, tuple[CustomFactor, Evaluation]]:
        """
        Returns {name: (factor, evaluation)} for the custom factors that apply to 'check'
        """
        variables = self.member_variables(K_D, K_H)
        out = {}
        for factor in self.custom_factors:
            if self.check_of(factor.strength) == check:
                try:
                    out[factor.name] = (factor, factor.evaluate(**variables))
                except FactorError as error:
                    raise FactorError(f"Custom factor {factor.name!r} ({check}): {error}") from None
        return out

    def _general_origin(self, name: str) -> tuple[str, str]:
        """
        Returns (mode, origin) of K_D, K_H, K_S or K_T
        """
        if name == "K_D" and self.K_D is None:
            return "O86", "CSA O86 cl. 5.3.2"
        return "input", "input"

    def _record(
        self,
        check: str,
        name: str,
        value: float,
        custom: Optional[tuple[CustomFactor, Evaluation]],
        o86_value: Optional[float],
    ) -> FactorRecord:
        """
        Returns the FactorRecord of one factor used in 'check'
        """
        if custom is not None:
            factor, evaluation = custom
            return FactorRecord(
                name,
                value,
                factor.mode,
                factor.source,
                evaluation.formula,
                evaluation.substituted,
                evaluation.when,
                o86_value if factor.mode == "replace" else None,
                factor.note,
            )
        if name in GENERAL_FACTORS:
            if check == "bearing" and name == "K_H":
                return FactorRecord(
                    name, value, "O86", "CSA O86",
                    note="not applied to bearing",
                )
            return FactorRecord(name, value, *self._general_origin(name))
        return FactorRecord(name, value, "O86", self.o86_origin(name))

    def o86_origin(self, name: str) -> str:
        """
        Returns the CSA O86 clause that the factor 'name' is calculated to
        """
        if name in self.origins:
            return self.origins[name]
        if name in O86_ORIGINS:
            return O86_ORIGINS[name][self.ewp]
        return "CSA O86"

    def factor_table(self, check: str, combo: Optional[str] = None, decimals: int = 3):
        """
        Returns a pandas DataFrame of the modification factors used in 'check' (one of
        'moment', 'shear', 'compression', 'bearing', and 'negative_moment' for glulam) for
        the load combination 'combo' (default = the one with the largest DCR for that
        check). Use it as a `_table` in a
        ymprint document, or print it in Python.

        Columns: Factor, Value, Applied as, Source, Calculation. A custom factor's note is
        not shown; it is in member.factors[check][combo][name].note.
        """
        try:
            import pandas as pd
        except ImportError:
            raise ImportError(
                "factor_table() needs pandas: install it in the Python environment "
                "(e.g. `pip install pandas`), or read member.factors directly"
            ) from None
        if check not in self.checks:
            raise ValueError(f"check must be one of {list(self.checks)}, not {check!r}")
        # The DCRs calculate the resistance that the check uses, which records its factors
        dcrs = getattr(self, f"{check}_dcrs")()
        if combo is None:
            combo = beamz_results.governing_dcr(dcrs)[0]
        records = self.factors.get(check)
        if not records:
            raise ValueError(f"No factors were used in the {check} check for this member")
        if combo not in records:
            raise ValueError(f"{combo!r} is not one of the load combinations {list(records)}")
        rows = []
        for record in records[combo].values():
            if record.mode == "replace":
                applied = f"replaces {record.replaced:.{decimals}f}"
            elif record.mode == "multiply":
                applied = f"multiplies {self.checks[check]}"
            else:
                applied = record.mode
            calculation = record.substituted or ""
            if record.when:
                calculation = f"{calculation}  (where {record.when})"
            if record.note and record.mode not in ("replace", "multiply"):
                calculation = f"{calculation}  {record.note}".strip()
            rows.append(
                {
                    "Factor": record.name,
                    "Value": round(record.value, decimals),
                    "Applied as": applied,
                    "Source": record.origin or "",
                    "Calculation": calculation,
                }
            )
        return pd.DataFrame(rows, columns=["Factor", "Value", "Applied as", "Source", "Calculation"])

    def critical_buckling_load(self) -> float:
        """
        Returns the Euler buckling load, P_E, in the plane of bending, in N
        """
        require_values("P_E", E=self.E, E_05=self.E_05)
        return lumber_ewp.calc_PE(
            self.E_05,
            self.bending_stiffness() / self.E,
            default_length(self.L_x, self.L),
            self.k_x,
            self.K_S,
            self.K_T,
        )

    # Demands, keyed by load combination

    def factored_moments(self) -> dict[str, float]:
        """
        Returns the largest moment magnitude in each load combination, in N*mm
        """
        return beamz_results.factored_moments(self.analysis_results, self.combos)

    def factored_shears(self) -> dict[str, float]:
        """
        Returns the largest shear magnitude in each load combination, in N
        """
        return beamz_results.factored_shears(self.analysis_results, self.combos)

    def factored_compressions(self) -> dict[str, float]:
        """
        Returns the largest compression in each load combination, in N (NEGATIVE or 0)
        """
        return beamz_results.factored_compressions(self.analysis_results, self.combos)

    def factored_tensions(self) -> dict[str, float]:
        """
        Returns the largest tension in each load combination, in N (positive or 0)
        """
        return beamz_results.factored_tensions(self.analysis_results, self.combos)

    def factored_bearings(self) -> dict[str, float]:
        """
        Returns the largest support reaction in each load combination, in N
        """
        return beamz_results.factored_bearings(self.analysis_results, self.combos)

    # Demand/capacity ratios, keyed by load combination

    def moment_dcrs(self) -> dict[str, float]:
        """
        Returns M_f / M_r for each load combination
        """
        return beamz_results.calculate_dcrs(
            self.factored_moments(), self.factored_moment_resistances()
        )

    def shear_dcrs(self) -> dict[str, float]:
        """
        Returns V_f / V_r for each load combination
        """
        return beamz_results.calculate_dcrs(
            self.factored_shears(), self.factored_shear_resistances()
        )

    def compression_dcrs(self) -> dict[str, float]:
        """
        Returns P_f / P_r for each load combination (0.0 where there is no compression)
        """
        if self.f_c is None:
            return calculate_dcrs_without_axial(
                self.factored_compressions(),
                self.factored_tensions(),
                dict.fromkeys(self.factored_compressions(), 0.0),
            )
        return beamz_results.calculate_dcrs(
            self.factored_compressions(), self.factored_compressive_resistances()
        )

    def bearing_dcrs(self) -> dict[str, float]:
        """
        Returns Q_f / Q_r at the most heavily loaded support for each load combination
        """
        return beamz_results.calculate_dcrs(
            self.factored_bearings(), self.factored_bearing_resistances()
        )

    def interaction_dcrs(self) -> dict[str, float]:
        """
        Returns the combined bending and axial compression ratio for each load combination.
        Raises NotImplementedError if any of the combinations cause tension.
        If P_r is not applicable ('f_c' is None) then there must not be any axial load, and
        the ratio is M_f / M_r.
        """
        if self.f_c is None:
            return calculate_dcrs_without_axial(
                self.factored_compressions(), self.factored_tensions(), self.moment_dcrs()
            )
        return calculate_interaction_dcrs(
            self.factored_compressions(),
            self.factored_tensions(),
            self.factored_moments(),
            self.factored_compressive_resistances(),
            self.factored_moment_resistances(),
            self.critical_buckling_load(),
        )

    # Deflection

    def deflection_table(self):
        """
        Returns a pandas DataFrame of the deflection in each span for each of the live and
        total deflection combinations, scaled to the member's EI, with its limit (L/n, or
        2L/n for a cantilever) and ratio
        """
        import pandas as pd

        scale = beamz_results.analysis_EI(self.analysis_results) / self.bending_stiffness()
        member_spans = beamz_results.spans(self.analysis_results)
        rows = []
        for load, combos, n in (
            ("live", self.live_deflection_combos or [], self.live_deflection_limit),
            ("total", self.total_deflection_combos or [], self.total_deflection_limit),
        ):
            for combo in combos:
                deltas = beamz_results.span_deflections(self.analysis_results, combo)
                for i, ((start, end, cantilever), delta) in enumerate(zip(member_spans, deltas)):
                    length = (end - start) * (2 if cantilever else 1)
                    allowed = length / n
                    rows.append({
                        "Combo": combo,
                        "Load": load,
                        "Span": i + 1,
                        "Cantilever": cantilever,
                        "Length": end - start,
                        "Limit": f"{'2L' if cantilever else 'L'}/{n:g}",
                        "Allowed": allowed,
                        "Deflection": delta * scale,
                        "Ratio": delta * scale / allowed,
                    })
        columns = ["Combo", "Load", "Span", "Cantilever", "Length", "Limit", "Allowed",
                   "Deflection", "Ratio"]
        return pd.DataFrame(rows, columns=columns)

    def deflection_dcrs(self) -> dict[str, float]:
        """
        Returns the deflection / allowed deflection of the critical span for each live and
        total deflection combination (a combination in both takes the larger ratio)
        """
        table = self.deflection_table()
        if table.empty:
            raise ValueError(
                "Give 'live_deflection_combos' or 'total_deflection_combos' to check deflection."
            )
        return {combo: float(ratio) for combo, ratio in table.groupby("Combo", sort=False)["Ratio"].max().items()}

    # Passing the checks

    # check -> (tolerance attribute, DCR method)
    capacity_checks: ClassVar[dict[str, tuple[str, str]]] = {
        "moment": ("mr_tol", "moment_dcrs"),
        "shear": ("vr_tol", "shear_dcrs"),
        "compression": ("pr_tol", "compression_dcrs"),
        "bearing": ("qr_tol", "bearing_dcrs"),
        "interaction": ("interaction_tol", "interaction_dcrs"),
        "deflection": ("deflection_tol", "deflection_dcrs"),
    }

    def supported_checks(self) -> list[str]:
        """
        Returns the checks that the attributes and 'analysis_results' support:
            moment, shear: always (the attributes for them are required)
            compression: if 'analysis_results' include axial results, and either 'f_c' is
                None (the check then confirms there is no axial load) or 'b', 'd', 'f_c'
                and 'E_05' are provided
            interaction: as for compression, with 'f_c' and 'E' provided
            bearing: if 'Q_r' is provided, or 'b', 'L_b' and 'f_cp' or 'f_cp_support'
            deflection: if 'live_deflection_combos' or 'total_deflection_combos' is given
        """
        checks = ["moment", "shear"]
        if "axial" in self.analysis_results:
            P_r_data = all(v is not None for v in (self.b, self.d, self.f_c, self.E_05))
            if self.f_c is None or P_r_data:
                checks.append("compression")
            if P_r_data and self.E is not None:
                checks.append("interaction")
        f_cp = self.f_cp if self.f_cp is not None else self.f_cp_support
        if self.Q_r is not None or all(v is not None for v in (self.b, self.L_b, f_cp)):
            checks.append("bearing")
        if self.live_deflection_combos or self.total_deflection_combos:
            checks.append("deflection")
        return checks

    def check_results(self) -> dict[str, dict]:
        """
        Runs each of supported_checks() and returns, for each, a dict of:
            'combo': the governing load combination
            'dcr': its demand/capacity ratio
            'tolerance': the check's tolerance (e.g. 'mr_tol')
            'passes': True if 'dcr' <= 1 + 'tolerance'
        """
        results = {}
        for check in self.supported_checks():
            tolerance_name, dcrs_method = self.capacity_checks[check]
            tolerance = getattr(self, tolerance_name)
            combo, dcr = beamz_results.governing_dcr(getattr(self, dcrs_method)())
            results[check] = {
                "combo": combo,
                "dcr": dcr,
                "tolerance": tolerance,
                "passes": dcr <= 1.0 + tolerance,
            }
        return results

    def passes(self) -> bool:
        """
        Returns True if every check that the attributes support passes for the current
        section, within its tolerance, in every load combination; False otherwise.
        See supported_checks() and check_results().
        """
        return all(result["passes"] for result in self.check_results().values())

    def governing_dcrs(self) -> dict[str, tuple[str, float]]:
        """
        Returns the governing (load combination, DCR) for each of the checks
        """
        return {
            "moment": beamz_results.governing_dcr(self.moment_dcrs()),
            "shear": beamz_results.governing_dcr(self.shear_dcrs()),
            "compression": beamz_results.governing_dcr(self.compression_dcrs()),
            "bearing": beamz_results.governing_dcr(self.bearing_dcrs()),
            "interaction": beamz_results.governing_dcr(self.interaction_dcrs()),
        }


def require_values(purpose: str, **values: Optional[float]) -> None:
    """
    Raises a ValueError naming any of 'values' that are None, which are needed to
    calculate 'purpose'.
    """
    missing = [name for name, value in values.items() if value is None]
    if missing:
        raise ValueError(f"{', '.join(missing)} must be provided to calculate {purpose}.")


def scale_by_KD(resistance: float, K_Ds: dict[str, float]) -> dict[str, float]:
    """
    Returns 'resistance', a factored resistance for K_D = 1.0, adjusted to the K_D of
    each load combination
    """
    return {name: resistance * K_D for name, K_D in K_Ds.items()}


def calculate_dcrs_without_axial(
    compressions: dict[str, float], tensions: dict[str, float], dcrs: dict[str, float]
) -> dict[str, float]:
    """
    Returns 'dcrs' for a member without an axial resistance, after checking that none of
    the load combinations cause axial load
    """
    loaded = [name for name in compressions if compressions[name] or tensions[name]]
    if loaded:
        raise ValueError(
            f"Load combinations {loaded} cause axial load but the member does not have an "
            "axial resistance (f_c is None)."
        )
    return dcrs


def default_length(length: Optional[float], default: float) -> float:
    """
    Returns 'length' or, if it is None, 'default'
    """
    return default if length is None else length


def calculate_interaction_dcrs(
    compressions: dict[str, float],
    tensions: dict[str, float],
    moments: dict[str, float],
    P_rs: dict[str, float],
    M_rs: dict[str, float],
    P_E: float,
) -> dict[str, float]:
    """
    Returns the combined bending and axial compression ratio for each load combination.

    'compressions': negative or 0, since tension is positive
    'tensions': positive or 0

    The largest compression and the largest moment in a combination are taken to act at
    the same location, which is conservative if they do not. Combinations are not mixed.
    """
    in_tension = [name for name, T_f in tensions.items() if T_f > 0]
    if in_tension:
        raise NotImplementedError(
            f"Load combinations {in_tension} cause tension. Combined bending and tension "
            "is not implemented; use 'combos' to select the compression combinations."
        )
    return {
        name: lumber_ewp.calc_axial_bending_interaction(
            abs(P_f), P_rs[name], moments[name], M_rs[name], P_E
        )
        for name, P_f in compressions.items()
    }


@dataclass(kw_only=True)
class LumberBeamColumn(WoodBeamColumn):
    """
    A WoodBeamColumn of visually graded sawn lumber, either a single piece or built-up from
    plies which are side by side (i.e. bending about the strong axis of every ply).

    'b': OVERALL width of all plies
    'n_plies': number of plies, each with a width of 'b' / 'n_plies'
    'fastening': one of {'nailed', 'bolted', 'split ring'}, or None if the plies are not
        fastened together, in which case they do not brace each other. The spacing, size,
        and number of the fasteners are not checked.
    'species', 'grade': for reference only. Use create_lumber_beam_column() to look up the
        specified strengths.

    'K_H' is not adjusted for the number of plies. When the fastened plies acting as a
    solid column govern P_r, the factor from lumber_ewp.BUILTUP_COLUMN_FACTORS is recorded
    as K_built_up.
    """

    n_plies: int = 1
    fastening: Optional[str] = None
    species: Optional[str] = None
    grade: Optional[str] = None
    ewp: bool = field(default=False, init=False)

    def __post_init__(self):
        super().__post_init__()
        check_plies(self.n_plies, self.fastening)

    def ply_width(self) -> float:
        """
        Returns the width of a single ply
        """
        require_values("ply width", b=self.b)
        return self.b / self.n_plies

    def factored_moment_resistances(self) -> dict[str, float]:
        """
        Returns M_r about the strong axis for each load combination, in N*mm
        """
        if self.M_r is not None:
            return super().factored_moment_resistances()
        return self._calculate(
            "moment",
            lumber_ewp.builtup_moment_resistance_details,
            b_ply=self.ply_width(),
            d=self.d,
            n_plies=self.n_plies,
            f_b=self.f_b,
            E=self.E,
            K_H=self.K_H,
            K_S=self.K_S,
            K_T=self.K_T,
            phi=self.phi_b,
            L_u=self.L_u,
            fastening=self.fastening,
        )

    def factored_shear_resistances(self) -> dict[str, float]:
        """
        Returns V_r for each load combination, in N
        """
        if self.V_r is not None:
            return super().factored_shear_resistances()
        return self._calculate(
            "shear",
            lumber_ewp.builtup_shear_resistance_details,
            b_ply=self.ply_width(),
            d=self.d,
            n_plies=self.n_plies,
            f_v=self.f_v,
            K_H=self.K_H,
            K_S=self.K_S,
            K_T=self.K_T,
            phi=self.phi_v,
        )

    def factored_compressive_resistances(self) -> dict[str, float]:
        """
        Returns P_r about the governing axis for each load combination, in N
        """
        require_values("P_r", b=self.b, d=self.d, f_c=self.f_c, E_05=self.E_05)
        return self._calculate(
            "compression",
            lumber_ewp.builtup_compressive_resistance_details,
            b_ply=self.ply_width(),
            d=self.d,
            n_plies=self.n_plies,
            f_c=self.f_c,
            E_05=self.E_05,
            L_x=default_length(self.L_x, self.L),
            L_y=default_length(self.L_y, self.L),
            k_x=self.k_x,
            k_y=self.k_y,
            K_H=self.K_H,
            K_S=self.K_S,
            K_T=self.K_T,
            phi=self.phi_c,
            fastening=self.fastening,
        )


@dataclass(kw_only=True)
class GlulamBeamColumn(WoodBeamColumn):
    """
    A WoodBeamColumn of straight, prismatic, unnotched glulam. For manufacturer grades,
    provide the strengths directly; for grades in sizer/data/csa_o86/glulam_specified_strengths.yml, use
    create_glulam_beam_column().

    'beam': the beamz9000 scheme Beam that 'analysis_results' are from, for the locations of
        its loads and supports. Include 'arrays' in its 'results' for the C_V check.
    'f_b_neg': bending strength for negative moment. Required if there is negative moment.
    'b_lam': width of the widest piece in the laminations, for K_Zbg (default = b)
    'use_Cv': if True, shear is checked with C_V (W_f / W_r). If False, it is checked with
        V_f / V_r, which is only permitted for volumes under 2.0 m3. If None, V_f / V_r is
        used where it is permitted.
    'E_05' is 0.87 * E for glulam.

    Custom factors: those for f_b apply to positive moment, and those for f_b_neg to
    negative moment (check 'negative_moment'); in bending they may replace K_Zbg or K_L.
    Those for f_v can only multiply, because shear is checked with C_V or with V_r.
    """

    beam: Any
    f_b_neg: Optional[float] = None
    b_lam: Optional[float] = None
    use_Cv: Optional[bool] = None
    grade: Optional[str] = None
    # Selects K_Zv = 1.0 and K_Zcg in the inherited shear and compression resistances
    ewp: bool = field(default=True, init=False)

    checks: ClassVar[dict[str, str]] = {**CHECKS, "negative_moment": "f_b_neg"}
    replaceable_factors: ClassVar[dict[str, tuple[str, ...]]] = {
        **REPLACEABLE,
        "moment": ("K_Zbg", "K_L"),
        "negative_moment": ("K_Zbg", "K_L"),
        "shear": (),
    }
    origins: ClassVar[dict[str, str]] = {
        "K_Zbg": "CSA O86 cl. 7.5.6.5",
        "K_L": "CSA O86 cl. 7.5.6.4",
        "K_Zv": "CSA O86 (taken as 1.0 for glulam)",
        "C_V": "CSA O86 cl. 7.5.7.3",
        "Z": "CSA O86 cl. 7.5.7.2.1",
    }

    def factored_moment_resistances(self) -> dict[str, float]:
        """
        Returns M_r for positive moment for each load combination, in N*mm
        """
        if self.M_r is not None:
            return super().factored_moment_resistances()
        return self._calculate(
            "moment",
            glulam.glulam_moment_resistance_details,
            f_b=self.f_b,
            **self._moment_inputs(),
        )

    def factored_negative_moment_resistances(self) -> dict[str, float]:
        """
        Returns M_r for negative moment for each load combination, in N*mm
        """
        require_values("M_r for negative moment", f_b_neg=self.f_b_neg)
        return self._calculate(
            "negative_moment",
            glulam.glulam_moment_resistance_details,
            f_b=self.f_b_neg,
            **self._moment_inputs(),
        )

    def _moment_inputs(self) -> dict:
        """
        Returns the inputs which are the same for positive and negative moment
        """
        require_values("M_r", b=self.b, d=self.d, E=self.E)
        return dict(
            b=self.b,
            d=self.d,
            L=self.L,
            E=self.E,
            K_H=self.K_H,
            K_S=self.K_S,
            K_T=self.K_T,
            phi=self.phi_b,
            L_u=self.L_u,
            b_lam=self.b_lam,
        )

    def factored_positive_moments(self) -> dict[str, float]:
        """
        Returns the largest positive moment in each load combination, in N*mm
        """
        return beamz_results.factored_signed_moments(
            self.analysis_results, "positive", self.combos
        )

    def factored_negative_moments(self) -> dict[str, float]:
        """
        Returns the magnitude of the largest negative moment in each combination, in N*mm
        """
        return beamz_results.factored_signed_moments(
            self.analysis_results, "negative", self.combos
        )

    def negative_moment_dcrs(self) -> dict[str, float]:
        """
        Returns M_f / M_r for negative moment for each load combination
        """
        return beamz_results.calculate_dcrs(
            self.factored_negative_moments(), self.factored_negative_moment_resistances()
        )

    def moment_dcrs(self) -> dict[str, float]:
        """
        Returns the greater M_f / M_r of positive and negative moment for each combination
        """
        positive = beamz_results.calculate_dcrs(
            self.factored_positive_moments(), self.factored_moment_resistances()
        )
        if not any(self.factored_negative_moments().values()):
            return positive
        negative = self.negative_moment_dcrs()
        return {name: max(positive[name], negative[name]) for name in positive}

    def interaction_dcrs(self) -> dict[str, float]:
        """
        Returns the combined bending and axial compression ratio for each load combination.
        Raises NotImplementedError if any of the combinations cause tension.
        """
        if self.f_c is None:
            return super().interaction_dcrs()
        # M_f / M_r is already the greater of positive and negative moment
        moment_ratios = self.moment_dcrs()
        return calculate_interaction_dcrs(
            self.factored_compressions(),
            self.factored_tensions(),
            moment_ratios,
            self.factored_compressive_resistances(),
            dict.fromkeys(moment_ratios, 1.0),
            self.critical_buckling_load(),
        )

    # Shear with C_V

    def volume(self) -> float:
        """
        Returns the volume of the member, in m3
        """
        require_values("volume", b=self.b, d=self.d)
        return area_rect(self.b, self.d) * self.L / 1e9

    def shear_arrays(self) -> dict[str, np.ndarray]:
        """
        Returns x (mm) and shear force (N) along the member for each load combination
        """
        return beamz_results.shear_arrays(self.analysis_results, self.beam, self.combos)

    def factored_total_loads(self) -> dict[str, float]:
        """
        Returns W_f, the total factored transverse load, for each load combination, in N
        """
        return beamz_results.factored_total_loads(
            self.analysis_results, self.beam, self.combos
        )

    def factored_total_load_resistances(self) -> dict[str, float]:
        """
        Returns W_r, the total transverse load that can be resisted in shear, for each load
        combination, in N (math.inf if the combination does not cause shear)
        """
        require_values("W_r", b=self.b, d=self.d, f_v=self.f_v)
        arrays = self.shear_arrays()
        total_loads = self.factored_total_loads()
        return self._calculate(
            "shear",
            glulam.shear_resistance_details,
            per_combo={
                name: {"shear_force_arrays": arrays[name], "Wf": total_loads[name]}
                for name in arrays
            },
            b=self.b,
            d=self.d,
            l=self.L,
            f_v=self.f_v,
            beam_force_node_locs=beamz_results.shear_break_locations(
                self.beam, self.analysis_results
            ),
            phi=self.phi_v,
            K_H=self.K_H,
            K_S=self.K_S,
            K_T=self.K_T,
        )

    def shear_dcrs(self) -> dict[str, float]:
        """
        Returns W_f / W_r or V_f / V_r for each load combination, see 'use_Cv'
        """
        if self.V_r is None and requires_Cv(self.volume(), self.use_Cv):
            return beamz_results.calculate_dcrs(
                self.factored_total_loads(), self.factored_total_load_resistances()
            )
        return super().shear_dcrs()


def create_glulam_beam_column(
    grade: str,
    b: float,
    d: float,
    L: float,
    analysis_results: Mapping,
    beam: Any,
    **kwargs,
) -> GlulamBeamColumn:
    """
    Returns a GlulamBeamColumn with the specified strengths of 'grade' from
    sizer/data/csa_o86/glulam_specified_strengths.yml

    'kwargs': any other attributes of GlulamBeamColumn
    """
    return GlulamBeamColumn(
        grade=grade,
        b=b,
        d=d,
        L=L,
        analysis_results=analysis_results,
        beam=beam,
        **{**glulam_strengths(grade), **kwargs},
    )


GLULAM_DATA = DATA_DIR / "csa_o86" / "glulam_specified_strengths.yml"
GLULAM_STRENGTHS = ("f_b", "f_b_neg", "f_v", "f_c", "f_cp", "E")


@functools.cache
def glulam_grades() -> tuple[dict, ...]:
    """Returns the grade records of sizer/data/csa_o86/glulam_specified_strengths.yml"""
    return tuple(yaml.safe_load(GLULAM_DATA.read_text(encoding="utf-8"))["grades"])


def glulam_strengths(grade: str) -> dict[str, float]:
    """
    Returns the specified strengths and moduli of 'grade', in MPa, keyed by the names of the
    GlulamBeamColumn attributes, from sizer/data/csa_o86/glulam_specified_strengths.yml
    """
    for record in glulam_grades():
        if record["grade"].lower() == grade.lower():
            strengths = {name: record[name]["MPa"] for name in GLULAM_STRENGTHS}
            return {**strengths, "E_05": 0.87 * strengths["E"]}
    available = [record["grade"] for record in glulam_grades()]
    raise ValueError(f"No glulam data for {grade!r}. Available: {available}")


def requires_Cv(volume: float, use_Cv: Optional[bool]) -> bool:
    """
    Returns True if glulam shear is to be checked with C_V

    'volume': in m3
    """
    if use_Cv is False and volume >= 2.0:
        raise ValueError(f"C_V is required for glulam of 2.0 m3 or more, not {volume=:.2f}")
    return volume >= 2.0 if use_Cv is None else use_Cv


def create_lumber_beam_column(
    species: str,
    grade: str,
    b_ply: float,
    d: float,
    L: float,
    analysis_results: Mapping,
    n_plies: int = 1,
    **kwargs,
) -> LumberBeamColumn:
    """
    Returns a LumberBeamColumn with the specified strengths of 'species' and 'grade' from
    the 38 mm to 89 mm thick lumber in
    sizer/data/csa_o86/lumber_specified_strengths.yml

    'species': e.g. 'S-P-F' or 'D-L'
    'grade': e.g. 'SS' or 'No. 1/No. 2'
    'b_ply', 'd': dimensions of one ply, in mm
    'kwargs': any other attributes of LumberBeamColumn
    """
    if b_ply > 89:
        raise ValueError(
            f"The strengths are for lumber up to 89 mm thick, not {b_ply=}. Timbers have "
            "different strengths; provide them to LumberBeamColumn directly."
        )
    strengths = lumber_strengths(species, grade)
    return LumberBeamColumn(
        species=species,
        grade=grade,
        b=b_ply * n_plies,
        d=d,
        L=L,
        analysis_results=analysis_results,
        n_plies=n_plies,
        **{**strengths, **kwargs},
    )


LUMBER_DATA = DATA_DIR / "csa_o86" / "lumber_specified_strengths.yml"
LUMBER_STRENGTHS = ("f_b", "f_v", "f_c", "f_cp", "E", "E_05")


@functools.cache
def lumber_grades() -> tuple[dict, ...]:
    """Returns the grade records of sizer/data/csa_o86/lumber_specified_strengths.yml"""
    return tuple(yaml.safe_load(LUMBER_DATA.read_text(encoding="utf-8"))["grades"])


def lumber_strengths(species: str, grade: str) -> dict[str, float]:
    """
    Returns the specified strengths and moduli of 'species' and 'grade', in MPa, keyed by
    the names of the WoodBeamColumn attributes
    """
    for record in lumber_grades():
        if record["species"] == species and record["grade"] == grade:
            return {name: record[name]["MPa"] for name in LUMBER_STRENGTHS}
    available = [(record["species"], record["grade"]) for record in lumber_grades()]
    raise ValueError(f"No lumber data for {(species, grade)}. Available: {available}")


def check_plies(n_plies: int, fastening: Optional[str]) -> None:
    """
    Raises a ValueError if 'n_plies' or 'fastening' is not valid
    """
    if n_plies != int(n_plies) or n_plies < 1:
        raise ValueError(f"n_plies must be a whole number of at least 1, not {n_plies}")
    if fastening is not None and fastening not in lumber_ewp.BUILTUP_COLUMN_FACTORS:
        raise ValueError(
            f"fastening must be None or one of {list(lumber_ewp.BUILTUP_COLUMN_FACTORS)}, "
            f"not {fastening!r}"
        )
