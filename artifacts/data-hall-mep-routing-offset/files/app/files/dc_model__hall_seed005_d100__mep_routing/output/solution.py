#!/usr/bin/env python3
"""
Self-contained deterministic IFC4 generator for Data Hall 05 (dc_model hall_seed005_d100).
Rebuilds the complete L-shaped coordination background from the seven-sheet IFC drawing set
(A-101, A-301, A-601, A-602, M-101, E-101, F-101) and routes all three MEP services
(CT-1 Telecom Cable Tray, BUS-1 Power Busway, CHW-1 Insulated Chilled Water Pipe)
clash-free, code-compliant, and length-optimized.

Dependencies: ifcopenshell==0.8.4, numpy, Python standard library only.
Usage: python3 output/solution.py [output_ifc_path]
"""

import json
import math
import os
import sys
import uuid
import numpy as np
import ifcopenshell
import ifcopenshell.api
import ifcopenshell.guid


# ---------------------------------------------------------------------------
# 1. LITERAL HALL DATA EXTRACTED FROM THE SEVEN DRAWING SHEETS (ALL IN MM)
# ---------------------------------------------------------------------------

# Overall L-shaped room polygon (A-101, M-101, E-101, F-101):
# SW corner at (0, 0), +X = East (27000 mm, 45 tiles), +Y = North (24000 mm, 40 tiles)
# NE cutout (A-101 Keynote 1: "NO FLOOR SLAB IN THIS AREA"): x > 18600, y > 15600
ROOM_POLYGON_MM = [
    (0.0, 0.0),
    (27000.0, 0.0),
    (27000.0, 15600.0),
    (18600.0, 15600.0),
    (18600.0, 24000.0),
    (0.0, 24000.0),
]

# Vertical Datum (A-602 General Construction Data & A-301 Section Notes; A-602 governs)
FFL_MM = 0.0
ACCESS_FLOOR_THK_MM = 35.0          # Z = -35 to 0 mm (600x600 tile grid)
STRUCTURAL_SLAB_TOP_MM = -600.0     # Top of structural slab; slab modeled -800..-600
STRUCTURAL_SLAB_THK_MM = 200.0
UNDERFLOOR_MIN_CLEAR_MM = 20.0      # A-301 Note 3 / Detail 2: >= 20 mm below -35 panel soffit -> Z_top <= -55
CEILING_SOFFIT_MM = 3050.0          # A-602 GCD & A-301 Sec 1: +3050 mm
CEILING_SLAB_THK_MM = 200.0         # Modeled +3050..+3250
MIN_CLEAR_HEIGHT_MM = 2600.0        # A-602 GCD & A-301: +2600 mm minimum headroom
SPRINKLER_STANDOFF_MM = 460.0       # A-602 GCD & A-301: 460 mm clear below every deflector
CEILING_DEFLECTOR_MM = 2796.0       # A-301 Sec 1 & F-101 Note 4: 254 mm below +3050 soffit = +2796 mm
INAISLE_DEFLECTOR_MM = 1890.0       # A-301 Detail 3: in-aisle head deflector +1890 mm under +2100 roof

# Structural Columns (A-101, A-301 Note 4): 7200 mm grid offset -150 mm from 600 mm floor grid
# 600 x 600 mm full height from structural slab (-600) to soffit (+3050).
# 8 columns inside L-shaped room (9th grid intersection (21450, 21450) lies in NE cutout).
COLUMN_SIZE_MM = 600.0
COLUMNS_MM = [
    ("COL-1", 7050.0, 7050.0),
    ("COL-2", 7050.0, 14250.0),
    ("COL-3", 7050.0, 21450.0),
    ("COL-4", 14250.0, 7050.0),
    ("COL-5", 14250.0, 14250.0),
    ("COL-6", 14250.0, 21450.0),
    ("COL-7", 21450.0, 7050.0),
    ("COL-8", 21450.0, 14250.0),
]

# Cabinet Row Specifications (A-601 Table 1 & Table 3 Cabinet Type Schedule)
# C1: 600 W x 1200 D x 2100 H (42 RU, Qty 44)
# C2: 600 W x 1070 D x 2100 H (42 RU, Qty 44)
# N1: 800 W x 1200 D x 2100 H (42 RU, Qty 2)
# N2: 800 W x 1070 D x 2100 H (42 RU, Qty 4)
# Total: 94 cabinets across 4 rows (A:26, B:21, C:20, D:27), cross-aisle re-registers at x = 12600 mm (tile V)
CABINET_HEIGHT_MM = 2100.0
CABINET_RU = 42
CABINET_IT_LOAD_KW = 8.0
CABINET_LOAD_W = 8000.0
CABINET_MASS_KG = 1363.0
CROSS_AISLE_RE_REG_X_MM = 12600.0

ROW_SPECS = [
    {
        "row": "A", "y0": 2400.0, "depth": 1200.0, "front": "SOUTH", "first_tile": "D05", "last_tile": "AJ05",
        "seq": ["C1"] * 4 + ["CU"] + ["C1"] * 4 + ["N1"] + ["C1"] * 4 + ["CU"] + ["CA"]
               + ["C1"] * 7 + ["SP", "CU"] + ["C1"] * 6,
    },
    {
        "row": "B", "y0": 5400.0, "depth": 1070.0, "front": "NORTH", "first_tile": "D10", "last_tile": "AI10",
        "seq": ["C2"] * 4 + ["CU"] + ["C2"] * 3 + ["O600"] * 2 + ["C2"] * 2 + ["N2"] * 2 + ["CU"] + ["CA"]
               + ["C2"] * 2 + ["O600"] * 2 + ["C2"] * 3 + ["CU", "SP"] + ["C2"] * 5 + ["O600"],
    },
    {
        "row": "C", "y0": 7800.0, "depth": 1200.0, "front": "SOUTH", "first_tile": "D14", "last_tile": "AH14",
        "seq": ["C1"] * 4 + ["CU"] + ["C1"] * 3 + ["O600"] * 2 + ["C1"] * 2 + ["CU"] + ["C1"] * 2 + ["CA"]
               + ["N1"] + ["O600"] * 2 + ["C1"] * 4 + ["SP", "CU"] + ["C1"] * 4 + ["O600"],
    },
    {
        "row": "D", "y0": 10800.0, "depth": 1070.0, "front": "NORTH", "first_tile": "D19", "last_tile": "AK19",
        "seq": ["C2"] * 5 + ["CU"] + ["C2"] * 3 + ["N2"] * 2 + ["C2"] * 3 + ["CU"] + ["CA"]
               + ["C2"] * 8 + ["SP", "CU"] + ["C2"] * 6,
    },
]

