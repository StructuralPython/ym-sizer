from math import inf, log10, sqrt
from typing import Optional
from sizer.section_calcs import area_rect, euler_buckling_load, section_modulus_rect
import forallpeople as si

si.environment("structural")


def calculate_moment_resistance(
    b: float,
    d: float,
    f_b: float,
    E: float,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.9,
    L_u: Optional[float] = None,
    ewp: bool = True,
    units: bool = False,
) -> float:
    """
    Returns the calculate moment resistance of the lumber or EWP member (EWP IS ASSUMED, which affects K_Zb)

    'b': Member width (MUST BE millimeters)
    'd': Member depth (MUST BE millimeters)
    'L_u': Unsupported length (MUST be millimeters). If None, then K_L is calculated as 1.0
    'f_b': Bendign stress resistance; Must be MPa
    'E': Elastic modulus; Must be MPa
    'units': if True, uses a units-aware calculation for K_Zb
    """
    return moment_resistance_details(
        b, d, f_b, E, K_D, K_H, K_S, K_T, phi, L_u, ewp, units
    )[0]


def moment_resistance_details(
    b: float,
    d: float,
    f_b: float,
    E: float,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.9,
    L_u: Optional[float] = None,
    ewp: bool = True,
    units: bool = False,
    overrides: Optional[dict[str, float]] = None,
    multipliers: Optional[dict[str, float]] = None,
) -> tuple[float, dict[str, float]]:
    """
    Returns (M_r, factors) where 'factors' is every modification factor used, by name.
    Arguments as calculate_moment_resistance(), and:

    'overrides': values to use instead of the calculated K_Zb or K_L
    'multipliers': additional factors that multiply f_b, as K_D, K_H, K_S and K_T do
    """
    overrides = check_overrides(overrides, ("K_Zb", "K_L"))
    multipliers = dict(multipliers or {})
    S = section_modulus_rect(b, d)
    F_b = calc_Fb(f_b, K_T, K_H, K_D, K_S) * product(multipliers)
    K_Zb = overrides["K_Zb"] if "K_Zb" in overrides else calc_KZ(b, d, ewp, units=units)
    K_L = overrides["K_L"] if "K_L" in overrides else calc_KL(b, d, E, F_b, K_S, K_T, L_u)
    M_r = calc_Mr(F_b, S, K_Zb, K_L, phi)
    factors = {"K_D": K_D, "K_H": K_H, "K_S": K_S, "K_T": K_T, **multipliers, "K_Zb": K_Zb, "K_L": K_L}
    return M_r, factors


def calculate_shear_resistance(
    b: float,
    d: float,
    f_v: float,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.9,
    ewp: bool = True,
    units: bool = False,
) -> float:
    """
    Returns the calculate shear resistance of the lumber or EWP member (EWP IS ASSUMED, which affects K_Zv)

    'b': Member width (MUST BE millimeters)
    'd': Member depth (MUST BE millimeters)
    'L_u': Unsupported length (MUST be millimeters)
    'f_b': Bendign stress resistance; Must be MPa
    'E': Elastic modulus; Must be MPa
    """
    return shear_resistance_details(b, d, f_v, K_D, K_H, K_S, K_T, phi, ewp, units)[0]


def shear_resistance_details(
    b: float,
    d: float,
    f_v: float,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.9,
    ewp: bool = True,
    units: bool = False,
    overrides: Optional[dict[str, float]] = None,
    multipliers: Optional[dict[str, float]] = None,
) -> tuple[float, dict[str, float]]:
    """
    Returns (V_r, factors) where 'factors' is every modification factor used, by name.
    Arguments as calculate_shear_resistance(), and:

    'overrides': a value to use instead of the calculated K_Zv
    'multipliers': additional factors that multiply f_v, as K_D, K_H, K_S and K_T do
    """
    overrides = check_overrides(overrides, ("K_Zv",))
    multipliers = dict(multipliers or {})
    A_n = area_rect(b, d)
    F_v = calc_Fv(f_v, K_T, K_H, K_D, K_S) * product(multipliers)
    K_Zv = overrides["K_Zv"] if "K_Zv" in overrides else calc_KZ(b, d, ewp, units)
    V_r = calc_Vr(F_v, A_n, K_Zv, phi)
    factors = {"K_D": K_D, "K_H": K_H, "K_S": K_S, "K_T": K_T, **multipliers, "K_Zv": K_Zv}
    return V_r, factors


