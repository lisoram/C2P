"""
Unit tables shared by Module 1 (checks: a converted value still matches its text) and
Module 2.5 (facts.in_mm: inch drawings converted to mm). Fixed standard values only.
"""

MM_PER_INCH = 25.4
UM_PER_UIN = 0.0254
# Roughness: the standard Ra series (µin -> µm) as drawings use it; 63 µin is 1.6 µm, not 1.6002
RA_SERIES_UIN_TO_UM = {
    1: 0.025,
    2: 0.05,
    4: 0.1,
    8: 0.2,
    16: 0.4,
    32: 0.8,
    63: 1.6,
    125: 3.2,
    250: 6.3,
    500: 12.5,
    1000: 25.0,
    2000: 50.0,
}
# ISO 1302 roughness grades: N1..N12 -> Ra in µm. A lookup, not a unit: N8 is Ra 3.2 µm, not 8.
N_GRADE_RA_UM = {
    1: 0.025,
    2: 0.05,
    3: 0.1,
    4: 0.2,
    5: 0.4,
    6: 0.8,
    7: 1.6,
    8: 3.2,
    9: 6.3,
    10: 12.5,
    11: 25.0,
    12: 50.0,
}
