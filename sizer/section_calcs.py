"""Section properties of rectangular members, and the Euler buckling load."""

import math


def area_rect(b: float, d: float) -> float:
    """
    Returns the calculated area for a rectangle.
    Assumes 'b' and 'd' have the same units.
    """
    return b * d


def moi_rect(b: float, d: float) -> float:
    """
    Returns the calculated moment of inertia for a rectangle.
    Assumes 'b' and 'd' have the same units.
    """
    return b * d**3 / 12


def section_modulus_rect(b: float, d: float) -> float:
    """
    Returns the calculated section modulus for a rectangle.
    Assumes 'b' and 'd' have the same units.
    """
    return b * d**2 / 6


def calculate_EI(b: float, d: float, E: float) -> float:
    """
    Returns EI for a rectangular section
    """
    return moi_rect(b, d) * E


def euler_buckling_load(l: float, E: float, I: float, k: float) -> float:
    """
    Returns the critical Euler buckling load for an axially
    loaded member.

    'l': length
    'E': Elastic modulus
    'I': Moment of inertia
    'k': Effective length factor

    This function assumes consistent units are used for each parameter.
    """
    return (math.pi**2 * E * I) / (k * l) ** 2