def calculate_perp_compressive_resistance(
    b: float,
    d: float,
    f_cp: float,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.9,
    ewp: bool = True,
    L_b: float = 0.0,
    d_plate: float = 0.0,
    units: bool = False,
) -> float:
    """
    Returns the calculate moment resistance of the lumber or EWP member (EWP IS ASSUMED, which affects K_Zb)

    'b': Member width (MUST BE millimeters)
    'd': Member depth (MUST BE millimeters)
    'f_b': Bendign stress resistance; Must be MPa
    """
    return perp_compressive_resistance_details(
        b, d, f_cp, K_D, K_H, K_S, K_T, phi, ewp, L_b, d_plate, units
    )[0]


def perp_compressive_resistance_details(
    b: float,
    d: float,
    f_cp: float,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.9,
    ewp: bool = True,
    L_b: float = 0.0,
    d_plate: float = 0.0,
    units: bool = False,
    overrides: Optional[dict[str, float]] = None,
    multipliers: Optional[dict[str, float]] = None,
) -> tuple[float, dict[str, float]]:
    """
    Returns (Q_r, factors) where 'factors' is every modification factor used, by name.
    Arguments as calculate_perp_compressive_resistance(), and:

    'overrides': values to use instead of the calculated K_B or K_Zcp
    'multipliers': additional factors that multiply f_cp, as K_D, K_H, K_S and K_T do
    """
    overrides = check_overrides(overrides, ("K_B", "K_Zcp"))
    multipliers = dict(multipliers or {})
    A_b = area_rect(b, d)
    F_cp = calc_Fcp(f_cp, K_T, K_H, K_D, K_S) * product(multipliers)
    K_B = overrides["K_B"] if "K_B" in overrides else calc_KB(L_b)
    K_Zcp = overrides["K_Zcp"] if "K_Zcp" in overrides else calc_KZcp(L_b, d_plate, units)
    Q_r = calc_Qr(F_cp, A_b, K_B, K_Zcp, phi)
    factors = {"K_D": K_D, "K_H": K_H, "K_S": K_S, "K_T": K_T, **multipliers, "K_B": K_B, "K_Zcp": K_Zcp}
    return Q_r, factors


def calc_Mr(F_b: float, S: float, K_Zb: float, K_L: float, phi: float = 0.9) -> float:
    """
    Returns M_r for lumber and EWP as determined by Cl. 6.5.3.1
    'F_b': bending resistance
    'K_Zb': size factor
    'K_L': lateral stability factor
    'phi': material resistance factor
    """
    return phi * F_b * S * K_Zb * K_L


def calc_Vr(F_v: float, A_n: float, K_Zv: float, phi: float = 0.9) -> float:
    """
    Returns M_r for lumber and EWP as determined by Cl. 6.5.3.1
    'F_v': bending resistance
    'A_n': Shear cross-sectional area
    'K_Zv': size factor
    'phi': material resistance factor
    """
    return phi * F_v * (2 * A_n) / 3 * K_Zv


def calc_Qr(
    F_cp: float, A_b: float, K_B: float, K_Zcp: float, phi: float = 0.8
) -> float:
    """
    Returns Q_r for lumber and EWP as determined by Cl. 6.5.6.2
    'F_cp': bending resistance
    'K_B': length of bearing factor
    'K_Zcp': size factor for bearing
    'phi': material resistance factor
    """
    return phi * F_cp * A_b * K_B * K_Zcp


def calc_Fb(
    f_b: float, K_T: float = 1.0, K_H: float = 1.0, K_D: float = 1.0, K_S: float = 1.0
) -> float:
    """
    Returns F_b as per cl. 6.5.3.1
    """
    return f_b * K_T * K_H * K_D * K_S


def calc_Fv(
    f_v: float, K_T: float = 1.0, K_H: float = 1.0, K_D: float = 1.0, K_S: float = 1.0
) -> float:
    """
    Returns F_v as per cl. 6.5.4.3
    """
    return f_v * K_T * K_H * K_D * K_S


