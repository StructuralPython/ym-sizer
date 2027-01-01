"""
CSA O86 resistances particular to glulam: shear with C_V (Cl. 7.5.7) and moment with the
size factor K_Zbg (Cl. 7.5.6.5). The factors that glulam shares with lumber (F_b, K_L, ...)
are in sizer.lumber_ewp.

Dimensions in mm, stresses in MPa, forces in N.
"""

from math import inf
from typing import Optional

import numpy as np

from sizer.lumber_ewp import calc_Fb, calc_KL, calc_Mr, check_overrides, product
from sizer.section_calcs import section_modulus_rect

__all__ = [
    "calculate_shear_resistance",
    "shear_resistance_details",
    "calculate_glulam_moment_resistance",
    "glulam_moment_resistance_details",
    "calc_Fv",
    "calc_Ag",
    "calc_Z_factor",
    "calc_Cv",
    "calc_G",
    "shear_segments",
    "calc_Vr",
    "calc_KZbg",
    "calc_KL",
]


def calculate_shear_resistance(
    b: float,
    d: float,
    l: float,
    fv: float,
    shear_force_arrays: np.ndarray,
    beam_force_node_locs: list[float],
    Wf: float,
    phi: float = 0.9,
    KD: float = 1.0,
    KS: float = 1.0,
    KT: float = 1.0,
    KH: float = 1.0,
) -> float:
    """
    Returns the shear resistance of a glulam beam according to CSA O86-14, as the total
    transverse load, W_r, that the beam can resist. Compare it with 'Wf', NOT with the
    maximum shear force.

    'b': beam width in mm
    'd': beam depth in mm
    'l': beam length in mm
    'shear_force_arrays': a 2xn numpy array where the first row is x coords
        and the second row is shear force values
    'beam_force_node_locs': an sorted list of beam nodes where either:
        - the beam start or beam end occurs (i.e. start and end nodes)
        - a point support is located
        - a point load is located
        What the node represents (node, point load, or support) is irrelevant
        for the purpose of this function.
    'Wf': The total factored magnitude of all loads applied transversely
        to the member.

    Current implementation ignores notches
    """
    return shear_resistance_details(
        b, d, l, fv, shear_force_arrays, beam_force_node_locs, Wf, phi, KD, KH, KS, KT
    )[0]


def shear_resistance_details(
    b: float,
    d: float,
    l: float,
    f_v: float,
    shear_force_arrays: np.ndarray,
    beam_force_node_locs: list[float],
    Wf: float,
    phi: float = 0.9,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    overrides: Optional[dict[str, float]] = None,
    multipliers: Optional[dict[str, float]] = None,
) -> tuple[float, dict[str, float]]:
    """
    Returns (W_r, factors) where 'factors' is every modification factor used, by name.
    Arguments as calculate_shear_resistance(), and 'multipliers': additional factors that
    multiply f_v, as K_D, K_H, K_S and K_T do. No factor can be overridden.
    """
    check_overrides(overrides, ())
    multipliers = dict(multipliers or {})
    Fv = calc_Fv(f_v, K_D, K_S, K_T, K_H) * product(multipliers)
    Ag = calc_Ag(b, d)
    # Ignore notch in this implementation
    Z_factor = calc_Z_factor(b, d, l)
    Cv = calc_Cv(shear_force_arrays, beam_force_node_locs, Wf)
    Vr = calc_Vr(phi, Fv, Ag, Cv, Z_factor)
    factors = {"K_D": K_D, "K_H": K_H, "K_S": K_S, "K_T": K_T, **multipliers, "C_V": Cv, "Z": Z_factor}
    return Vr, factors


def calc_Fv(fv: float, KD: float, KS: float, KT: float, KH: float) -> float:
    """
    Calculates Fv as per Cl. 7.5.7.2.1
    """
    return fv * KD * KH * KS * KT


def calc_Ag(b: float, d: float) -> float:
    """
    Calculates the gross cross sectional area of the beam
    """
    return b * d


def calc_Z_factor(b: float, d: float, l: float) -> float:
    """
    Returns the volume correction factor as per Cl. 7.5.7.2.1
    """
    return ((b / 1000) * (d / 1000) * (l / 1000))**-0.18


def calc_Cv(shear_force_arrays: np.ndarray, beam_force_node_locs: list[float], Wf: float) -> float:
    """
    Returns the value of Cv as per Cl. 7.5.7.3

    The beam is divided into segments at each of 'beam_force_node_locs' and wherever the
    shear changes sign. The shears at the ends of each segment are the values just inside
    of it, because the shear jumps at point loads and supports. The array should have
    points close to both sides of each jump.

    Returns math.inf if there is no shear.
    """
    G_vals = [
        calc_G(x, V)
        for start, end in zip(beam_force_node_locs, beam_force_node_locs[1:])
        for x, V in shear_segments(shear_force_arrays, start, end)
    ]
    if sum(G_vals) == 0:
        return inf
    if Wf <= 0:
        raise ValueError(f"There is shear in the beam but no total transverse load, {Wf=}")
    L = beam_force_node_locs[-1] - beam_force_node_locs[0]
    return 1.825 * Wf * (L / sum(G_vals))**0.2