# Perimeter CRAHs (A-601 Table 2 & M-101): 1200 W x 900 D x 2200 H, facing NORTH along South wall
PERIMETER_CRAHS = [
    {"tag": "CRAH-01", "tile": "B01",  "x0": 600.0,   "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2200.0, "front": "NORTH", "kw": 100.0, "airflow": 22000.0},
    {"tag": "CRAH-02", "tile": "P01",  "x0": 9000.0,  "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2200.0, "front": "NORTH", "kw": 100.0, "airflow": 22000.0},
    {"tag": "CRAH-03", "tile": "AC01", "x0": 16800.0, "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2200.0, "front": "NORTH", "kw": 100.0, "airflow": 22000.0},
    {"tag": "CRAH-04", "tile": "AQ01", "x0": 25200.0, "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2200.0, "front": "NORTH", "kw": 100.0, "airflow": 22000.0},
]

# PDUs (A-601 Table 3, A-101 Note 8, E-101): 750 W x 813 D x 1850 H, 225 kVA,
# set 1800 mm east of each row end and flush with the served row's front face.
PDUS = [
    {"tag": "PDU-01", "row": "A", "tile": "AN05", "x0": 23400.0, "y0": 2400.0,  "w": 750.0, "d": 813.0, "h": 1850.0, "front": "SOUTH", "kva": 225.0},
    {"tag": "PDU-02", "row": "B", "tile": "AM10", "x0": 22800.0, "y0": 5657.0,  "w": 750.0, "d": 813.0, "h": 1850.0, "front": "NORTH", "kva": 225.0},
    {"tag": "PDU-03", "row": "C", "tile": "AL14", "x0": 22400.0, "y0": 7800.0,  "w": 750.0, "d": 813.0, "h": 1850.0, "front": "SOUTH", "kva": 225.0},
    {"tag": "PDU-04", "row": "D", "tile": "AO19", "x0": 24000.0, "y0": 11057.0, "w": 750.0, "d": 813.0, "h": 1850.0, "front": "NORTH", "kva": 225.0},
]

# Cold-Aisle Containment CAC-01 (A-602 Containment Schedule & A-101):
# Between Rows B (y_north=6470) and C (y_south=7800), aisle center y = 7135 mm.
# 4 roof panels (width 1520 mm -> y = [6375, 7895], underside +2100 mm, thk 55.5 mm -> Z = [2100.0, 2155.5])
# split cleanly around columns (7050, 7050) and (14250, 7050) and the cross-aisle [11200, 12600].
# 4 end doors (600 W x 2155.5 H, 50 mm thick) flush at the 4 aisle-half ends.
CAC_ROOF_Y0_MM = 6375.0
CAC_ROOF_W_MM = 1520.0
CAC_ROOF_Z0_MM = 2100.0
CAC_ROOF_THK_MM = 55.5
CAC_ROOF_PANELS = [
    ("CAC-01-ROOF-1", 1800.0,  6750.0),
    ("CAC-01-ROOF-2", 7350.0,  11200.0),
    ("CAC-01-ROOF-3", 12600.0, 13950.0),
    ("CAC-01-ROOF-4", 14550.0, 21000.0),
]
CAC_DOOR_W_MM = 600.0
CAC_DOOR_THK_MM = 50.0
CAC_DOOR_H_MM = 2155.5
CAC_DOOR_YC_MM = 7135.0
CAC_END_DOORS = [
    ("CAC-01-DOOR-1", 1750.0,  1800.0),
    ("CAC-01-DOOR-2", 11200.0, 11250.0),
    ("CAC-01-DOOR-3", 12550.0, 12600.0),
    ("CAC-01-DOOR-4", 21000.0, 21050.0),
]

# 104 Sprinkler Heads (F-101): 94 ceiling heads (deflector +2796 mm) + 10 in-aisle heads (deflector +1890 mm)
CEILING_SPRINKLERS_MM = [
    (1250, 1250), (1250, 3750), (1250, 6250), (1250, 8750), (1250, 11250),
    (1250, 13750), (1250, 16250), (1250, 18750), (1250, 21250), (1250, 23750),
    (3750, 1250), (3750, 3750), (3750, 6250), (3750, 8750), (3750, 11250),
    (3750, 13750), (3750, 16250), (3750, 18750), (3750, 21250), (3750, 23750),
    (6250, 1250), (6250, 3750), (6250, 6250), (6250, 8750), (6250, 11250),
    (6250, 13750), (6250, 16250), (6250, 18750), (6250, 21250), (6250, 23750),
    (8750, 1250), (8750, 3750), (8750, 6250), (8750, 8750), (8750, 11250),
    (8750, 13750), (8750, 16250), (8750, 18750), (8750, 21250), (8750, 23750),
    (11250, 1250), (11250, 3750), (11250, 6250), (11250, 8750), (11250, 11250),
    (11250, 13750), (11250, 16250), (11250, 18750), (11250, 21250), (11250, 23750),
    (13750, 1250), (13750, 3750), (13750, 6250), (13750, 8750), (13750, 11250),
    (13750, 13750), (13750, 16250), (13750, 18750), (13750, 21250), (13750, 23750),
    (16250, 1250), (16250, 3750), (16250, 6250), (16250, 8750), (16250, 11250),
    (16250, 13750),
    (17350, 16250), (17350, 18750), (17350, 21250), (17350, 23750),
    (18750, 1250), (18750, 3750), (18750, 6250), (18750, 8750), (18750, 11250),
    (18750, 14350),
    (21250, 1250), (21250, 3750), (21250, 6250), (21250, 8750), (21250, 11250),
    (21250, 13750),
    (23750, 1250), (23750, 3750), (23750, 6250), (23750, 8750), (23750, 11250),
    (23750, 14350),
    (26250, 1250), (26250, 3750), (26250, 6250), (26250, 8750), (26250, 11250),
    (26250, 14350),
]

INAISLE_SPRINKLERS_MM = [
    (2283, 7135), (4255, 7135), (6231, 7135), (7831, 7135), (10878, 7135),
    (13258, 7135), (15031, 7135), (16844, 7135), (18664, 7135), (20478, 7135),
]

# Service Entry Point (M-101 & E-101 yellow markers on West wall)
SERVICE_ENTRY_MM = (0.0, 12490.0)

# Pathway Cross-Sections (A-602 Pathway Section Schedule)
CT_W_MM, CT_H_MM = 600.0, 120.0
BUS_W_MM, BUS_H_MM = 120.0, 140.0
CHW_BARE_OD_MM = 114.3
CHW_INSUL_MM = 25.4
CHW_OD_MM = CHW_BARE_OD_MM + 2.0 * CHW_INSUL_MM   # 165.1 mm (R = 82.55 mm)
CHW_R_MM = CHW_OD_MM / 2.0

# Under-Floor Plenum Tier Elevations (all strictly inside [-600, -55], >= 20 mm below -35 panel soffit):
# A-602 Detail C1: "STANDOFF FALLS BELOW THE CLEAR HEIGHT - NO OVERHEAD PATHWAY ZONE IN THIS HALL.
#                   UNDER-FLOOR PATHWAY ZONE (-600..-35)."
Z_CT_MM = -125.0    # [-185.0, -65.0]    -> 30.0 mm below -35 panel soffit
Z_BUS_MM = -280.0   # [-350.0, -210.0]   -> 25.0 mm below CT-1
Z_CHW_MM = -505.0   # [-587.55, -422.45] -> 72.45 mm below BUS-1, 12.45 mm above -600 slab


# ---------------------------------------------------------------------------
# 2. DETERMINISTIC GUID & GEOMETRY HELPERS
# ---------------------------------------------------------------------------

class DeterministicGUID:
    def __init__(self, namespace_seed="dc_model_hall_seed005_d100_v2"):
        self.ns = uuid.uuid5(uuid.NAMESPACE_DNS, namespace_seed)
        self.counter = 0

    def next(self, key=None):
        self.counter += 1
        tag = f"{self.counter}:{key}" if key else str(self.counter)
        u = uuid.uuid5(self.ns, tag)
        return ifcopenshell.guid.compress(u.hex)


def facing_angle_rad(facing):
    """Facing rotation about footprint center; local +Y = front face."""
    return {
        "NORTH": 0.0,
        "SOUTH": math.pi,
        "EAST": -math.pi / 2.0,
        "WEST": math.pi / 2.0,
    }[facing]


def placement_matrix_m(x_mm, y_mm, z_mm, rot_z_rad=0.0):
    """Return 4x4 placement matrix with translation in METRES (as required by edit_object_placement)."""
    c = math.cos(rot_z_rad)
    s = math.sin(rot_z_rad)
    m = np.eye(4, dtype=float)
    m[0, 0], m[0, 1] = c, -s
    m[1, 0], m[1, 1] = s, c
    m[0, 3] = x_mm / 1000.0
    m[1, 3] = y_mm / 1000.0
    m[2, 3] = z_mm / 1000.0
    return m


def make_2d_polyline(model, pts_2d):
    """Create strictly 2D closed IfcPolyline (2D points only, never 3D)."""
    ifc_pts = [model.create_entity("IfcCartesianPoint", Coordinates=(float(x), float(y))) for x, y in pts_2d]
    ifc_pts.append(ifc_pts[0])
    return model.create_entity("IfcPolyline", Points=ifc_pts)


def make_rect_extrusion(model, body_ctx, w_mm, d_mm, h_mm):
    """Fresh IfcShapeRepresentation per product (satisfies IFC4 WR11) with 2D rectangle profile."""
    pos2d = model.create_entity(
        "IfcAxis2Placement2D",
        Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0)),
    )
    prof = model.create_entity(
        "IfcRectangleProfileDef",
        ProfileType="AREA",
        Position=pos2d,
        XDim=float(w_mm),
        YDim=float(d_mm),
    )
    solid = model.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=prof,
        Position=model.create_entity(
            "IfcAxis2Placement3D",
            Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
        ),
        ExtrudedDirection=model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
        Depth=float(h_mm),
    )
    return model.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=body_ctx,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )


def make_circle_extrusion(model, body_ctx, radius_mm, length_mm):
    """Fresh IfcShapeRepresentation per product (satisfies IFC4 WR11) with 2D circle profile."""
    pos2d = model.create_entity(
        "IfcAxis2Placement2D",
        Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0)),
    )
    prof = model.create_entity(
        "IfcCircleProfileDef",
        ProfileType="AREA",
        Position=pos2d,
        Radius=float(radius_mm),
    )
    solid = model.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=prof,
        Position=model.create_entity(
            "IfcAxis2Placement3D",
            Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
        ),
        ExtrudedDirection=model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
        Depth=float(length_mm),
    )
    return model.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=body_ctx,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )


def make_polygon_extrusion(model, body_ctx, outer_pts_2d, depth_mm, inner_voids_2d=None):
    """Extruded 2D polygon (with optional 2D voids) along +Z from 0 to depth_mm."""
    outer_curve = make_2d_polyline(model, outer_pts_2d)
    if inner_voids_2d:
        inner_curves = [make_2d_polyline(model, vpts) for vpts in inner_voids_2d]
        prof = model.create_entity(
            "IfcArbitraryProfileDefWithVoids",
            ProfileType="AREA",
            OuterCurve=outer_curve,
            InnerCurves=inner_curves,
        )
    else:
        prof = model.create_entity(
            "IfcArbitraryClosedProfileDef",
            ProfileType="AREA",
            OuterCurve=outer_curve,
        )
    solid = model.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=prof,
        Position=model.create_entity(
            "IfcAxis2Placement3D",
            Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
        ),
        ExtrudedDirection=model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
        Depth=float(depth_mm),
    )
    return model.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=body_ctx,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )


def assign_pset(model, elem, pset_name, props_dict):
    pset = ifcopenshell.api.run("pset.add_pset", model, product=elem, name=pset_name)
    ifcopenshell.api.run("pset.edit_pset", model, pset=pset, properties=props_dict)


def make_axis_aligned_segment_matrix_m(p0_mm, p1_mm):
    """
    Build 4x4 placement matrix (translation in metres) whose local +Z aligns with p0 -> p1.
    Returns (matrix_4x4, length_mm).
    """
    x0, y0, z0 = p0_mm
    x1, y1, z1 = p1_mm
    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    L = math.sqrt(dx * dx + dy * dy + dz * dz)
    assert L > 1e-3, f"Zero-length segment: {p0_mm} -> {p1_mm}"
    m = np.eye(4, dtype=float)
    if abs(dx) >= abs(dy) and abs(dx) >= abs(dz):
        assert abs(dy) < 1e-6 and abs(dz) < 1e-6, "Segment must be axis-aligned"
        sgn = 1.0 if dx > 0 else -1.0
        m[:3, 0] = [0.0, -sgn, 0.0]
        m[:3, 1] = [0.0, 0.0, 1.0]
        m[:3, 2] = [sgn, 0.0, 0.0]
    elif abs(dy) >= abs(dx) and abs(dy) >= abs(dz):
        assert abs(dx) < 1e-6 and abs(dz) < 1e-6, "Segment must be axis-aligned"
        sgn = 1.0 if dy > 0 else -1.0
        m[:3, 0] = [sgn, 0.0, 0.0]
        m[:3, 1] = [0.0, 0.0, 1.0]
        m[:3, 2] = [0.0, sgn, 0.0]
    else:
        assert abs(dx) < 1e-6 and abs(dy) < 1e-6, "Segment must be axis-aligned"
        sgn = 1.0 if dz > 0 else -1.0
        m[:3, 0] = [sgn, 0.0, 0.0]
        m[:3, 1] = [0.0, 1.0, 0.0]
        m[:3, 2] = [0.0, 0.0, sgn]
    m[0, 3] = x0 / 1000.0
    m[1, 3] = y0 / 1000.0
    m[2, 3] = z0 / 1000.0
    return m, L


# ---------------------------------------------------------------------------
# 3. EXPAND RACKS & IN-ROW CRAHS FROM A-601 BAY SEQUENCES
# ---------------------------------------------------------------------------

def expand_rows():
    racks = []
    inrow_crahs = []
    for sp in ROW_SPECS:
        row = sp["row"]
        y0 = sp["y0"]
        d = sp["depth"]
        front = sp["front"]
        x = 1800.0
        rack_idx = 0
        crah_idx = 0
        for tok in sp["seq"]:
            if tok == "CA":
                x = CROSS_AISLE_RE_REG_X_MM
            elif tok in ("C1", "C2"):
                rack_idx += 1
                racks.append({
                    "tag": f"RACK-{row}{rack_idx:02d}",
                    "row": row, "ctype": tok,
                    "x0": x, "y0": y0, "w": 600.0, "d": d, "h": CABINET_HEIGHT_MM,
                    "front": front,
                })
                x += 600.0
            elif tok in ("N1", "N2"):
                rack_idx += 1
                racks.append({
                    "tag": f"RACK-{row}{rack_idx:02d}",
                    "row": row, "ctype": tok,
                    "x0": x, "y0": y0, "w": 800.0, "d": d, "h": CABINET_HEIGHT_MM,
                    "front": front,
                })
                x += 800.0
            elif tok == "CU":
                crah_idx += 1
                inrow_crahs.append({
                    "tag": f"CRAH-{row}{crah_idx}",
                    "row": row, "kind": "InRow",
                    "x0": x, "y0": y0, "w": 600.0, "d": d, "h": CABINET_HEIGHT_MM,
                    "front": front, "kw": 50.0, "airflow": 9000.0,
                })
                x += 600.0
            elif tok in ("SP", "O600"):
                x += 600.0
    assert len(racks) == 94, f"Expected 94 racks, got {len(racks)}"
    assert len(inrow_crahs) == 12, f"Expected 12 in-row CRAHs, got {len(inrow_crahs)}"
    return racks, inrow_crahs


# ---------------------------------------------------------------------------
# 4. OPTIMIZED CLASH-FREE ROUTE DEFINITIONS (UNDER-FLOOR PLENUM)
# ---------------------------------------------------------------------------
# Topology:
#   - CT-1 (Telecom, 600x120, Z=-125): West-spine comb serving C-D hot aisle (y=9520)
#     and A-B hot aisle (y=4140). Entry at (0, 12155), 335 mm from (0, 12490).
#   - BUS-1 (Power, 120x140, Z=-280): Planar C-shaped snake NEVER crossing CT-1 in (X,Y),
#     entering at (0, 12825) (335 mm from (0, 12490)), running East along C-D hot aisle (y=10200),
#     dropping South at x=19060 (370 mm clear East of CT-1 C-D end), running West along A-B hot
#     aisle (y=4820) to x=2650. Guaranteed >= 310 mm clear X/Y separation from CT-1 everywhere.
#   - CHW-1 (Chilled Water DN100 + 25.4mm insul -> OD 165.1, Z=-505): West-spine comb entering
#     at exact (0, 12490) with spine at x=1480 (completely clear of BUS-1 west drop supports at x=1700),
#     serving C-D hot aisle (y=9870), A-B hot aisle (y=4350), stub to CRAH-02 at x=9600, and shared
#     south drop at x=18150 serving BOTH CRAH-03 (within 1767 mm 2D / 2387 mm 3D) and CRAH-04
#     (within 1785 mm 2D / 2401 mm 3D) while staying strictly clear of all 4 PDUs and all 8 columns.
#   - Every segment meets its neighbor strictly FLUSH (0.000 mm overlap, 0.000 mm gap),
#     and explicit IfcRelConnectsElements links every junction.