def calc_Fcp(
    f_cp: float, K_T: float = 1.0, K_H: float = 1.0, K_D: float = 1.0, K_S: float = 1.0
) -> float:
    """
    Returns F_v as per cl. 6.5.6.2
    """
    return f_cp * K_T * K_H * K_D * K_S


def calc_KL(
    b: float,
    d: float,
    E: float,
    F_b: float,
    K_S: float = 1.0,
    K_T: float = 1.0,
    L_u: Optional[float] = None,
    max_ratio: float = 4.0,
) -> float:
    """
    Returns KL as per cl. 6.5.3.2 and cl. 7.5.6.4.

    Cl. 6.5.3.2.3 has additional provisions that allow KL to be taken as unity
    provided a series of restraint conditions are met. Review this clause if
    comparing results to published sources seem to vary from this calcualted
    value.

    if L_u is None then 1.0 is returned

    'max_ratio': the d/b ratio up to which K_L is 1.0 regardless of L_u. Use 2.5 for glulam.

    Assumes that member is blocked at each support to take advantage of
    Cl. 6.5.3.2.3 a)
    """
    if d / b <= max_ratio or L_u is None:
        return 1.0
    if L_u is not None:
        L_e = 1.92 * L_u
        C_b = sqrt((L_e * d) / (b**2))
        C_k = sqrt((0.97 * E * K_S * K_T) / F_b)

        if C_b <= 10:
            K_L = 1.0
        elif 10 <= C_b <= C_k:
            K_L = 1 - 1 / 3 * (C_b / C_k) ** 4
        elif C_k <= C_b <= 50:
            K_L = (0.65 * E * K_S * K_T) / (C_b**2 * F_b)
        elif C_b > 50:
            K_L = 0  # Cb is out of range

    return K_L


def calc_KZ(b: float, d: float, ewp: bool = False, units: bool = False) -> float:
    """
    Returns KZb and KZv for lumber grades as per cl. 6.4.5.1. and Table 6.13
    'b' and 'd' must be in millimeters

    'b': shorter member dimension (regardless of orientation)
    'd': longer member dimension (regardless of orientation)
    'ewp': if True, returns 1.0 as per Cl. 6.4.5.3
    """
    if ewp:
        return 1.0
    unit = 1.0
    if units:
        unit = si.mm
    if d <= 90.0 * unit:
        return 1.7
    elif d <= 140.0 * unit:
        if b <= 64.0 * unit:
            return 1.4
        elif b <= 102.0 * unit:
            return 1.5
        else:
            return 1.3

    elif d <= 191.0 * unit:
        if b <= 64.0 * unit:
            return 1.2
        elif b <= 102.0 * unit:
            return 1.3
        else:
            return 1.3

    elif d <= 241.0 * unit:
        if b <= 64.0 * unit:
            return 1.1
        elif b <= 102.0 * unit:
            return 1.2
        else:
            return 1.2

    elif d <= 292.0 * unit:
        if b <= 64.0 * unit:
            return 1.0
        elif b <= 102.0 * unit:
            return 1.1
        else:
            return 1.1

    elif d <= 343.0 * unit:
        if b <= 64.0 * unit:
            return 0.9
        elif b <= 102.0 * unit:
            return 1.0
        else:
            return 1.0

    elif d > 343.0 * unit:
        if b <= 64.0 * unit:
            return 0.8
        elif b <= 102.0 * unit:
            return 0.9
        else:
            return 0.9


def calc_KZcp(L_b: float, d_plate: float, units: bool) -> float:
    """
    Returns K_Zcp as per Cl. 6.5.6.4 and Table 6.15

    KZcp is currently returned as 1.0 as a conservative value
    It only adjusts with knowledge of the size of member coming down on it.
    If that member creates a square bearing area (or elongated across the bearing plate),
    then you may take KZcp = 1.15.

    L_b is the bearing length
    """
    return 1.0


def calc_KB(L_b: float) -> float:
    """
    Returns the Lenght of Bearing factor from Cl. 6.5.6.5 and Table 6.16.

    Currently returns 1.0. If an implementation is needed to calculate the bearing lenght
    then the implementation can be updated.
    """
    return 1.0


