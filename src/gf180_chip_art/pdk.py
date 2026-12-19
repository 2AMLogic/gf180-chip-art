"""gf180mcuD (5 metal layers, 11 kA top metal) facts the generator relies on.

Every number here is read from the PDK's KLayout DRC deck
(libs.tech/klayout/tech/drc) or its 2.5D view (libs.tech/klayout/tech/d25),
not remembered, except the GDSII record bound at the end, which comes from
the stream format. ``tests/test_pdk_facts.py`` re-reads the PDK numbers from
an installed PDK when one is available, so a drifted value fails a test
instead of a precheck.
"""

from __future__ import annotations

from dataclasses import dataclass

DBU_UM = 0.001  # DRC rule DBU: the design database unit must be 0.001
GRID_UM = 0.005  # geom.rb OFFGRID: every vertex on a 5 nm grid
GRID_DBU = 5

# geom.rb ACUTE: only 0, 45, 90 and -45 degree edges are legal.
LEGAL_ANGLES = (0, 45, 90, 135)

# mslot.rb MSLOT.1: no metal may contain a 30 x 30 um square without slots.
MAX_UNSLOTTED_UM = 30.0
# metal.rb M#.2b / metaltop.rb MT.2b: "wide" is length and width > 10 um.
WIDE_UM = 10.0


@dataclass(frozen=True)
class Layer:
    name: str
    gds: tuple[int, int]
    min_width: float  # um
    min_space: float  # um
    wide_space: float  # um, spacing to a wide (>10 x 10 um) feature
    min_area: float  # um^2
    # z of the layer's top surface and its thickness, um (d25 view)
    z_top: float
    thickness: float
    # What the layer looks like from above: the reflector at its top surface.
    material: str


# Heights: gf180mcu.lyd25. Metal1 starts at 0.86 um, metals are 0.55 um,
# vias 0.60 um; Via4 is 0.90 um (MIM option B); Metal5 is 1.1925 um thick.
_M1_Z0 = 0.860
_M5_Z0 = 0.860 + 1.150 * 3 + 1.450

METALS: dict[str, Layer] = {
    "Metal1": Layer("Metal1", (34, 0), 0.23, 0.23, 0.30, 0.1444,
                    _M1_Z0 + 0.55, 0.55, "Al"),
    "Metal2": Layer("Metal2", (36, 0), 0.28, 0.28, 0.30, 0.1444,
                    _M1_Z0 + 1.15 + 0.55, 0.55, "Al"),
    "Metal3": Layer("Metal3", (42, 0), 0.28, 0.28, 0.30, 0.1444,
                    _M1_Z0 + 2.30 + 0.55, 0.55, "Al"),
    "Metal4": Layer("Metal4", (46, 0), 0.28, 0.28, 0.30, 0.1444,
                    _M1_Z0 + 3.45 + 0.55, 0.55, "Al"),
    # Top metal of a 5LM stack: metaltop.rb 11K section (MT.1/2a/2b/4).
    "Metal5": Layer("Metal5", (81, 0), 0.44, 0.46, 0.60, 0.5625,
                    _M5_Z0 + 1.1925, 1.1925, "Al"),
}

# Front-end layers are deliberately absent for now: floating poly and active
# need implant, well and density handling of their own (see the README's
# roadmap), and the template's logo shows the back-end alone is enough.
LAYERS: dict[str, Layer] = dict(METALS)

# Bottom of the top metal: the planarised dielectric surface that everything
# not covered by Metal5 sits under.
M5_BOTTOM_UM = _M5_Z0

# Boundary layers written around every artwork cell, as the template's logo
# does: PR boundary (0/0) and PMNDMY (152/5), which keeps the flow's dummy
# metal fill out of the artwork.
PR_BOUNDARY = (0, 0)
PMNDMY = (152, 5)

# A GDSII record's length is a two-byte count of its own bytes, header
# included, and a reader that keeps that count signed takes no record above
# 0x7FFF bytes. An XY record is a four-byte header and eight bytes a
# coordinate, and KLayout repeats a polygon's first point to close it, so
# 4094 is the most hull vertices a polygon can have and still be one record:
# 4095 points, 32764 bytes. KLayout's own reader takes a longer record's
# length as unsigned, which is how deepai_200 came to carry a polygon of
# 4240 vertices while passing every check here; a reader that keeps the
# length signed cannot read that record. So a committed macro may not carry
# a record above the bound: write_macro splits polygons at it, and
# tests/test_committed_macros.py reads every committed GDS's records raw.
GDS2_MAX_RECORD_BYTES = 0x7FFF
GDS2_MAX_VERTEX_COUNT = (GDS2_MAX_RECORD_BYTES - 4) // 8 - 1


def layer(name: str) -> Layer:
    try:
        return LAYERS[name]
    except KeyError:
        raise KeyError(f"unknown layer {name!r}; known: {', '.join(LAYERS)}") from None


def snap(um: float) -> int:
    """um -> dbu, rounded to the 5 nm manufacturing grid."""
    return int(round(um / GRID_UM)) * GRID_DBU


def snap_up(um: float) -> int:
    """um -> dbu, rounded *up* to the grid (for minimum dimensions)."""
    import math

    return int(math.ceil(um / GRID_UM - 1e-9)) * GRID_DBU