def calc_G(x: np.ndarray, V: np.ndarray) -> float:
    """
    Returns the value of G as per Cl. 7.5.7.3 for one segment of a beam, in which the shear,
    'V', does not jump or change sign
    """
    VA, VB = abs(V[0]), abs(V[-1])
    VC = abs(np.interp((x[0] + x[-1]) / 2, x, V))
    return float((x[-1] - x[0]) * (VA**5 + VB**5 + 4 * VC**5))


def shear_segments(
    shear_force_arrays: np.ndarray, start: float, end: float
) -> list[tuple[np.ndarray, np.ndarray]]:
    """
    Returns the (x, V) arrays between 'start' and 'end', split where V changes sign
    """
    if end <= start:
        return []
    x_all, V_all = shear_force_arrays
    # Points at a jump are not inside, even if they are off by floating point error
    margin = 1e-7 * (x_all[-1] - x_all[0])
    inside = (x_all > start + margin) & (x_all < end - margin)
    x, V = x_all[inside], V_all[inside]
    if len(x) < 2:
        x = np.array([start, end])
        V = np.interp(x, x_all, V_all)
    else:
        # Extend the shear inside of the segment out to its ends
        V_start = V[0] - (V[1] - V[0]) / (x[1] - x[0]) * (x[0] - start)
        V_end = V[-1] + (V[-1] - V[-2]) / (x[-1] - x[-2]) * (end - x[-1])
        x = np.array([start, *x, end])
        V = np.array([V_start, *V, V_end])

    # Add a point at each change of sign which is between points, then split at the zeros
    i = np.flatnonzero(V[:-1] * V[1:] < 0)
    x_zeros = x[i] - V[i] * (x[i + 1] - x[i]) / (V[i + 1] - V[i])
    x, V = np.insert(x, i + 1, x_zeros), np.insert(V, i + 1, 0.0)
    zeros = np.flatnonzero(V == 0)
    splits = [0, *zeros[(zeros > 0) & (zeros < len(x) - 1)], len(x) - 1]
    return [(x[a:b + 1], V[a:b + 1]) for a, b in zip(splits, splits[1:])]




def calc_Vr(phi: float, Fv: float, Ag: float, Cv: float, Z_factor: float) -> float:
    """
    Returns the value of Vr as per Cl. 7.5.7.2.1
    """
    return phi * Fv * 0.48 * Ag * Cv * Z_factor


def calculate_glulam_moment_resistance(
    b: float,
    d: float,
    L: float,
    f_b: float,
    E: float,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.9,
    L_u: Optional[float] = None,
    b_lam: Optional[float] = None,
) -> float:
    """
    Returns the moment resistance of a straight glulam member as per Cl. 7.5.6.5, which is
    the lesser of the resistances with the size factor and the lateral stability factor.
    Dimensions MUST BE millimeters and stresses MPa.

    'L': length for the size factor. The beam length is conservative; the clause uses the
        length between points of zero moment.
    'L_u': Unsupported length. If None, then K_L is calculated as 1.0
    'b_lam': width of the widest piece in the laminations. If None, then 'b' is used.
    """
    return glulam_moment_resistance_details(
        b, d, L, f_b, E, K_D, K_H, K_S, K_T, phi, L_u, b_lam
    )[0]


def glulam_moment_resistance_details(
    b: float,
    d: float,
    L: float,
    f_b: float,
    E: float,
    K_D: float = 1.0,
    K_H: float = 1.0,
    K_S: float = 1.0,
    K_T: float = 1.0,
    phi: float = 0.9,
    L_u: Optional[float] = None,
    b_lam: Optional[float] = None,
    overrides: Optional[dict[str, float]] = None,
    multipliers: Optional[dict[str, float]] = None,
) -> tuple[float, dict[str, float]]:
    """
    Returns (M_r, factors), see calculate_glulam_moment_resistance(). Both K_Zbg and K_L
    are in 'factors'; the lesser governs. 'overrides' may give K_Zbg or K_L, and
    'multipliers' multiply f_b, as K_D, K_H, K_S and K_T do.
    """
    overrides = check_overrides(overrides, ("K_Zbg", "K_L"))
    multipliers = dict(multipliers or {})
    S = section_modulus_rect(b, d)
    F_b = calc_Fb(f_b, K_T, K_H, K_D, K_S) * product(multipliers)
    if "K_Zbg" in overrides:
        K_Zbg = overrides["K_Zbg"]
    else:
        K_Zbg = calc_KZbg(b if b_lam is None else b_lam, d, L)
    if "K_L" in overrides:
        K_L = overrides["K_L"]
    else:
        K_L = calc_KL(b, d, E, F_b, K_S, K_T, L_u, max_ratio=2.5)
    M_r = min(calc_Mr(F_b, S, K_Zbg, 1.0, phi), calc_Mr(F_b, S, 1.0, K_L, phi))
    factors = {"K_D": K_D, "K_H": K_H, "K_S": K_S, "K_T": K_T, **multipliers, "K_Zbg": K_Zbg, "K_L": K_L}
    return M_r, factors


def calc_KZbg(b: float, d: float, L: float) -> float:
    """
    Returns the glulam size factor for bending as per Cl. 7.5.6.5
    """
    return min((130 / b)**0.1 * (610 / d)**0.1 * (9100 / L)**0.1, 1.3)