def calculate_compressive_resistance(
    b: float,
    d: float,
    f_c: float,
    E_05: float,
    L: float,
    L_x: float,
    L_y: float,
    k_x: float = 1.0,
    k_y: float = 1.0,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.8,
    ewp: bool = True,
) -> float:
    """
    Returns the compressive resistance parallel to grain, P_r, of a rectangular lumber
    or EWP member (EWP IS ASSUMED, which affects K_Zc) about its governing axis.

    'b': Member width (MUST BE millimeters)
    'd': Member depth (MUST BE millimeters)
    'f_c': Compressive strength parallel to grain; Must be MPa
    'E_05': 5th percentile elastic modulus; Must be MPa
    'L': Overall member length (MUST BE millimeters), used for the EWP size factor
    'L_x': Unsupported length for buckling about the x-axis (in the direction of 'd')
    'L_y': Unsupported length for buckling about the y-axis (in the direction of 'b')
    'k_x', 'k_y': Effective length factors about each axis
    'ewp': if True, the member volume size factor is used, see calc_KZc_volume()
    """
    return compressive_resistance_details(
        b, d, f_c, E_05, L, L_x, L_y, k_x, k_y, K_D, K_H, K_S, K_T, phi, ewp
    )[0]


def compressive_resistance_details(
    b: float,
    d: float,
    f_c: float,
    E_05: float,
    L: float,
    L_x: float,
    L_y: float,
    k_x: float = 1.0,
    k_y: float = 1.0,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.8,
    ewp: bool = True,
    overrides: Optional[dict[str, float]] = None,
    multipliers: Optional[dict[str, float]] = None,
) -> tuple[float, dict[str, float]]:
    """
    Returns (P_r, factors) where 'factors' is every modification factor used, by name, for
    the governing axis. Arguments as calculate_compressive_resistance(), and:

    'overrides': a value to use instead of the calculated K_Zc, about both axes
    'multipliers': additional factors that multiply f_c, as K_D, K_H, K_S and K_T do
    """
    overrides = check_overrides(overrides, ("K_Zc",))
    multipliers = dict(multipliers or {})
    A = area_rect(b, d)
    F_c = calc_Fc(f_c, K_T, K_H, K_D, K_S) * product(multipliers)
    axes = []
    for depth, unsupported_length, k in ((d, L_x, k_x), (b, L_y, k_y)):
        if "K_Zc" in overrides:
            K_Zc = overrides["K_Zc"]
        elif ewp:
            K_Zc = calc_KZc_volume(b, d, L)
        else:
            K_Zc = calc_KZc(depth, unsupported_length)
        K_C = calc_KC(F_c, K_Zc, calc_Cc(unsupported_length, depth, k), E_05, K_S, K_T)
        axes.append((calc_Pr(F_c, A, K_Zc, K_C, phi), K_Zc, K_C))
    P_r, K_Zc, K_C = min(axes, key=lambda axis: axis[0])
    factors = {"K_D": K_D, "K_H": K_H, "K_S": K_S, "K_T": K_T, **multipliers, "K_Zc": K_Zc, "K_C": K_C}
    return P_r, factors


def check_overrides(overrides: Optional[dict[str, float]], allowed: tuple[str, ...]) -> dict:
    """
    Returns 'overrides' as a dict after checking that it only names factors in 'allowed'
    """
    overrides = dict(overrides or {})
    unknown = set(overrides) - set(allowed)
    if unknown:
        raise ValueError(
            f"Cannot override {sorted(unknown)} here; the factors that can be are {list(allowed)}"
        )
    return overrides


def product(factors: dict[str, float]) -> float:
    """
    Returns the product of the values in 'factors' (1.0 if there are none)
    """
    result = 1.0
    for value in factors.values():
        result *= value
    return result


def calc_Pr_axis(
    F_c: float,
    A: float,
    K_Zc: float,
    E_05: float,
    depth: float,
    L: float,
    k: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.8,
) -> float:
    """
    Returns P_r for buckling about one axis

    'depth': member dimension in the direction of buckling
    'L': unsupported length associated with 'depth'
    """
    C_c = calc_Cc(L, depth, k)
    K_C = calc_KC(F_c, K_Zc, C_c, E_05, K_S, K_T)
    return calc_Pr(F_c, A, K_Zc, K_C, phi)


