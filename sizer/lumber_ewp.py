from math import sqrt
from typing import Optional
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
    S = section_modulus_rect(b, d)
    F_b = calc_Fb(f_b, K_T, K_H, K_D, K_S)
    K_Zb = calc_KZ(b, d, ewp, units=units)
    K_L = calc_KL(b, d, E, F_b, K_S, K_T, L_u)
    M_r = calc_Mr(F_b, S, K_Zb, K_L, phi)
    return M_r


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
    A_n = area_rect(b, d)
    F_v = calc_Fv(f_v, K_T, K_H, K_D, K_S)
    K_Zv = calc_KZ(b, d, ewp, units)
    V_r = calc_Vr(F_v, A_n, K_Zv, phi)
    return V_r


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
    A_b = area_rect(b, d)
    F_cp = calc_Fcp(f_cp, K_T, K_H, K_D, K_S)
    K_B = calc_KB(L_b)
    K_Zcp = calc_KZcp(L_b, d_plate, units)
    Q_r = calc_Qr(F_cp, A_b, K_B, K_Zcp, phi)
    return Q_r


def calc_Mr(F_b: float, S: float, K_Zb: float, K_L: float, phi: float = 0.9) -> float:
    """
    Returns M_r for lumber and EWP as determined by Cl. 6.5.3.1
    'F_b': bending resistance
    'K_Zb': size factor
    'K_L': lateral stability factor
    'phi': material resistance factor
    """
    return phi * F_b * S * K_Zb * K_L


def calc_Vr(F_v: float, A_n: float, K_Zv: float, K_L: float, phi: float = 0.9) -> float:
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
) -> float:
    """
    Returns KL as per cl. 6.5.3.2 and cl. 7.5.6.4.

    Cl. 6.5.3.2.3 has additional provisions that allow KL to be taken as unity
    provided a series of restraint conditions are met. Review this clause if
    comparing results to published sources seem to vary from this calcualted
    value.

    if L_u is None then 1.0 is returned

    Assumes that member is blocked at each support to take advantage of
    Cl. 6.5.3.2.3 a)
    """
    if d / b <= 4.0 or L_u is None:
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
