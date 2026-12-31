import sizer.lumber_ewp as ewp_calcs
import math

def test_calculate_moment_resistance():
    # Test values are hand calculated
    # Design properties from Weyer (2024-03-12):
    # https://www.weyerhaeuser.com/woodproducts/document-library/document_library_detail/tj-9505/?view=yes

    # 3 1/2" x 11 7/8" LSL
    b = 3.5
    d = 11.875
    f_b = 4295.0
    E = 1.55e6

    test_mr_1 = ewp_calcs.calculate_moment_resistance(
        b,
        d,
        f_b,
        E,
        1.0,
        1.0,
        1.0,
        1.0,
        ewp=True
    )

    # 38x140 SPF No. 1/2
    b = 38
    d = 140
    f_b = 11.8
    E = 9500
    test_mr_2 = ewp_calcs.calculate_moment_resistance(
        b,
        d,
        f_b,
        E,
        1.0,
        1.0,
        1.0,
        1.0,
        ewp=False,
        units=False
    )

    # Hand calculated test value
    assert math.isclose(test_mr_1, 317972.6074)

    # Test value from Canadian Wood Handbook (2020)
    # Values are rounded so check that value is within 1%
    assert math.isclose(test_mr_2, 1.85e6, rel_tol=1e-2)


def test_calculate_shear_resistance():
    # Test values are hand calculated
    # Design properties from Weyer (2024-03-12):
    # https://www.weyerhaeuser.com/woodproducts/document-library/document_library_detail/tj-9505/?view=yes

    # 3 1/2" x 11 7/8" LSL
    b = 3.5
    d = 11.875
    f_v = 575.0

    test_vr_1 = ewp_calcs.calculate_shear_resistance(
        b,
        d,
        f_v,
        1.0,
        1.0,
        1.0,
        1.0,
        ewp=True
    )

    # 38x140 SPF No. 1/2
    b = 38
    d = 140
    f_v = 1.5
    test_vr_2 = ewp_calcs.calculate_shear_resistance(
        b,
        d,
        f_v,
        1.0,
        1.0,
        1.0,
        1.0,
        ewp=False,
    )

    # Hand calculated test value
    assert math.isclose(test_vr_1, 14339.0625)

    # Test value from Canadian Wood Handbook (2020)
    # Values are rounded so check that value is within 1%
    assert math.isclose(test_vr_2, 6700, rel_tol=1e-2)