def calc_Pr(F_c: float, A: float, K_Zc: float, K_C: float, phi: float = 0.8) -> float:
    """
    Returns P_r for lumber and EWP as determined by Cl. 6.5.5
    'F_c': compressive resistance parallel to grain
    'A': gross cross-sectional area
    'K_Zc': size factor
    'K_C': slenderness factor
    'phi': material resistance factor
    """
    return phi * F_c * A * K_Zc * K_C


def calc_Fc(
    f_c: float, K_T: float = 1.0, K_H: float = 1.0, K_D: float = 1.0, K_S: float = 1.0
) -> float:
    """
    Returns F_c as per cl. 6.5.5
    """
    return f_c * K_T * K_H * K_D * K_S


def calc_Cc(L: float, depth: float, k: float = 1.0) -> float:
    """
    Returns the slenderness ratio of a rectangular member as per cl. 6.5.5

    'L': unsupported length for the axis under consideration
    'depth': member dimension in the direction of buckling
    'k': effective length factor
    """
    return k * L / depth


def calc_KZc(depth: float, L: float) -> float:
    """
    Returns the sawn lumber size factor for compression parallel to grain as per cl. 6.5.5

    'depth': member dimension in the direction of buckling (MUST BE millimeters)
    'L': unsupported length associated with 'depth' (MUST BE millimeters)
    """
    return min(6.3 * (depth * L) ** -0.13, 1.3)


def calc_KZc_volume(b: float, d: float, L: float) -> float:
    """
    Returns the volume-based size factor for compression parallel to grain, K_Zcg, which is
    the glulam expression of cl. 7.5.8.
    Dimensions MUST BE millimeters.

    Also applied to EWP in calculate_compressive_resistance() because it does not exceed 1.0.
    EWP size factors are proprietary to some products: VERIFY against the product's
    evaluation report.
    """
    volume = b * d * L / 1e9  # m3
    return min(0.68 * volume**-0.13, 1.0)


def calc_KC(
    F_c: float,
    K_Zc: float,
    C_c: float,
    E_05: float,
    K_S: float = 1.0,
    K_T: float = 1.0,
) -> float:
    """
    Returns the slenderness factor for compression members as per cl. 6.5.5 and cl. 7.5.8.

    Returns 0 when the slenderness ratio, 'C_c', exceeds the permitted maximum of 50.
    """
    if C_c > 50:
        return 0.0
    return (1 + (F_c * K_Zc * C_c**3) / (35 * E_05 * K_S * K_T)) ** -1


def calc_PE(
    E_05: float,
    I: float,
    L: float,
    k: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
) -> float:
    """
    Returns the Euler buckling load, P_E, used to amplify the moment in the combined
    bending and axial check (Cl. 6.5.9 and Cl. 7.5.12).

    'I': moment of inertia about the axis of the applied moment
    'L': unsupported length in the plane of the applied moment
    """
    return euler_buckling_load(L, E_05 * K_S * K_T, I, k)


def calc_axial_bending_interaction(
    P_f: float, P_r: float, M_f: float, M_r: float, P_E: float
) -> float:
    """
    Returns the combined bending and axial COMPRESSION ratio (Cl. 6.5.9 and Cl. 7.5.12):

        (P_f / P_r)**2 + (M_f / M_r) * 1 / (1 - P_f / P_E)

    'P_f' and 'M_f' are magnitudes (i.e. not negative). Returns math.inf if there is no
    resistance, or if 'P_f' reaches the Euler buckling load, 'P_E'. Without axial load
    (P_f = 0) the ratio is M_f / M_r, whatever P_r is (e.g. 0 for a member past the
    slenderness limit).
    """
    if P_f < 0 or M_f < 0:
        raise ValueError(f"P_f and M_f must be magnitudes, not {P_f=}, {M_f=}")
    if M_r <= 0:
        return inf
    if P_f == 0:
        return M_f / M_r
    if P_r <= 0 or P_f >= P_E:
        return inf
    return (P_f / P_r) ** 2 + (M_f / M_r) / (1 - P_f / P_E)