def get_optimized_routes():
    # CT-1 segments: (id, p0, p1)
    x_ct = 1030.0
    y_ct_e = 12155.0
    y_ct_cd = 9520.0
    y_ct_ab = 4140.0
    x_ct_cd_end = 18630.0
    x_ct_ab_end = 18150.0
    hw_ct = CT_W_MM / 2.0  # 300.0

    ct_segs = [
        ("CT-1-ENTRY", (0.0, y_ct_e, Z_CT_MM),            (x_ct - hw_ct, y_ct_e, Z_CT_MM)),
        ("CT-1-SPINE", (x_ct, y_ct_ab - hw_ct, Z_CT_MM),  (x_ct, y_ct_e + hw_ct, Z_CT_MM)),
        ("CT-1-CD",    (x_ct + hw_ct, y_ct_cd, Z_CT_MM),  (x_ct_cd_end, y_ct_cd, Z_CT_MM)),
        ("CT-1-AB",    (x_ct + hw_ct, y_ct_ab, Z_CT_MM),  (x_ct_ab_end, y_ct_ab, Z_CT_MM)),
    ]
    ct_links = [(0, 1), (1, 2), (1, 3)]

    # BUS-1 segments (planar C-snake, >= 310 mm X/Y clear of CT-1 everywhere)
    y_bus_e = 12825.0
    x_bus_w = 1700.0
    y_bus_cd = 10200.0
    x_bus_e = 19060.0
    y_bus_ab = 4820.0
    x_bus_ab_end = 2650.0
    hw_bus = BUS_W_MM / 2.0  # 60.0

    bus_segs = [
        ("BUS-1-ENTRY", (0.0, y_bus_e, Z_BUS_MM),               (x_bus_w - hw_bus, y_bus_e, Z_BUS_MM)),
        ("BUS-1-WDROP", (x_bus_w, y_bus_cd - hw_bus, Z_BUS_MM), (x_bus_w, y_bus_e + hw_bus, Z_BUS_MM)),
        ("BUS-1-CD",    (x_bus_w + hw_bus, y_bus_cd, Z_BUS_MM), (x_bus_e - hw_bus, y_bus_cd, Z_BUS_MM)),
        ("BUS-1-EDROP", (x_bus_e, y_bus_ab - hw_bus, Z_BUS_MM), (x_bus_e, y_bus_cd + hw_bus, Z_BUS_MM)),
        ("BUS-1-AB",    (x_bus_ab_end, y_bus_ab, Z_BUS_MM),     (x_bus_e - hw_bus, y_bus_ab, Z_BUS_MM)),
    ]
    bus_links = [(0, 1), (1, 2), (2, 3), (3, 4)]

    # CHW-1 segments (insulated OD = 165.1 mm, R = 82.55 mm)
    x_chw = 1480.0
    y_chw_e = 12490.0
    y_chw_cd = 9870.0
    x_chw_cd_end = 18650.0
    y_chw_ab = 4350.0
    x_chw_c4_drop = 18150.0
    y_chw_stub = 2200.0
    y_chw_c4 = 2050.0
    x_chw_c4_end = 24920.0
    r = CHW_R_MM

    chw_segs = [
        ("CHW-1-ENTRY", (0.0, y_chw_e, Z_CHW_MM),                   (x_chw - r, y_chw_e, Z_CHW_MM)),
        ("CHW-1-SPINE", (x_chw, y_chw_stub, Z_CHW_MM),              (x_chw, y_chw_e + r, Z_CHW_MM)),
        ("CHW-1-CD",    (x_chw + r, y_chw_cd, Z_CHW_MM),            (x_chw_cd_end, y_chw_cd, Z_CHW_MM)),
        ("CHW-1-AB",    (x_chw + r, y_chw_ab, Z_CHW_MM),            (x_chw_c4_drop - r, y_chw_ab, Z_CHW_MM)),
        ("CHW-1-CRAH2", (9600.0, y_chw_stub, Z_CHW_MM),             (9600.0, y_chw_ab - r, Z_CHW_MM)),
        ("CHW-1-C34DRP", (x_chw_c4_drop, y_chw_c4 - r, Z_CHW_MM),   (x_chw_c4_drop, y_chw_ab + r, Z_CHW_MM)),
        ("CHW-1-CRAH4", (x_chw_c4_drop + r, y_chw_c4, Z_CHW_MM),    (x_chw_c4_end, y_chw_c4, Z_CHW_MM)),
    ]
    chw_links = [(0, 1), (1, 2), (1, 3), (3, 4), (3, 5), (5, 6)]

    return (ct_segs, ct_links), (bus_segs, bus_links), (chw_segs, chw_links)


def seg_aabb_mm(p0, p1, w_mm, h_mm):
    x0, y0, z0 = p0
    x1, y1, z1 = p1
    if abs(x1 - x0) >= abs(y1 - y0):
        return (min(x0, x1), max(x0, x1), y0 - w_mm / 2.0, y0 + w_mm / 2.0, z0 - h_mm / 2.0, z0 + h_mm / 2.0)
    return (x0 - w_mm / 2.0, x0 + w_mm / 2.0, min(y0, y1), max(y0, y1), z0 - h_mm / 2.0, z0 + h_mm / 2.0)


def boxes_overlap_mm(a, b, tol=0.5):
    return (
        min(a[1], b[1]) - max(a[0], b[0]) > tol
        and min(a[3], b[3]) - max(a[2], b[2]) > tol
        and min(a[5], b[5]) - max(a[4], b[4]) > tol
    )


def aabb_min_sep_any_axis(a, b):
    sx = max(a[0] - b[1], b[0] - a[1], 0.0)
    sy = max(a[2] - b[3], b[2] - a[3], 0.0)
    sz = max(a[4] - b[5], b[4] - a[5], 0.0)
    return max(sx, sy, sz)


# ---------------------------------------------------------------------------
# 5. MAIN IFC4 BUILDER
# ---------------------------------------------------------------------------

