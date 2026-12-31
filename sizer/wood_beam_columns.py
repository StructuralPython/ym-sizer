from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Callable, Optional

from sizer import beamz_results, lumber_ewp
from sizer.section_calcs import area_rect, calculate_EI, moi_rect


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
        or its `to_dict()`. Must include 'axial' for the axial and interaction checks, and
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
    'sustained_cases', 'transient_cases', 'short_term_cases': names of the load cases in
        'analysis_results' that are of long-term (e.g. dead), standard-term (e.g. live and
        snow), and short-term (e.g. wind and earthquake) duration. Used to calculate K_D for
        each load combination, so every load case in the combinations must be listed.
    'K_D': load duration factor. If provided, it is used for every load combination
        instead of being calculated.
    'K_H', 'K_S', 'K_T': system, service, and treatment factors. One value of each is
        applied to every strength.
    'ewp': if True, the lumber size factors are not used
    'combos': the load combinations to check (default = all force combinations)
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

    def __post_init__(self):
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
            return scale_by_KD(self.M_r, self.load_duration_factors())
        return calculate_per_combo(
            lumber_ewp.calculate_moment_resistance,
            self.load_duration_factors(),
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
            return scale_by_KD(self.V_r, self.load_duration_factors())
        return calculate_per_combo(
            lumber_ewp.calculate_shear_resistance,
            self.load_duration_factors(),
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
        return calculate_per_combo(
            lumber_ewp.calculate_compressive_resistance,
            self.load_duration_factors(),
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
        """
        if self.Q_r is not None:
            return scale_by_KD(
                lumber_ewp.calc_Qr_from_published(self.Q_r, self.L_b_published, self.L_b),
                self.load_duration_factors(),
            )
        require_values("Q_r", b=self.b, L_b=self.L_b, f_cp=self.f_cp)
        return calculate_per_combo(
            lumber_ewp.calculate_perp_compressive_resistance,
            self.load_duration_factors(),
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


def calculate_per_combo(
    resistance_function: Callable, K_Ds: dict[str, float], **kwargs
) -> dict[str, float]:
    """
    Returns the result of 'resistance_function' for each load combination, called with its
    K_D and 'kwargs'
    """
    return {name: resistance_function(K_D=K_D, **kwargs) for name, K_D in K_Ds.items()}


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