def calc_KD(P_L: float, P_S: float, short_term: bool = False) -> float:
    """
    Returns the load duration factor as per cl. 5.3.2

    'P_L': specified (unfactored) long-term load
    'P_S': specified (unfactored) standard-term load, see calc_PS()
    'short_term': True if the load combination includes short-term loads
    """
    if short_term:
        return 1.15
    if P_S <= 0:
        return 0.65
    if P_L <= P_S:
        return 1.0
    return max(1.0 - 0.50 * log10(P_L / P_S), 0.65)


def calc_PS(standard_loads: list[float]) -> float:
    """
    Returns the specified standard-term load, P_S, as per cl. 5.3.2: the largest of the
    loads acting alone or with half of the others (e.g. S, L, S + 0.5L, or 0.5S + L)

    'standard_loads': the magnitude of each specified standard-term load
    """
    if not standard_loads:
        return 0.0
    largest = max(standard_loads)
    return largest + 0.5 * (sum(standard_loads) - largest)


def calc_Qr_from_published(
    Q_r: float, L_b_published: Optional[float] = None, L_b: Optional[float] = None
) -> float:
    """
    Returns the bearing resistance at a bearing length of 'L_b', back-calculated from a
    published resistance, 'Q_r', at a bearing length of 'L_b_published'.

    The resistance reduces in proportion to the bearing length but is not increased above
    'Q_r' for longer bearings. If either length is None, 'Q_r' is returned.
    """
    if L_b_published is None or L_b is None:
        return Q_r
    return Q_r * min(L_b / L_b_published, 1.0)


### Built-up lumber: 'n_plies' vertical plies of 'b_ply' x 'd', side by side

# Compressive resistance of a built-up column buckling perpendicular to the faces of its
# plies, relative to a solid column of the same overall size (Cl. 6.5.5)
BUILTUP_COLUMN_FACTORS = {"nailed": 0.60, "bolted": 0.75, "split ring": 0.80}


def calculate_builtup_moment_resistance(
    b_ply: float,
    d: float,
    n_plies: int,
    f_b: float,
    E: float,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.9,
    L_u: Optional[float] = None,
    fastening: Optional[str] = None,
) -> float:
    """
    Returns the moment resistance of a built-up (or, with one ply, a solid) lumber member.
    Dimensions MUST BE millimeters and stresses MPa.

    K_Zb is that of a single ply. K_L is based on the overall width if the plies are
    fastened together, otherwise on the width of a single ply.
    """
    return builtup_moment_resistance_details(
        b_ply, d, n_plies, f_b, E, K_D, K_H, K_S, K_T, phi, L_u, fastening
    )[0]


def builtup_moment_resistance_details(
    b_ply: float,
    d: float,
    n_plies: int,
    f_b: float,
    E: float,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.9,
    L_u: Optional[float] = None,
    fastening: Optional[str] = None,
    overrides: Optional[dict[str, float]] = None,
    multipliers: Optional[dict[str, float]] = None,
) -> tuple[float, dict[str, float]]:
    """
    Returns (M_r, factors), see calculate_builtup_moment_resistance() and
    moment_resistance_details() for 'overrides' (K_Zb, K_L) and 'multipliers'
    """
    overrides = check_overrides(overrides, ("K_Zb", "K_L"))
    multipliers = dict(multipliers or {})
    S = n_plies * section_modulus_rect(b_ply, d)
    F_b = calc_Fb(f_b, K_T, K_H, K_D, K_S) * product(multipliers)
    K_Zb = overrides["K_Zb"] if "K_Zb" in overrides else calc_KZ(b_ply, d, ewp=False)
    b_lateral = b_ply if fastening is None else n_plies * b_ply
    K_L = overrides["K_L"] if "K_L" in overrides else calc_KL(b_lateral, d, E, F_b, K_S, K_T, L_u)
    M_r = calc_Mr(F_b, S, K_Zb, K_L, phi)
    factors = {"K_D": K_D, "K_H": K_H, "K_S": K_S, "K_T": K_T, **multipliers, "K_Zb": K_Zb, "K_L": K_L}
    return M_r, factors


