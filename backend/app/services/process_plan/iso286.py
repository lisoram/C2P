"""
ISO 286-1 standard tolerance grades: the IT grade a size tolerance corresponds to.

Source: ISO 286-1:2010, Table 1 "Numerical values of standard tolerance grades IT for
nominal sizes up to 3 150 mm", here only nominal sizes up to 500 mm, grades IT1 to IT18,
values in micrometres. Checked by the team against a published ISO 286 table (22 Dec 2026).
A fixed international standard, kept in code like Module 2.5's ISO 1302 N-grade table.

Sizes above 500 mm are not in this table: no grade is derived for them.
"""

from dataclasses import dataclass

# (above mm, up to and including mm): IT1 .. IT18 in µm
IT_TABLE_UM: tuple[tuple[float, float, tuple[float, ...]], ...] = (
    (0, 3, (0.8, 1.2, 2, 3, 4, 6, 10, 14, 25, 40, 60, 100, 140, 250, 400, 600, 1000, 1400)),
    (3, 6, (1, 1.5, 2.5, 4, 5, 8, 12, 18, 30, 48, 75, 120, 180, 300, 480, 750, 1200, 1800)),
    (6, 10, (1, 1.5, 2.5, 4, 6, 9, 15, 22, 36, 58, 90, 150, 220, 360, 580, 900, 1500, 2200)),
    (10, 18, (1.2, 2, 3, 5, 8, 11, 18, 27, 43, 70, 110, 180, 270, 430, 700, 1100, 1800, 2700)),
    (18, 30, (1.5, 2.5, 4, 6, 9, 13, 21, 33, 52, 84, 130, 210, 330, 520, 840, 1300, 2100, 3300)),
    (30, 50, (1.5, 2.5, 4, 7, 11, 16, 25, 39, 62, 100, 160, 250, 390, 620, 1000, 1600, 2500, 3900)),
    (50, 80, (2, 3, 5, 8, 13, 19, 30, 46, 74, 120, 190, 300, 460, 740, 1200, 1900, 3000, 4600)),
    (80, 120, (2.5, 4, 6, 10, 15, 22, 35, 54, 87, 140, 220, 350, 540, 870, 1400, 2200, 3500, 5400)),
    (120, 180, (3.5, 5, 8, 12, 18, 25, 40, 63, 100, 160, 250, 400, 630, 1000, 1600, 2500, 4000, 6300)),
    (180, 250, (4.5, 7, 10, 14, 20, 29, 46, 72, 115, 185, 290, 460, 720, 1150, 1850, 2900, 4600, 7200)),
    (250, 315, (6, 8, 12, 16, 23, 32, 52, 81, 130, 210, 320, 520, 810, 1300, 2100, 3200, 5200, 8100)),
    (315, 400, (7, 9, 13, 18, 25, 36, 57, 89, 140, 230, 360, 570, 890, 1400, 2300, 3600, 5700, 8900)),
    (400, 500, (8, 10, 15, 20, 27, 40, 63, 97, 155, 250, 400, 630, 970, 1550, 2500, 4000, 6300, 9700)),
)  # fmt: skip
FIRST_GRADE = 1  # IT_TABLE_UM rows start at IT1


@dataclass(frozen=True)
class GradeFromBand:
    """The loosest grade whose standard tolerance is not larger than the band, or why none."""

    grade: int | None
    size_range: tuple[float, float] | None = None
    width_um: float | None = None  # standard tolerance of `grade`
    next_width_um: float | None = None  # of the next looser grade (None after IT18)
    problem: str | None = None


def row_for(size_mm: float) -> tuple[float, float, tuple[float, ...]] | None:
    """The table row for a nominal size: above `a`, up to and including `b`."""
    return next((row for row in IT_TABLE_UM if row[0] < size_mm <= row[1]), None)


def grade_from_band(size_mm: float, band_mm: float) -> GradeFromBand:
    row = row_for(size_mm)
    if row is None:
        return GradeFromBand(None, problem=f"size {size_mm:g} mm is outside the ISO 286-1 table")
    a, b, widths = row
    band_um = round(band_mm * 1000, 3)  # mm -> µm, without float noise
    if band_um <= 0:
        return GradeFromBand(None, (a, b), problem=f"band {band_mm:g} mm is not positive")
    fitting = [i for i, w in enumerate(widths) if w <= band_um]
    if not fitting:
        return GradeFromBand(
            None,
            (a, b),
            problem=f"band {band_mm:g} mm is tighter than IT{FIRST_GRADE} "
            f"({widths[0] / 1000:g} mm) for sizes {a:g}-{b:g} mm",
        )
    i = fitting[-1]
    return GradeFromBand(
        grade=i + FIRST_GRADE,
        size_range=(a, b),
        width_um=widths[i],
        next_width_um=widths[i + 1] if i + 1 < len(widths) else None,
    )