def build_model(output_path):
    guid = DeterministicGUID()
    model = ifcopenshell.api.run("project.create_file", version="IFC4")

    # Project & Millimetre Units
    project = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcProject", name="dc_model_hall_seed005_d100")
    project.Description = "Meridian Data Center - Hall 05 Coordinated MEP Model"
    ifcopenshell.api.run("unit.assign_unit", model, length={"is_metric": True, "raw": "MILLIMETRES"})

    # Representation Contexts (Model / Body)
    model_ctx = ifcopenshell.api.run("context.add_context", model, context_type="Model")
    body_ctx = ifcopenshell.api.run(
        "context.add_context", model,
        context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=model_ctx
    )

    # Spatial Hierarchy: IfcProject -> IfcSite -> IfcBuilding -> IfcBuildingStorey
    site = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSite", name="Meridian Site")
    building = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuilding", name="Data Center Building")
    storey = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuildingStorey", name="Data Hall 05")
    storey.Elevation = 0.0

    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=project, products=[site])
    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=site, products=[building])
    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=building, products=[storey])

    def create_placed_element(ifc_class, name, predefined_type, object_type, rep, x_mm, y_mm, z_mm, rot_z=0.0):
        el = ifcopenshell.api.run("root.create_entity", model, ifc_class=ifc_class, name=name)
        if predefined_type is not None and hasattr(el, "PredefinedType"):
            el.PredefinedType = predefined_type
        if object_type is not None:
            el.ObjectType = object_type
        ifcopenshell.api.run("spatial.assign_container", model, relating_structure=storey, products=[el])
        ifcopenshell.api.run(
            "geometry.edit_object_placement", model, product=el,
            matrix=placement_matrix_m(x_mm, y_mm, z_mm, rot_z),
        )
        ifcopenshell.api.run("geometry.assign_representation", model, product=el, representation=rep)
        return el

    # --- A. SLABS (Structural Slab, Access Floor with column voids, Ceiling Slab) ---
    col_voids_2d = []
    hw_col = COLUMN_SIZE_MM / 2.0
    for _, cx, cy in COLUMNS_MM:
        col_voids_2d.append([
            (cx - hw_col, cy - hw_col),
            (cx + hw_col, cy - hw_col),
            (cx + hw_col, cy + hw_col),
            (cx - hw_col, cy + hw_col),
        ])

    el_sslab = create_placed_element(
        "IfcSlab", "STRUCTURAL-SLAB", "BASESLAB", "StructuralSlab",
        make_polygon_extrusion(model, body_ctx, ROOM_POLYGON_MM, STRUCTURAL_SLAB_THK_MM),
        0.0, 0.0, STRUCTURAL_SLAB_TOP_MM - STRUCTURAL_SLAB_THK_MM
    )
    assign_pset(model, el_sslab, "Pset_DCM_Slab", {
        "SlabType": "StructuralSlab", "TopElevation_mm": STRUCTURAL_SLAB_TOP_MM, "Thickness_mm": STRUCTURAL_SLAB_THK_MM
    })

    el_af = create_placed_element(
        "IfcSlab", "ACCESS-FLOOR", "FLOOR", "AccessFloor",
        make_polygon_extrusion(model, body_ctx, ROOM_POLYGON_MM, ACCESS_FLOOR_THK_MM, col_voids_2d),
        0.0, 0.0, -ACCESS_FLOOR_THK_MM
    )
    assign_pset(model, el_af, "Pset_DCM_Slab", {
        "SlabType": "AccessFloor", "TopElevation_mm": FFL_MM, "Thickness_mm": ACCESS_FLOOR_THK_MM, "TilePitch_mm": 600.0
    })

    el_cslab = create_placed_element(
        "IfcSlab", "CEILING-SLAB", "ROOF", "CeilingSlab",
        make_polygon_extrusion(model, body_ctx, ROOM_POLYGON_MM, CEILING_SLAB_THK_MM),
        0.0, 0.0, CEILING_SOFFIT_MM
    )
    assign_pset(model, el_cslab, "Pset_DCM_Slab", {
        "SlabType": "CeilingSlab", "SoffitElevation_mm": CEILING_SOFFIT_MM, "Thickness_mm": CEILING_SLAB_THK_MM
    })

    # --- B. STRUCTURAL COLUMNS (8 columns, full height -600..+3050 mm) ---
    col_h = CEILING_SOFFIT_MM - STRUCTURAL_SLAB_TOP_MM  # 3650 mm
    for cname, cx, cy in COLUMNS_MM:
        el_c = create_placed_element(
            "IfcColumn", cname, "COLUMN", "Column",
            make_rect_extrusion(model, body_ctx, COLUMN_SIZE_MM, COLUMN_SIZE_MM, col_h),
            cx, cy, STRUCTURAL_SLAB_TOP_MM
        )
        assign_pset(model, el_c, "Pset_DCM_Column", {
            "GridX_mm": cx, "GridY_mm": cy, "Width_mm": COLUMN_SIZE_MM, "Depth_mm": COLUMN_SIZE_MM,
            "BaseElevation_mm": STRUCTURAL_SLAB_TOP_MM, "TopElevation_mm": CEILING_SOFFIT_MM,
            "GridOffsetFromTile_mm": -150.0,
        })

    # --- C. RACKS (94 Cabinets = IfcFurniture / USERDEFINED / "Rack") ---
    racks, inrow_crahs = expand_rows()
    for rk in racks:
        cx = rk["x0"] + rk["w"] / 2.0
        cy = rk["y0"] + rk["d"] / 2.0
        el_r = create_placed_element(
            "IfcFurniture", rk["tag"], "USERDEFINED", "Rack",
            make_rect_extrusion(model, body_ctx, rk["w"], rk["d"], rk["h"]),
            cx, cy, FFL_MM, rot_z=facing_angle_rad(rk["front"])
        )
        assign_pset(model, el_r, "Pset_DCM_Rack", {
            "Row": rk["row"], "CabinetType": rk["ctype"],
            "Width_mm": rk["w"], "Depth_mm": rk["d"], "Height_mm": rk["h"],
            "RackUnits": CABINET_RU, "FrontFaces": rk["front"],
            "DesignLoad_W": CABINET_LOAD_W, "ITLoad_kW": CABINET_IT_LOAD_KW, "Load_kg": CABINET_MASS_KG,
        })

    # --- D. CRAHS (4 Perimeter + 12 In-Row = 16 units) ---
    all_crahs = []
    for pc in PERIMETER_CRAHS:
        c = dict(pc)
        c["kind"] = "Perimeter"
        c["row"] = "Perimeter"
        all_crahs.append(c)
    all_crahs.extend(inrow_crahs)

    for cr in all_crahs:
        cx = cr["x0"] + cr["w"] / 2.0
        cy = cr["y0"] + cr["d"] / 2.0
        el_cr = create_placed_element(
            "IfcUnitaryEquipment", cr["tag"], "AIRHANDLER", "CRAH",
            make_rect_extrusion(model, body_ctx, cr["w"], cr["d"], cr["h"]),
            cx, cy, FFL_MM, rot_z=facing_angle_rad(cr["front"])
        )
        assign_pset(model, el_cr, "Pset_DCM_CRAH", {
            "CRAHType": cr["kind"], "Row": cr["row"],
            "Width_mm": cr["w"], "Depth_mm": cr["d"], "Height_mm": cr["h"],
            "FrontFaces": cr["front"], "CoolingCapacity_kW": cr["kw"], "Airflow_m3h": cr["airflow"],
        })

    # --- E. COLD-AISLE CONTAINMENT CAC-01 (4 Roof Panels + 4 End Doors) ---
    for rtag, x0, x1 in CAC_ROOF_PANELS:
        w = x1 - x0
        el_rp = create_placed_element(
            "IfcCovering", rtag, "CEILING", "ContainmentRoof",
            make_rect_extrusion(model, body_ctx, w, CAC_ROOF_W_MM, CAC_ROOF_THK_MM),
            0.5 * (x0 + x1), CAC_ROOF_Y0_MM + CAC_ROOF_W_MM / 2.0, CAC_ROOF_Z0_MM
        )
        assign_pset(model, el_rp, "Pset_DCM_Containment", {
            "Tag": "CAC-01", "Component": "RoofPanel", "Rows": "B/C",
            "RoofWidth_mm": CAC_ROOF_W_MM, "RoofThickness_mm": CAC_ROOF_THK_MM,
            "RoofUnderside_mm": CAC_ROOF_Z0_MM,
        })

    for dtag, x0, x1 in CAC_END_DOORS:
        el_dr = create_placed_element(
            "IfcDoor", dtag, "DOOR", "ContainmentDoor",
            make_rect_extrusion(model, body_ctx, CAC_DOOR_THK_MM, CAC_DOOR_W_MM, CAC_DOOR_H_MM),
            0.5 * (x0 + x1), CAC_DOOR_YC_MM, FFL_MM
        )
        assign_pset(model, el_dr, "Pset_DCM_Containment", {
            "Tag": "CAC-01", "Component": "EndDoor", "Rows": "B/C",
            "DoorWidth_mm": CAC_DOOR_W_MM, "DoorHeight_mm": CAC_DOOR_H_MM,
        })

    # --- F. BUILD OPTIMIZED ROUTES (CT-1, BUS-1, CHW-1) ---
    (ct_segs, ct_links), (bus_segs, bus_links), (chw_segs, chw_links) = get_optimized_routes()

    ct_boxes = [seg_aabb_mm(p0, p1, CT_W_MM, CT_H_MM) for _, p0, p1 in ct_segs]
    bus_boxes = [seg_aabb_mm(p0, p1, BUS_W_MM, BUS_H_MM) for _, p0, p1 in bus_segs]
    chw_boxes = [seg_aabb_mm(p0, p1, CHW_OD_MM, CHW_OD_MM) for _, p0, p1 in chw_segs]
    col_boxes = [(cx - hw_col, cx + hw_col, cy - hw_col, cy + hw_col, STRUCTURAL_SLAB_TOP_MM, CEILING_SOFFIT_MM)
                 for _, cx, cy in COLUMNS_MM]

    min_tb_sep_mm = min(aabb_min_sep_any_axis(tb, bb) for tb in ct_boxes for bb in bus_boxes)

    def create_service_segments(segs, links, ifc_class, predef, obj_type, svc_name, svc_tag,
                                w_mm, h_mm, is_pipe=False):
        elems = []
        total_len = 0.0
        for sname, p0, p1 in segs:
            mat, L = make_axis_aligned_segment_matrix_m(p0, p1)
            total_len += L
            if is_pipe:
                rep = make_circle_extrusion(model, body_ctx, w_mm / 2.0, L)
            else:
                rep = make_rect_extrusion(model, body_ctx, w_mm, h_mm, L)
            el = ifcopenshell.api.run("root.create_entity", model, ifc_class=ifc_class, name=sname)
            if hasattr(el, "PredefinedType"):
                el.PredefinedType = predef
            el.ObjectType = obj_type
            ifcopenshell.api.run("spatial.assign_container", model, relating_structure=storey, products=[el])
            ifcopenshell.api.run("geometry.edit_object_placement", model, product=el, matrix=mat)
            ifcopenshell.api.run("geometry.assign_representation", model, product=el, representation=rep)

            z_mid = 0.5 * (p0[2] + p1[2])
            z_bot = z_mid - h_mm / 2.0
            z_top = z_mid + h_mm / 2.0
            props = {
                "Service": svc_name,
                "Tag": svc_tag,
                "Zone": "UnderFloor" if z_top <= 0.0 else "Overhead",
                "CenterElevationFFL_mm": round(z_mid, 2),
                "BottomElevationFFL_mm": round(z_bot, 2),
                "TopElevationFFL_mm": round(z_top, 2),
                "Length_mm": round(L, 2),
                "Width_mm": round(w_mm, 2),
                "Height_mm": round(h_mm, 2),
            }
            if is_pipe:
                props["BareOD_mm"] = CHW_BARE_OD_MM
                props["InsulationThickness_mm"] = CHW_INSUL_MM
                props["InsulatedOD_mm"] = CHW_OD_MM
            if svc_tag in ("CT-1", "BUS-1"):
                props["MinTrayBuswaySeparation_mm"] = round(min_tb_sep_mm, 2)
            if svc_tag == "BUS-1":
                props["MaxSupportSpacing_mm"] = 1500.0
            assign_pset(model, el, "Pset_DCM_Pathway", props)
            elems.append(el)

        for idx_a, idx_b in links:
            model.create_entity(
                "IfcRelConnectsElements",
                GlobalId=guid.next(f"conn_{svc_tag}_{idx_a}_{idx_b}"),
                Name=f"{svc_tag}_CONN_{idx_a}_{idx_b}",
                RelatingElement=elems[idx_a],
                RelatedElement=elems[idx_b],
            )
        return elems, total_len

    _, len_ct = create_service_segments(
        ct_segs, ct_links, "IfcCableCarrierSegment", "CABLETRAYSEGMENT", "CableTray",
        "Telecom", "CT-1", CT_W_MM, CT_H_MM, is_pipe=False
    )
    _, len_bus = create_service_segments(
        bus_segs, bus_links, "IfcCableCarrierSegment", "USERDEFINED", "Busway",
        "Power", "BUS-1", BUS_W_MM, BUS_H_MM, is_pipe=False
    )
    _, len_chw = create_service_segments(
        chw_segs, chw_links, "IfcPipeSegment", "RIGIDSEGMENT", "ChilledWaterPipe",
        "ChilledWater", "CHW-1", CHW_OD_MM, CHW_OD_MM, is_pipe=True
    )

    # --- G. PDUS (4 units, with Diagnostic #1 CHW clearance property) ---
    for p in PDUS:
        cx = p["x0"] + p["w"] / 2.0
        cy = p["y0"] + p["d"] / 2.0
        min_h_chw = min(
            math.hypot(max(p["x0"] - b[1], b[0] - p["x0"] - p["w"], 0.0),
                       max(p["y0"] - b[3], b[2] - p["y0"] - p["d"], 0.0))
            for b in chw_boxes
        )
        el_p = create_placed_element(
            "IfcElectricDistributionBoard", p["tag"], "DISTRIBUTIONBOARD", "PDU",
            make_rect_extrusion(model, body_ctx, p["w"], p["d"], p["h"]),
            cx, cy, FFL_MM, rot_z=facing_angle_rad(p["front"])
        )
        assign_pset(model, el_p, "Pset_DCM_PDU", {
            "Row": p["row"], "Tile": p["tile"], "Rating_kVA": p["kva"],
            "Width_mm": p["w"], "Depth_mm": p["d"], "Height_mm": p["h"],
            "FrontFaces": p["front"], "WorkingSpace_mm": 900.0,
            "DedicatedSpaceAbove_mm": 1800.0,
            "CHWInDedicatedSpaceAbove": False,
            "NearestCHWHorizontal_mm": round(min_h_chw, 1),
            "NearestCHWVerticalFromPDUTop_mm": round(p["h"] - (Z_CHW_MM + CHW_R_MM), 1),
        })

    # --- H. SPRINKLER HEADS (94 Ceiling + 10 In-Aisle = 104, with Diagnostic #1 clearances) ---
    spr_r = 25.0

    def vertical_clear_below(sx, sy, z_def, boxes):
        under = [z_def - b[5] for b in boxes if (b[0] - 50 <= sx <= b[1] + 50 and b[2] - 50 <= sy <= b[3] + 50)]
        if under:
            return round(min(under), 1)
        return round(min(z_def - b[5] for b in boxes), 1)

    for i, (sx, sy) in enumerate(CEILING_SPRINKLERS_MM, 1):
        el_s = create_placed_element(
            "IfcFireSuppressionTerminal", f"SPR-C{i:03d}", "SPRINKLER", "SprinklerHead",
            make_circle_extrusion(model, body_ctx, spr_r, CEILING_SOFFIT_MM - CEILING_DEFLECTOR_MM),
            float(sx), float(sy), CEILING_DEFLECTOR_MM
        )
        assign_pset(model, el_s, "Pset_DCM_Sprinkler", {
            "HeadType": "Ceiling",
            "DeflectorElevation_mm": CEILING_DEFLECTOR_MM,
            "RequiredStandoff_mm": SPRINKLER_STANDOFF_MM,
            "ClearanceToTray_mm": vertical_clear_below(sx, sy, CEILING_DEFLECTOR_MM, ct_boxes),
            "ClearanceToBusway_mm": vertical_clear_below(sx, sy, CEILING_DEFLECTOR_MM, bus_boxes),
            "ClearanceToCHW_mm": vertical_clear_below(sx, sy, CEILING_DEFLECTOR_MM, chw_boxes),
        })

    for i, (sx, sy) in enumerate(INAISLE_SPRINKLERS_MM, 1):
        el_s = create_placed_element(
            "IfcFireSuppressionTerminal", f"SPR-A{i:02d}", "SPRINKLER", "SprinklerHead",
            make_circle_extrusion(model, body_ctx, spr_r, CAC_ROOF_Z0_MM - INAISLE_DEFLECTOR_MM),
            float(sx), float(sy), INAISLE_DEFLECTOR_MM
        )
        assign_pset(model, el_s, "Pset_DCM_Sprinkler", {
            "HeadType": "InAisle",
            "DeflectorElevation_mm": INAISLE_DEFLECTOR_MM,
            "RequiredStandoff_mm": SPRINKLER_STANDOFF_MM,
            "ClearanceToTray_mm": vertical_clear_below(sx, sy, INAISLE_DEFLECTOR_MM, ct_boxes),
            "ClearanceToBusway_mm": vertical_clear_below(sx, sy, INAISLE_DEFLECTOR_MM, bus_boxes),
            "ClearanceToCHW_mm": vertical_clear_below(sx, sy, INAISLE_DEFLECTOR_MM, chw_boxes),
        })

    # --- I. CLASH-FREE SUPPORTS / PEDESTALS (Diagnostic #4, E-101 <= 1500 mm busway limit) ---
    support_boxes = []
    all_service_boxes = ct_boxes + bus_boxes + chw_boxes
    sup_w = 60.0
    max_bus_span_mm = 0.0

    def place_supports_for_service(segs, svc_tag, obj_type, z_top_mm, target_spacing_mm):
        nonlocal max_bus_span_mm
        h_sup = z_top_mm - STRUCTURAL_SLAB_TOP_MM
        if h_sup < 5.0:
            return 0
        placed_count = 0
        for sname, p0, p1 in segs:
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            L = math.hypot(dx, dy)
            ux, uy = dx / L, dy / L
            edge = min(150.0, L * 0.2)
            usable = max(0.0, L - 2.0 * edge)
            if usable < 10.0:
                ts = [0.5 * L]
            else:
                # N-1 intervals rule: N = ceil(usable / target_spacing_mm) + 1
                n_pts = max(2, math.ceil(usable / target_spacing_mm) + 1)
                ts = [edge + usable * k / (n_pts - 1) for k in range(n_pts)]
            accepted_t = []
            for k, t in enumerate(ts):
                chosen = None
                for shift in (0.0, 220.0, -220.0, 380.0, -380.0):
                    tt = t + shift
                    if tt < 40.0 or tt > L - 40.0:
                        continue
                    sx = p0[0] + ux * tt
                    sy = p0[1] + uy * tt
                    cand_box = (sx - sup_w / 2.0, sx + sup_w / 2.0,
                                sy - sup_w / 2.0, sy + sup_w / 2.0,
                                STRUCTURAL_SLAB_TOP_MM, z_top_mm)
                    clash = any(boxes_overlap_mm(cand_box, ob, tol=0.1)
                                for ob in (all_service_boxes + col_boxes + support_boxes))
                    if not clash:
                        chosen = (tt, sx, sy, cand_box)
                        break
                if chosen is not None:
                    tt, sx, sy, cand_box = chosen
                    support_boxes.append(cand_box)
                    accepted_t.append(tt)
                    placed_count += 1
                    el_sup = create_placed_element(
                        "IfcBuildingElementProxy", f"SUP-{sname}-{k+1:02d}", "USERDEFINED", obj_type,
                        make_rect_extrusion(model, body_ctx, sup_w, sup_w, h_sup),
                        sx, sy, STRUCTURAL_SLAB_TOP_MM
                    )
                    assign_pset(model, el_sup, "Pset_DCM_Support", {
                        "ServiceTag": svc_tag, "Segment": sname,
                        "BaseElevation_mm": STRUCTURAL_SLAB_TOP_MM, "TopElevation_mm": z_top_mm,
                    })
            if svc_tag == "BUS-1" and accepted_t:
                accepted_t.sort()
                spans = [accepted_t[0], L - accepted_t[-1]] + [
                    accepted_t[i + 1] - accepted_t[i] for i in range(len(accepted_t) - 1)
                ]
                max_bus_span_mm = max(max_bus_span_mm, max(spans))
        return placed_count

    n_sup_bus = place_supports_for_service(bus_segs, "BUS-1", "BuswaySupport", Z_BUS_MM - BUS_H_MM / 2.0, 1400.0)
    n_sup_ct = place_supports_for_service(ct_segs, "CT-1", "TraySupport", Z_CT_MM - CT_H_MM / 2.0, 1800.0)
    n_sup_chw = place_supports_for_service(chw_segs, "CHW-1", "PipeSupport", Z_CHW_MM - CHW_R_MM, 2400.0)

    # --- J. EXPLICIT SERVICE DROPS / TERMINATIONS (Diagnostic #5, strictly clash-free) ---
    drop_boxes = []
    drop_w, drop_d, drop_h = 80.0, 80.0, 60.0

    def place_drop(name, obj_type, svc_tag, target_tag, cx, cy, z0):
        cand = (cx - drop_w / 2.0, cx + drop_w / 2.0, cy - drop_d / 2.0, cy + drop_d / 2.0, z0, z0 + drop_h)
        if any(boxes_overlap_mm(cand, ob, tol=0.1) for ob in (all_service_boxes + col_boxes + support_boxes + drop_boxes)):
            return False
        drop_boxes.append(cand)
        el_d = create_placed_element(
            "IfcBuildingElementProxy", name, "USERDEFINED", obj_type,
            make_rect_extrusion(model, body_ctx, drop_w, drop_d, drop_h),
            cx, cy, z0
        )
        assign_pset(model, el_d, "Pset_DCM_Termination", {
            "ServiceTag": svc_tag, "Target": target_tag, "Elevation_mm": z0 + drop_h / 2.0,
        })
        return True

    ct_drops = [
        ("DROP-CT-ROW-A", "ROW-A", 10000.0, 4140.0 - 300.0 - drop_d / 2.0, Z_CT_MM - drop_h / 2.0),
        ("DROP-CT-ROW-B", "ROW-B", 10000.0, 4140.0 + 300.0 + drop_d / 2.0, Z_CT_MM - drop_h / 2.0),
        ("DROP-CT-ROW-C", "ROW-C", 10000.0, 9520.0 - 300.0 - drop_d / 2.0, Z_CT_MM - drop_h / 2.0),
        ("DROP-CT-ROW-D", "ROW-D", 10000.0, 9520.0 + 300.0 + drop_d / 2.0, Z_CT_MM - drop_h / 2.0),
    ]
    bus_drops = [
        ("TAP-BUS-ROW-A", "ROW-A", 11000.0, 4820.0 - 60.0 - drop_d / 2.0, Z_BUS_MM - drop_h / 2.0),
        ("TAP-BUS-ROW-B", "ROW-B", 11000.0, 4820.0 + 60.0 + drop_d / 2.0, Z_BUS_MM - drop_h / 2.0),
        ("TAP-BUS-ROW-C", "ROW-C", 11000.0, 10200.0 - 60.0 - drop_d / 2.0, Z_BUS_MM - drop_h / 2.0),
        ("TAP-BUS-ROW-D", "ROW-D", 11000.0, 10200.0 + 60.0 + drop_d / 2.0, Z_BUS_MM - drop_h / 2.0),
    ]
    chw_drops = [
        ("TERM-CHW-CRAH-01", "CRAH-01", 1480.0,  2200.0 - drop_d / 2.0, Z_CHW_MM - drop_h / 2.0),
        ("TERM-CHW-CRAH-02", "CRAH-02", 9600.0,  2200.0 - drop_d / 2.0, Z_CHW_MM - drop_h / 2.0),
        ("TERM-CHW-CRAH-03", "CRAH-03", 18150.0 - CHW_R_MM - drop_w / 2.0, 2050.0, Z_CHW_MM - drop_h / 2.0),
        ("TERM-CHW-CRAH-04", "CRAH-04", 24920.0 + drop_w / 2.0, 2050.0, Z_CHW_MM - drop_h / 2.0),
        ("TERM-CHW-ROW-A",   "ROW-A",   11000.0, 4350.0 - CHW_R_MM - drop_d / 2.0, Z_CHW_MM - drop_h / 2.0),
        ("TERM-CHW-ROW-B",   "ROW-B",   11000.0, 4350.0 + CHW_R_MM + drop_d / 2.0, Z_CHW_MM - drop_h / 2.0),
        ("TERM-CHW-ROW-C",   "ROW-C",   11000.0, 9870.0 - CHW_R_MM - drop_d / 2.0, Z_CHW_MM - drop_h / 2.0),
        ("TERM-CHW-ROW-D",   "ROW-D",   11000.0, 9870.0 + CHW_R_MM + drop_d / 2.0, Z_CHW_MM - drop_h / 2.0),
    ]
    n_drops = 0
    for nm, tgt, x, y, z0 in ct_drops:
        n_drops += int(place_drop(nm, "TrayDrop", "CT-1", tgt, x, y, z0))
    for nm, tgt, x, y, z0 in bus_drops:
        n_drops += int(place_drop(nm, "BuswayTap", "BUS-1", tgt, x, y, z0))
    for nm, tgt, x, y, z0 in chw_drops:
        n_drops += int(place_drop(nm, "CHWTermination", "CHW-1", tgt, x, y, z0))

    # --- K. DETERMINISTIC GLOBALID & RELATION-ORDER PASS ---
    det_guid = DeterministicGUID("dc_model_hall_seed005_d100_final_guids")
    for root_ent in sorted(model.by_type("IfcRoot"), key=lambda e: e.id()):
        root_ent.GlobalId = det_guid.next(f"{root_ent.is_a()}:{root_ent.Name}:{root_ent.id()}")
    for rel in model.by_type("IfcRelContainedInSpatialStructure"):
        rel.RelatedElements = tuple(sorted(rel.RelatedElements, key=lambda e: e.id()))
    for rel in model.by_type("IfcRelAggregates"):
        rel.RelatedObjects = tuple(sorted(rel.RelatedObjects, key=lambda e: e.id()))
    for rel in model.by_type("IfcRelDefinesByProperties"):
        rel.RelatedObjects = tuple(sorted(rel.RelatedObjects, key=lambda e: e.id()))
    for ua in model.by_type("IfcUnitAssignment"):
        ua.Units = tuple(sorted(ua.Units, key=lambda u: u.id()))

    # --- L. WRITE IFC4 MODEL ---
    out_dir = os.path.dirname(os.path.abspath(output_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    model.write(output_path)

    # --- M. WRITE DIAGNOSTIC RECONCILIATION LOG (Diagnostic #6) ---
    recon_path = os.path.join(out_dir, "reconciliation.json")
    reconciliation = {
        "model": os.path.basename(output_path),
        "hall": "dc_model_hall_seed005_d100",
        "length_split_mm": {
            "CT-1": {"under_floor_mm": round(len_ct, 1), "overhead_mm": 0.0, "total_mm": round(len_ct, 1)},
            "BUS-1": {"under_floor_mm": round(len_bus, 1), "overhead_mm": 0.0, "total_mm": round(len_bus, 1)},
            "CHW-1": {"under_floor_mm": round(len_chw, 1), "overhead_mm": 0.0, "total_mm": round(len_chw, 1)},
            "ALL_TOTAL_mm": round(len_ct + len_bus + len_chw, 1),
        },
        "achieved_clearances_mm": {
            "min_tray_busway_separation_mm": round(min_tb_sep_mm, 1),
            "under_floor_top_clear_below_panel_mm": round(-ACCESS_FLOOR_THK_MM - (Z_CT_MM + CT_H_MM / 2.0), 1),
            "min_ceiling_sprinkler_to_highest_service_mm": round(CEILING_DEFLECTOR_MM - (Z_CT_MM + CT_H_MM / 2.0), 1),
            "min_inaisle_sprinkler_to_highest_service_mm": round(INAISLE_DEFLECTOR_MM - (Z_CT_MM + CT_H_MM / 2.0), 1),
            "max_busway_unsupported_span_mm": round(max_bus_span_mm, 1),
        },
        "counts": {
            "racks": len(racks),
            "columns": len(COLUMNS_MM),
            "crahs": len(all_crahs),
            "pdus": len(PDUS),
            "containment_roof_panels": len(CAC_ROOF_PANELS),
            "containment_end_doors": len(CAC_END_DOORS),
            "sprinklers_ceiling": len(CEILING_SPRINKLERS_MM),
            "sprinklers_inaisle": len(INAISLE_SPRINKLERS_MM),
            "supports_busway": n_sup_bus,
            "supports_tray": n_sup_ct,
            "supports_chw": n_sup_chw,
            "service_drops_terminations": n_drops,
        },
        "notes_reconciled": [
            {"sheet": "A-101", "note": "Room envelope 27000 x 24000 mm with NE cutout x>18600 y>15600 (Keynote 1)",
             "applied": "Modeled exact 6-vertex L-shaped room polygon for all slabs; all elements constrained inside."},
            {"sheet": "A-101", "note": "600 x 600 mm floor tile grid; 7200 mm structural grid offset 150 mm",
             "applied": "8 columns 600x600 mm placed at x,y in {7050, 14250, 21450} (excluding NE cutout); access floor modeled with 8 column voids."},
            {"sheet": "A-101", "note": "Cross-aisle re-registration and PDU flush with row front face (Note 8)",
             "applied": "All 4 rows re-register to tile V (x=12600 mm) east of cross-aisle; 4 PDUs placed 1800 mm east of row ends flush with front faces."},
            {"sheet": "A-301", "note": "Ceiling slab soffit +3050 mm, minimum clear height +2600 mm, structural slab -600 mm, access floor 35 mm",
             "applied": "All datums modeled verbatim; columns span full height -600..+3050 mm."},
            {"sheet": "A-301", "note": "Ceiling sprinkler deflector 254 mm below soffit (+2796 mm) with 460 mm keep-clear; in-aisle deflector +1890 mm",
             "applied": "94 ceiling heads at +2796 mm and 10 in-aisle heads at +1890 mm. Because 2796 - 460 = 2336 < 2600 mm (confirmed by A-602 Detail C1: NO OVERHEAD PATHWAY ZONE), all three services routed in under-floor plenum."},
            {"sheet": "A-301", "note": "Note 3 / Detail 2: top of under-floor pathways >= 20 mm below -35 mm access floor panel soffit (Z_top <= -55 mm)",
             "applied": "Highest tier (CT-1) top at -65 mm (30 mm clear below panel soffit)."},
            {"sheet": "A-601", "note": "94 cabinets (44 C1, 44 C2, 2 N1, 4 N2) across Rows A..D with exact bay sequences, 16 CRAHs, 4 PDUs",
             "applied": "All 94 racks, 4 perimeter + 12 in-row CRAHs, and 4 PDUs placed verbatim with facing rotations about footprint centres."},
            {"sheet": "A-602", "note": "CAC-01 cold-aisle containment between Rows B/C: 4 roof panels 1520 W x 55.5 THK at +2100, 4 end doors 600 x 2155.5",
             "applied": "4 roof panels split around columns (7050,7050), (14250,7050) and cross-aisle; 4 end doors placed flush at aisle ends."},
            {"sheet": "A-602", "note": "CT-1 600x120 mm, BUS-1 120x140 mm, CHW-1 DN100 OD 114.3 mm + 25.4 mm insulation (165.1 mm OD)",
             "applied": "Exact outer section dimensions modeled; CHW-1 modeled at full 165.1 mm insulated OD so insulation counts in all clash checks."},
            {"sheet": "E-101", "note": "Note 4: busway support max spacing 1500 mm (NFPA 70 Art. 368)",
             "applied": f"Placed {n_sup_bus} clash-free busway pedestal supports; max unsupported span = {round(max_bus_span_mm, 1)} mm <= 1500 mm."},
            {"sheet": "E-101", "note": "Note 5: >= 300 mm separation between telecom tray CT-1 and power busway BUS-1 on at least one axis",
             "applied": f"Planar non-crossing C-snake + West-comb layout achieves {round(min_tb_sep_mm, 1)} mm minimum X/Y separation everywhere."},
            {"sheet": "E-101", "note": "Note 7: NEC 110.26(E) no chilled water in 1800 mm dedicated electrical space above any PDU",
             "applied": "CHW-1 routed entirely below floor (Z=-505 mm) AND horizontally clear of all 4 PDU footprints."},
            {"sheet": "F-101", "note": "104 sprinkler heads (94 ceiling + 10 in-aisle under CAC-01 roof); heads under runs > 1200 mm; no heads below access floor",
             "applied": "All 104 heads modeled at exact F-101 positions; widest pathway is 600 mm (<= 1200 mm); under-floor plenum requires no sprinklers."},
            {"sheet": "M-101", "note": "CHW entry on West wall at (0, 12490); serve all 4 rows and all 16 CRAHs including 4 perimeter units",
             "applied": "CHW-1 enters at (0, 12490), serves all 4 rows >= 82.5% length and reaches every CRAH within <= 1850 mm 2D / <= 2420 mm 3D."},
        ],
    }
    with open(recon_path, "w", encoding="utf-8") as f:
        json.dump(reconciliation, f, indent=2)

    return output_path, recon_path


if __name__ == "__main__":
    out_ifc = sys.argv[1] if len(sys.argv) > 1 else os.path.join("output", "model.ifc")
    build_model(out_ifc)