def calculate_builtup_shear_resistance(
    b_ply: float, d: float, n_plies: int, f_v: float, **kwargs
) -> float:
    """
    Returns the shear resistance of a built-up (or, with one ply, a solid) lumber member,
    which is the sum of the resistances of its plies.

    'kwargs': the modification factors and phi, see calculate_shear_resistance()
    """
    return n_plies * calculate_shear_resistance(b_ply, d, f_v, ewp=False, **kwargs)


def builtup_shear_resistance_details(
    b_ply: float, d: float, n_plies: int, f_v: float, **kwargs
) -> tuple[float, dict[str, float]]:
    """
    Returns (V_r, factors), see calculate_builtup_shear_resistance() and
    shear_resistance_details()
    """
    V_r, factors = shear_resistance_details(b_ply, d, f_v, ewp=False, **kwargs)
    return n_plies * V_r, factors


def calculate_builtup_compressive_resistance(
    b_ply: float,
    d: float,
    n_plies: int,
    f_c: float,
    E_05: float,
    L_x: float,
    L_y: float,
    k_x: float = 1.0,
    k_y: float = 1.0,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.8,
    fastening: Optional[str] = None,
) -> float:
    """
    Returns the compressive resistance parallel to grain of a built-up (or, with one ply,
    a solid) lumber member about its governing axis, as per Cl. 6.5.5.

    Buckling in the direction of 'd': the plies each act over their full depth, so there is
        no reduction.
    Buckling perpendicular to the faces of the plies: the greater of the plies acting
        independently and, if they are fastened, a solid member of the same overall size
        multiplied by the factor in BUILTUP_COLUMN_FACTORS.

    'fastening': one of {'nailed', 'bolted', 'split ring'} or None if the plies are not
        fastened. It is assumed that the fasteners meet the requirements of the clause.
    """
    return builtup_compressive_resistance_details(
        b_ply, d, n_plies, f_c, E_05, L_x, L_y, k_x, k_y, K_D, K_H, K_S, K_T, phi, fastening
    )[0]


def builtup_compressive_resistance_details(
    b_ply: float,
    d: float,
    n_plies: int,
    f_c: float,
    E_05: float,
    L_x: float,
    L_y: float,
    k_x: float = 1.0,
    k_y: float = 1.0,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.8,
    fastening: Optional[str] = None,
    overrides: Optional[dict[str, float]] = None,
    multipliers: Optional[dict[str, float]] = None,
) -> tuple[float, dict[str, float]]:
    """
    Returns (P_r, factors) for the governing case, see
    calculate_builtup_compressive_resistance(). 'overrides' may give K_Zc (for every axis).
    When the fastened plies acting as a solid member govern, 'factors' includes
    K_built_up, the factor in BUILTUP_COLUMN_FACTORS.
    """
    overrides = check_overrides(overrides, ("K_Zc",))
    multipliers = dict(multipliers or {})
    F_c = calc_Fc(f_c, K_T, K_H, K_D, K_S) * product(multipliers)
    b = n_plies * b_ply
    A = area_rect(b, d)

    def axis(depth: float, L: float, k: float, built_up: float = 1.0) -> tuple:
        K_Zc = overrides["K_Zc"] if "K_Zc" in overrides else calc_KZc(depth, L)
        K_C = calc_KC(F_c, K_Zc, calc_Cc(L, depth, k), E_05, K_S, K_T)
        factors = {"K_Zc": K_Zc, "K_C": K_C}
        if built_up != 1.0:
            factors["K_built_up"] = built_up
        return built_up * calc_Pr(F_c, A, K_Zc, K_C, phi), factors

    x = axis(d, L_x, k_x)
    y = axis(b_ply, L_y, k_y)
    if n_plies > 1 and fastening is not None:
        y = max(y, axis(b, L_y, k_y, BUILTUP_COLUMN_FACTORS[fastening]), key=lambda a: a[0])
    P_r, axis_factors = min(x, y, key=lambda a: a[0])
    factors = {"K_D": K_D, "K_H": K_H, "K_S": K_S, "K_T": K_T, **multipliers, **axis_factors}
    return P_r, factors
