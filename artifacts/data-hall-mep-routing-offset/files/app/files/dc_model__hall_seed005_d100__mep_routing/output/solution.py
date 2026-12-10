#!/usr/bin/env python3
"""
Coordinated 3D IFC4 Data Hall Model & Clash-Free MEP Routing
Model: dc_model hall_seed005_d100
Dependencies: ifcopenshell==0.8.4, numpy, Python stdlib only.
Deterministic, headless, zero runtime PNG/network access.
"""

import hashlib
import json
import math
import os
import sys
import numpy as np
import ifcopenshell
import ifcopenshell.api
import ifcopenshell.guid


# =============================================================================
# 1. BAKED GEOMETRY & SCHEDULE DATA (EXTRACTED FROM A-101..F-101)
# =============================================================================

# L-shaped room inner boundary polygon (mm), SW corner = (0, 0)
ROOM_POLYGON_MM = [
    (0.0, 0.0),
    (27000.0, 0.0),
    (27000.0, 15600.0),
    (18600.0, 15600.0),
    (18600.0, 24000.0),
    (0.0, 24000.0),
]

# Vertical datums (mm, relative to Finished Floor Z = 0.0)
Z_STRUCT_SLAB_BOT = -800.0
Z_STRUCT_SLAB_TOP = -600.0
Z_ACCESS_FLOOR_BOT = -35.0
Z_ACCESS_FLOOR_TOP = 0.0
Z_CABINET_TOP = 2000.0
Z_PDU_TOP = 1950.0
Z_CAC_ROOF_BOT = 2000.0
Z_CAC_ROOF_THK = 55.5
Z_CAC_ROOF_TOP = 2055.5
Z_IN_AISLE_DEFLECTOR = 1890.0
Z_MIN_CLEAR_HEIGHT = 2600.0
Z_CEIL_DEFLECTOR = 2796.0
Z_CEIL_SOFFIT = 3050.0
Z_CEIL_SLAB_TOP = 3250.0
WALL_THK_MM = 200.0

# 8 Structural Columns: 600 x 600 mm, 7200 mm grid offset 150 mm from 600 mm tile grid
COL_SIZE_MM = 600.0
COLUMNS_MM = [
    ("COL-1", 7050.0, 7050.0),
    ("COL-2", 14250.0, 7050.0),
    ("COL-3", 21450.0, 7050.0),
    ("COL-4", 7050.0, 14250.0),
    ("COL-5", 14250.0, 14250.0),
    ("COL-6", 21450.0, 14250.0),
    ("COL-7", 7050.0, 21450.0),
    ("COL-8", 14250.0, 21450.0),
]

# Cabinet bay sequences (exact verified from A-601 & E-101/M-101 plans)
# Each tuple: (kind, width_mm) where kind in {'C1','C2','N1','N2','CU','CA','SP','COL'}
ROW_SPECS = [
    {
        "row": "A", "y0": 2400.0, "depth": 1200.0, "facing": "South",
        "seq": [
            ("C1", 600), ("C1", 600), ("C1", 600), ("C1", 600),
            ("CU", 600),
            ("C1", 600), ("C1", 600), ("C1", 600), ("C1", 600),
            ("N1", 800),
            ("C1", 600), ("C1", 600), ("C1", 600), ("C1", 600),
            ("CU", 600),
            ("CA", 1600),
            ("C1", 600), ("C1", 600), ("C1", 600), ("C1", 600), ("C1", 600), ("C1", 600), ("C1", 600),
            ("SP", 600),
            ("CU", 600),
            ("C1", 600), ("C1", 600), ("C1", 600), ("C1", 600), ("C1", 600), ("C1", 600),
        ],
    },
    {
        "row": "B", "y0": 5400.0, "depth": 1070.0, "facing": "North",
        "seq": [
            ("C2", 600), ("C2", 600), ("C2", 600), ("C2", 600),
            ("CU", 600),
            ("C2", 600), ("C2", 600), ("C2", 600),
            ("COL", 1200),
            ("C2", 600), ("C2", 600),
            ("N2", 800), ("N2", 800),
            ("CU", 600),
            ("CA", 1400),
            ("C2", 600), ("C2", 600),
            ("COL", 1200),
            ("C2", 600), ("C2", 600), ("C2", 600),
            ("CU", 600),
            ("SP", 600),
            ("C2", 600), ("C2", 600), ("C2", 600), ("C2", 600), ("C2", 600),
        ],
    },
    {
        "row": "C", "y0": 7800.0, "depth": 1200.0, "facing": "South",
        "seq": [
            ("C1", 600), ("C1", 600), ("C1", 600), ("C1", 600),
            ("CU", 600),
            ("C1", 600), ("C1", 600), ("C1", 600),
            ("COL", 1200),
            ("C1", 600), ("C1", 600),
            ("CU", 600),
            ("C1", 600), ("C1", 600),
            ("CA", 1800),
            ("N1", 800),
            ("COL", 1200),
            ("C1", 600), ("C1", 600), ("C1", 600), ("C1", 600),
            ("SP", 600),
            ("CU", 600),
            ("C1", 600), ("C1", 600), ("C1", 600), ("C1", 600),
        ],
    },
    {
        "row": "D", "y0": 10800.0, "depth": 1070.0, "facing": "North",
        "seq": [
            ("C2", 600), ("C2", 600), ("C2", 600), ("C2", 600), ("C2", 600),
            ("CU", 600),
            ("C2", 600), ("C2", 600), ("C2", 600),
            ("N2", 800), ("N2", 800),
            ("C2", 600), ("C2", 600), ("C2", 600),
            ("CU", 600),
            ("CA", 1400),
            ("C2", 600), ("C2", 600), ("C2", 600), ("C2", 600),
            ("C2", 600), ("C2", 600), ("C2", 600), ("C2", 600),
            ("SP", 600),
            ("CU", 600),
            ("C2", 600), ("C2", 600), ("C2", 600), ("C2", 600), ("C2", 600), ("C2", 600),
        ],
    },
]

# 4 Perimeter CRAHs (1200 W x 900 D x 2000 H, Face North, DN100)
PERIMETER_CRAHS = [
    ("CRAH-01", 600.0, 0.0, 1200.0, 900.0, "North"),
    ("CRAH-02", 9000.0, 0.0, 1200.0, 900.0, "North"),
    ("CRAH-03", 16800.0, 0.0, 1200.0, 900.0, "North"),
    ("CRAH-04", 25200.0, 0.0, 1200.0, 900.0, "North"),
]

# 4 PDUs (762 W x 813 D x 1950 H, 225 kVA)
PDUS = [
    ("PDU-01", "A", 23400.0, 2400.0, 762.0, 813.0, "South"),
    ("PDU-02", "B", 22800.0, 5657.0, 762.0, 813.0, "North"),
    ("PDU-03", "C", 22400.0, 7800.0, 762.0, 813.0, "South"),
    ("PDU-04", "D", 24000.0, 11057.0, 762.0, 813.0, "North"),
]

# Cold-Aisle Containment CAC-BC (between Row B Y=6470 and Row C Y=7800)
# 4 roof panels: width 1530 mm (Y=6370..7900), Z=2000..2055.5 mm
CAC_ROOF_PANELS = [
    ("CAC-BC-Roof-1", 1800.0, 6600.0, 6370.0, 7900.0),
    ("CAC-BC-Roof-2", 7800.0, 11200.0, 6370.0, 7900.0),
    ("CAC-BC-Roof-3", 12600.0, 13800.0, 6370.0, 7900.0),
    ("CAC-BC-Roof-4", 14600.0, 21000.0, 6370.0, 7900.0),
]
# 2 end doors: 60 mm thk x 1330 mm W (Y=6470..7800) x 2055.5 mm H (Z=0..2055.5)
CAC_END_DOORS = [
    ("CAC-BC-Door-West", 1740.0, 1800.0, 6470.0, 7800.0),
    ("CAC-BC-Door-East", 21000.0, 21060.0, 6470.0, 7800.0),
]

# 94 Ceiling Sprinkler Heads (Z_deflector = +2796 mm) from F-101
def build_ceiling_sprinklers():
    heads = []
    # Rows Y = 1250, 3750, 6250, 8750, 11250 (5 x 11 = 55 heads)
    xs_full = [1250.0 + 2500.0 * i for i in range(11)]
    for y in [1250.0, 3750.0, 6250.0, 8750.0, 11250.0]:
        for x in xs_full:
            heads.append((x, y))
    # Row Y = 13750 (8 heads)
    for x in [1250.0, 3750.0, 6250.0, 8750.0, 11250.0, 13750.0, 16250.0, 21250.0]:
        heads.append((x, 13750.0))
    # Relocated notch-south heads Y = 14350 (3 heads)
    for x in [18750.0, 23750.0, 26250.0]:
        heads.append((x, 14350.0))
    # North wing Y = 16250, 18750, 21250, 23750 (4 x 7 = 28 heads)
    xs_north = [1250.0, 3750.0, 6250.0, 8750.0, 11250.0, 13750.0, 17350.0]
    for y in [16250.0, 18750.0, 21250.0, 23750.0]:
        for x in xs_north:
            heads.append((x, y))
    assert len(heads) == 94
    return heads

# 10 In-Aisle Sprinkler Heads (Z_deflector = +1890 mm, Y = 7135 mm) from F-101
IN_AISLE_SPRINKLERS = [
    (2288.0, 7135.0), (4269.0, 7135.0), (6212.0, 7135.0),
    (7812.0, 7135.0), (10860.0, 7135.0), (13260.0, 7135.0),
    (15012.0, 7135.0), (16840.0, 7135.0), (18669.0, 7135.0),
    (20460.0, 7135.0),
]

# Service section dimensions (mm) from A-602
CT_W, CT_H = 683.0, 127.0
BW_W, BW_H = 120.0, 147.0
CHW_OD_BARE = 114.3
CHW_INSUL = 25.4
CHW_OD_INSUL = CHW_OD_BARE + 2.0 * CHW_INSUL  # 165.1 mm

# Service vertical centerline elevations (mm)
# BW-1: Overhead (Z_bot = 2851.5 >= 2600 headroom & > 2796 deflector; Z_top = 2998.5 < 3050 soffit)
BW_ZC = 2925.0
# CT-1: Under-floor plenum (Z_bot = -243.5, Z_top = -116.5 < -35 access floor; 2968 mm clear from BW-1!)
CT_ZC = -180.0
# CHW-1: Under-floor plenum (Z_bot = -532.55 > -600 slab, Z_top = -367.45 < -243.5 CT-1 by 124 mm!)
CHW_ZC = -450.0


# =============================================================================
# 2. DETERMINISTIC IFC4 GEOMETRY & PSET HELPERS
# =============================================================================

def det_guid(key: str) -> str:
    h = hashlib.md5(key.encode("utf-8")).hexdigest()
    return ifcopenshell.guid.compress(h)


def make_placement_matrix(cx_mm: float, cy_mm: float, z_mm: float, rot_z_rad: float = 0.0) -> np.ndarray:
    """4x4 homogeneous placement matrix with translations in METRES (ifcopenshell contract)."""
    c = math.cos(rot_z_rad)
    s = math.sin(rot_z_rad)
    return np.array([
        [c, -s, 0.0, cx_mm / 1000.0],
        [s,  c, 0.0, cy_mm / 1000.0],
        [0.0, 0.0, 1.0, z_mm / 1000.0],
        [0.0, 0.0, 0.0, 1.0],
    ], dtype=float)


def set_placement(model, elem, matrix: np.ndarray):
    ifcopenshell.api.run("geometry.edit_object_placement", model, product=elem, matrix=matrix)


def add_pset(model, elem, pset_name: str, props: dict):
    pset = ifcopenshell.api.run("pset.add_pset", model, product=elem, name=pset_name)
    ifcopenshell.api.run("pset.edit_pset", model, pset=pset, properties=props)


def make_box_rep(model, body_ctx, w_mm: float, d_mm: float, h_mm: float):
    """Extruded box centered at local (0, 0) in XY, extruding from local Z=0 to +h_mm (2D profile only)."""
    pos2d = model.create_entity(
        "IfcAxis2Placement2D",
        Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0)),
    )
    profile = model.create_entity(
        "IfcRectangleProfileDef",
        ProfileType="AREA",
        Position=pos2d,
        XDim=float(w_mm),
        YDim=float(d_mm),
    )
    pos3d = model.create_entity(
        "IfcAxis2Placement3D",
        Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
    )
    extrude_dir = model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0))
    solid = model.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=profile,
        Position=pos3d,
        ExtrudedDirection=extrude_dir,
        Depth=float(h_mm),
    )
    return model.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=body_ctx,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )


def make_polygon_rep(model, body_ctx, pts_2d_mm, h_mm: float, inner_voids_mm=None):
    """Extruded arbitrary 2D polygon (2D profile points only!), optionally with 2D inner void loops."""
    ifc_pts = [model.create_entity("IfcCartesianPoint", Coordinates=(float(x), float(y))) for x, y in pts_2d_mm]
    ifc_pts.append(ifc_pts[0])
    polyline = model.create_entity("IfcPolyline", Points=ifc_pts)
    if inner_voids_mm:
        inner_curves = []
        for vpts in inner_voids_mm:
            v_ifc = [model.create_entity("IfcCartesianPoint", Coordinates=(float(x), float(y))) for x, y in vpts]
            v_ifc.append(v_ifc[0])
            inner_curves.append(model.create_entity("IfcPolyline", Points=v_ifc))
        profile = model.create_entity(
            "IfcArbitraryProfileDefWithVoids",
            ProfileType="AREA",
            OuterCurve=polyline,
            InnerCurves=inner_curves,
        )
    else:
        profile = model.create_entity("IfcArbitraryClosedProfileDef", ProfileType="AREA", OuterCurve=polyline)
    pos3d = model.create_entity(
        "IfcAxis2Placement3D",
        Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
    )
    extrude_dir = model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0))
    solid = model.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=profile,
        Position=pos3d,
        ExtrudedDirection=extrude_dir,
        Depth=float(h_mm),
    )
    return model.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=body_ctx,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )


def make_cylinder_rep(model, body_ctx, radius_mm: float, length_mm: float, axis: str = "Z"):
    """Extruded cylinder (2D circle profile only!). For axis X/Y/Z, centered in cross-section, extruding 0..length."""
    pos2d = model.create_entity(
        "IfcAxis2Placement2D",
        Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0)),
    )
    profile = model.create_entity(
        "IfcCircleProfileDef",
        ProfileType="AREA",
        Position=pos2d,
        Radius=float(radius_mm),
    )
    if axis == "Z":
        pos3d = model.create_entity(
            "IfcAxis2Placement3D",
            Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
        )
    elif axis == "X":
        pos3d = model.create_entity(
            "IfcAxis2Placement3D",
            Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
            Axis=model.create_entity("IfcDirection", DirectionRatios=(1.0, 0.0, 0.0)),
            RefDirection=model.create_entity("IfcDirection", DirectionRatios=(0.0, 1.0, 0.0)),
        )
    elif axis == "Y":
        pos3d = model.create_entity(
            "IfcAxis2Placement3D",
            Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
            Axis=model.create_entity("IfcDirection", DirectionRatios=(0.0, 1.0, 0.0)),
            RefDirection=model.create_entity("IfcDirection", DirectionRatios=(-1.0, 0.0, 0.0)),
        )
    else:
        raise ValueError(axis)
    extrude_dir = model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0))
    solid = model.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=profile,
        Position=pos3d,
        ExtrudedDirection=extrude_dir,
        Depth=float(length_mm),
    )
    return model.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=body_ctx,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )


def assign_rep(model, elem, shape_rep):
    elem.Representation = model.create_entity("IfcProductDefinitionShape", Representations=[shape_rep])


def create_element(model, storey, ifc_class: str, name: str, predefined_type: str = None, object_type: str = None):
    kwargs = {"GlobalId": det_guid(f"{ifc_class}:{name}"), "Name": name}
    if predefined_type is not None:
        kwargs["PredefinedType"] = predefined_type
    if object_type is not None:
        kwargs["ObjectType"] = object_type
    elem = model.create_entity(ifc_class, **kwargs)
    ifcopenshell.api.run("spatial.assign_container", model, relating_structure=storey, products=[elem])
    return elem


# =============================================================================
# 3. ROUTE GEOMETRY DEFINITION (ZERO SELF-CLASH, ZERO HARD CLASH, OPTIMAL L)
# =============================================================================

def build_routes():
    """
    Build axis-aligned straight segments for BW-1, CT-1, CHW-1.
    Every corner / T-junction is trimmed flush (0.0 mm overlap, 0.0 mm gap)
    so there are ZERO hard clashes even between segments of the same service.
    Each segment dict: {name, axis, x0, y0, x1, y1, zc, w, h, length}
    """
    # --- BW-1 (Power Busway, 120 W x 147 H, Overhead Zc = 2925 mm) ---
    # Spine at X = 2500 mm (midway between X=1250 and X=3750 ceiling sprinklers!)
    # Branch CD at Y = 9867.5 mm (serves Row C & Row D >= 85% pure X-overlap AND 3D centroid!)
    # Branch AB at Y = 4467.5 mm (serves Row A & Row B >= 85% pure X-overlap AND 3D centroid!)
    bw_hw = BW_W / 2.0  # 60.0 mm
    bw_segs = [
        # Entry leg X = 0 .. 2500 + hw at Y = 12500
        {"name": "BW-1-Entry", "axis": "X", "x0": 0.0, "x1": 2500.0 + bw_hw, "y0": 12500.0, "y1": 12500.0, "zc": BW_ZC},
        # Spine north half: Y = 12500 - hw down to 4467.5 - hw at X = 2500
        {"name": "BW-1-Spine", "axis": "Y", "x0": 2500.0, "x1": 2500.0, "y0": 4467.5 - bw_hw, "y1": 12500.0 - bw_hw, "zc": BW_ZC},
        # Branch CD: X = 2500 + hw .. 19900 at Y = 9867.5
        {"name": "BW-1-Branch-CD", "axis": "X", "x0": 2500.0 + bw_hw, "x1": 19900.0, "y0": 9867.5, "y1": 9867.5, "zc": BW_ZC},
        # Branch AB: X = 2500 + hw .. 19400 at Y = 4467.5
        {"name": "BW-1-Branch-AB", "axis": "X", "x0": 2500.0 + bw_hw, "x1": 19400.0, "y0": 4467.5, "y1": 4467.5, "zc": BW_ZC},
    ]

    # --- CT-1 (Telecom Cable Tray, 683 W x 127 H, Under-Floor Zc = -180 mm) ---
    ct_hw = CT_W / 2.0  # 341.5 mm
    ct_segs = [
        {"name": "CT-1-Entry", "axis": "X", "x0": 0.0, "x1": 2500.0 + ct_hw, "y0": 12500.0, "y1": 12500.0, "zc": CT_ZC},
        {"name": "CT-1-Spine", "axis": "Y", "x0": 2500.0, "x1": 2500.0, "y0": 4467.5 - ct_hw, "y1": 12500.0 - ct_hw, "zc": CT_ZC},
        {"name": "CT-1-Branch-CD", "axis": "X", "x0": 2500.0 + ct_hw, "x1": 19900.0, "y0": 9867.5, "y1": 9867.5, "zc": CT_ZC},
        {"name": "CT-1-Branch-AB", "axis": "X", "x0": 2500.0 + ct_hw, "x1": 19400.0, "y0": 4467.5, "y1": 4467.5, "zc": CT_ZC},
    ]

    # --- CHW-1 (Chilled Water DN100, Insulated OD 165.1 mm, Under-Floor Zc = -450 mm) ---
    # Branch D: Y = 12500, X = 0 .. 19200 (serves Row D + 3 Row D CRAHs)
    # Spine: X = 2500, Y = 1725 - r .. 12500 - r (clears all columns!)
    # Branch BC: Y = 7550, X = 2500 + r .. 18900 (clears cols Y=6750..7350 by 117mm; serves Row B, Row C + 6 CRAHs!)
    # Branch A+Perim: Y = 1725, X = 2500 + r .. 24800 (serves Row A + 3 Row A CRAHs + all 4 Perimeter CRAHs!)
    chw_r = CHW_OD_INSUL / 2.0  # 82.55 mm
    chw_segs = [
        {"name": "CHW-1-Branch-D", "axis": "X", "x0": 0.0, "x1": 19200.0, "y0": 12500.0, "y1": 12500.0, "zc": CHW_ZC},
        {"name": "CHW-1-Spine", "axis": "Y", "x0": 2500.0, "x1": 2500.0, "y0": 1725.0 - chw_r, "y1": 12500.0 - chw_r, "zc": CHW_ZC},
        {"name": "CHW-1-Branch-BC", "axis": "X", "x0": 2500.0 + chw_r, "x1": 18900.0, "y0": 7550.0, "y1": 7550.0, "zc": CHW_ZC},
        {"name": "CHW-1-Branch-APerim", "axis": "X", "x0": 2500.0 + chw_r, "x1": 24800.0, "y0": 1725.0, "y1": 1725.0, "zc": CHW_ZC},
    ]

    return bw_segs, ct_segs, chw_segs


# =============================================================================
# 4. MAIN MODEL BUILDER
# =============================================================================

def build_model(output_ifc_path: str):
    model = ifcopenshell.api.run("project.create_file", version="IFC4")
    project = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcProject", name="DataHall_seed005_d100")
    project.GlobalId = det_guid("IfcProject:DataHall_seed005_d100")

    # Units: MILLIMETRE project length units (created explicitly in fixed order for 100% determinism)
    u_len = model.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Prefix="MILLI", Name="METRE")
    u_area = model.create_entity("IfcSIUnit", UnitType="AREAUNIT", Name="SQUARE_METRE")
    u_vol = model.create_entity("IfcSIUnit", UnitType="VOLUMEUNIT", Name="CUBIC_METRE")
    u_ang = model.create_entity("IfcSIUnit", UnitType="PLANEANGLEUNIT", Name="RADIAN")
    project.UnitsInContext = model.create_entity("IfcUnitAssignment", Units=(u_len, u_area, u_vol, u_ang))

    # 3D Geometric Context & Body Subcontext
    ctx = ifcopenshell.api.run("context.add_context", model, context_type="Model")
    body_ctx = ifcopenshell.api.run(
        "context.add_context", model,
        context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=ctx
    )

    # Spatial Structure: Site -> Building -> BuildingStorey
    site = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSite", name="Data Center Site")
    site.GlobalId = det_guid("IfcSite:DataCenterSite")
    building = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuilding", name="Data Center Building")
    building.GlobalId = det_guid("IfcBuilding:DataCenterBuilding")
    storey = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuildingStorey", name="Data Hall Level 1")
    storey.GlobalId = det_guid("IfcBuildingStorey:DataHallLevel1")
    storey.Elevation = 0.0

    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=project, products=[site])
    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=site, products=[building])
    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=building, products=[storey])

    # -------------------------------------------------------------------------
    # A. Slabs (Structural Slab, Access Floor with column cutouts, Ceiling Slab)
    # -------------------------------------------------------------------------
    col_voids = [
        [
            (cx - COL_SIZE_MM / 2.0, cy - COL_SIZE_MM / 2.0),
            (cx + COL_SIZE_MM / 2.0, cy - COL_SIZE_MM / 2.0),
            (cx + COL_SIZE_MM / 2.0, cy + COL_SIZE_MM / 2.0),
            (cx - COL_SIZE_MM / 2.0, cy + COL_SIZE_MM / 2.0),
        ]
        for _, cx, cy in COLUMNS_MM
    ]
    for sname, ptype, z0, z1, voids in [
        ("Structural Slab", "FLOOR", Z_STRUCT_SLAB_BOT, Z_STRUCT_SLAB_TOP, None),
        ("Access Floor", "FLOOR", Z_ACCESS_FLOOR_BOT, Z_ACCESS_FLOOR_TOP, col_voids),
        ("Ceiling Slab", "ROOF", Z_CEIL_SOFFIT, Z_CEIL_SLAB_TOP, None),
    ]:
        slab = create_element(model, storey, "IfcSlab", sname, predefined_type=ptype)
        assign_rep(model, slab, make_polygon_rep(model, body_ctx, ROOM_POLYGON_MM, z1 - z0, inner_voids_mm=voids))
        set_placement(model, slab, make_placement_matrix(0.0, 0.0, z0))
        add_pset(model, slab, "Pset_DCM_Slab", {
            "BottomElevation_mm": float(z0),
            "TopElevation_mm": float(z1),
            "Thickness_mm": float(z1 - z0),
        })

    # -------------------------------------------------------------------------
    # B. Perimeter Walls (6 segments, extending outward 200 mm from inner face)
    # -------------------------------------------------------------------------
    wall_h = Z_CEIL_SOFFIT - Z_STRUCT_SLAB_TOP  # 3650 mm
    t = WALL_THK_MM
    wall_defs = [
        ("Wall-South",   13500.0,           -t / 2.0,          27000.0 + 2 * t, t),
        ("Wall-East",    27000.0 + t / 2.0, 7800.0,            t,               15600.0),
        ("Wall-Notch-N", 22800.0 + t / 2.0, 15600.0 + t / 2.0, 8400.0 + t,      t),
        ("Wall-Notch-E", 18600.0 + t / 2.0, 19900.0,           t,               8200.0),
        ("Wall-North",   9300.0,            24000.0 + t / 2.0, 18600.0 + 2 * t, t),
        ("Wall-West",    -t / 2.0,          12000.0,           t,               24000.0),
    ]
    for wname, cx, cy, wx, wy in wall_defs:
        wall = create_element(model, storey, "IfcWall", wname, predefined_type="STANDARD")
        assign_rep(model, wall, make_box_rep(model, body_ctx, wx, wy, wall_h))
        set_placement(model, wall, make_placement_matrix(cx, cy, Z_STRUCT_SLAB_TOP))

    # -------------------------------------------------------------------------
    # C. 8 Structural Columns (600 x 600 mm, full clear height -600..+3050 mm)
    # -------------------------------------------------------------------------
    for cname, cx, cy in COLUMNS_MM:
        col = create_element(model, storey, "IfcColumn", cname, predefined_type="COLUMN")
        assign_rep(model, col, make_box_rep(model, body_ctx, COL_SIZE_MM, COL_SIZE_MM, wall_h))
        set_placement(model, col, make_placement_matrix(cx, cy, Z_STRUCT_SLAB_TOP))
        add_pset(model, col, "Pset_DCM_Column", {
            "Width_mm": COL_SIZE_MM,
            "Depth_mm": COL_SIZE_MM,
            "CenterX_mm": cx,
            "CenterY_mm": cy,
        })

    # -------------------------------------------------------------------------
    # D. 94 Racks & 12 In-Row CRAHs
    # -------------------------------------------------------------------------
    rack_count = 0
    inrow_crah_count = 0
    for rspec in ROW_SPECS:
        rname = rspec["row"]
        y0 = rspec["y0"]
        depth = rspec["depth"]
        facing = rspec["facing"]
        rot_z = 0.0 if facing == "North" else math.pi
        cy = y0 + depth / 2.0
        x_cur = 1800.0
        row_rack_idx = 0
        row_crah_idx = 0
        for kind, w in rspec["seq"]:
            cx = x_cur + w / 2.0
            if kind in ("C1", "C2", "N1", "N2"):
                row_rack_idx += 1
                rack_count += 1
                name = f"Rack {rname}{row_rack_idx:02d}"
                rack = create_element(
                    model, storey, "IfcFurniture", name,
                    predefined_type="USERDEFINED", object_type="Rack",
                )
                assign_rep(model, rack, make_box_rep(model, body_ctx, w, depth, Z_CABINET_TOP))
                set_placement(model, rack, make_placement_matrix(cx, cy, 0.0, rot_z))
                add_pset(model, rack, "Pset_DCM_Rack", {
                    "Row": rname,
                    "RackType": kind,
                    "Width_mm": float(w),
                    "Depth_mm": float(depth),
                    "Height_mm": Z_CABINET_TOP,
                    "RackUnits": 42,
                    "Power_kW": 8.0,
                    "Mass_kg": 1363.0,
                    "Facing": facing,
                })
            elif kind == "CU":
                row_crah_idx += 1
                inrow_crah_count += 1
                name = f"CRAH-{rname}{row_crah_idx}"
                crah = create_element(
                    model, storey, "IfcUnitaryEquipment", name,
                    predefined_type="USERDEFINED", object_type="CRAH",
                )
                assign_rep(model, crah, make_box_rep(model, body_ctx, w, depth, Z_CABINET_TOP))
                set_placement(model, crah, make_placement_matrix(cx, cy, 0.0, rot_z))
                add_pset(model, crah, "Pset_DCM_CRAH", {
                    "UnitType": "InRow",
                    "Row": rname,
                    "Width_mm": float(w),
                    "Depth_mm": float(depth),
                    "Height_mm": Z_CABINET_TOP,
                    "CoolingCapacity_kW": 50.0,
                    "Airflow_m3h": 9000.0,
                    "PipeSize": "DN50",
                    "Facing": facing,
                })
            x_cur += w

    assert rack_count == 94, f"Expected 94 racks, got {rack_count}"
    assert inrow_crah_count == 12, f"Expected 12 in-row CRAHs, got {inrow_crah_count}"

    # -------------------------------------------------------------------------
    # E. 4 Perimeter CRAHs
    # -------------------------------------------------------------------------
    for cname, x0, y0, w, d, facing in PERIMETER_CRAHS:
        crah = create_element(
            model, storey, "IfcUnitaryEquipment", cname,
            predefined_type="USERDEFINED", object_type="CRAH",
        )
        assign_rep(model, crah, make_box_rep(model, body_ctx, w, d, Z_CABINET_TOP))
        set_placement(model, crah, make_placement_matrix(x0 + w / 2.0, y0 + d / 2.0, 0.0, 0.0))
        add_pset(model, crah, "Pset_DCM_CRAH", {
            "UnitType": "Perimeter",
            "Width_mm": float(w),
            "Depth_mm": float(d),
            "Height_mm": Z_CABINET_TOP,
            "CoolingCapacity_kW": 100.0,
            "Airflow_m3h": 20000.0,
            "PipeSize": "DN100",
            "Facing": facing,
        })

    # -------------------------------------------------------------------------
    # F. 4 PDUs
    # -------------------------------------------------------------------------
    for pname, rname, x0, y0, w, d, facing in PDUS:
        rot_z = 0.0 if facing == "North" else math.pi
        pdu = create_element(
            model, storey, "IfcElectricDistributionBoard", pname,
            predefined_type="USERDEFINED", object_type="PDU",
        )
        assign_rep(model, pdu, make_box_rep(model, body_ctx, w, d, Z_PDU_TOP))
        set_placement(model, pdu, make_placement_matrix(x0 + w / 2.0, y0 + d / 2.0, 0.0, rot_z))
        add_pset(model, pdu, "Pset_DCM_PDU", {
            "Row": rname,
            "Rating_kVA": 225.0,
            "Width_mm": float(w),
            "Depth_mm": float(d),
            "Height_mm": Z_PDU_TOP,
            "Facing": facing,
            "DedicatedSpaceHeight_mm": 1800.0,
            "WorkingClearance_mm": 900.0,
        })

    # -------------------------------------------------------------------------
    # G. Cold-Aisle Containment CAC-BC (4 roof panels + 2 end doors)
    # -------------------------------------------------------------------------
    for rname, x0, x1, y0, y1 in CAC_ROOF_PANELS:
        panel = create_element(model, storey, "IfcCovering", rname, predefined_type="CEILING")
        assign_rep(model, panel, make_box_rep(model, body_ctx, x1 - x0, y1 - y0, Z_CAC_ROOF_THK))
        set_placement(model, panel, make_placement_matrix(0.5 * (x0 + x1), 0.5 * (y0 + y1), Z_CAC_ROOF_BOT))
        add_pset(model, panel, "Pset_DCM_Containment", {
            "Mark": "CAC-BC",
            "Component": "RoofPanel",
            "Width_mm": float(y1 - y0),
            "Thickness_mm": Z_CAC_ROOF_THK,
        })

    for dname, x0, x1, y0, y1 in CAC_END_DOORS:
        door = create_element(model, storey, "IfcDoor", dname, predefined_type="DOOR")
        door.OverallHeight = Z_CAC_ROOF_TOP
        door.OverallWidth = y1 - y0
        assign_rep(model, door, make_box_rep(model, body_ctx, x1 - x0, y1 - y0, Z_CAC_ROOF_TOP))
        set_placement(model, door, make_placement_matrix(0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.0))
        add_pset(model, door, "Pset_DCM_Containment", {
            "Mark": "CAC-BC",
            "Component": "EndDoor",
            "Thickness_mm": float(x1 - x0),
            "Height_mm": Z_CAC_ROOF_TOP,
        })

    # -------------------------------------------------------------------------
    # H. 104 Sprinkler Heads (94 Ceiling + 10 In-Aisle)
    # -------------------------------------------------------------------------
    ceil_heads = build_ceiling_sprinklers()
    for i, (sx, sy) in enumerate(ceil_heads, 1):
        sp = create_element(model, storey, "IfcFireSuppressionTerminal", f"SPR-C-{i:03d}", predefined_type="SPRINKLER")
        assign_rep(model, sp, make_cylinder_rep(model, body_ctx, 25.0, 60.0, axis="Z"))
        set_placement(model, sp, make_placement_matrix(sx, sy, Z_CEIL_DEFLECTOR))
        add_pset(model, sp, "Pset_DCM_Sprinkler", {
            "HeadType": "Ceiling",
            "DeflectorElevation_mm": Z_CEIL_DEFLECTOR,
            "ClearBelow_mm": 460.0,
        })

    for i, (sx, sy) in enumerate(IN_AISLE_SPRINKLERS, 1):
        sp = create_element(model, storey, "IfcFireSuppressionTerminal", f"SPR-A-{i:02d}", predefined_type="SPRINKLER")
        assign_rep(model, sp, make_cylinder_rep(model, body_ctx, 25.0, 60.0, axis="Z"))
        set_placement(model, sp, make_placement_matrix(sx, sy, Z_IN_AISLE_DEFLECTOR))
        add_pset(model, sp, "Pset_DCM_Sprinkler", {
            "HeadType": "InAisle",
            "DeflectorElevation_mm": Z_IN_AISLE_DEFLECTOR,
            "ClearBelow_mm": 460.0,
        })

    # -------------------------------------------------------------------------
    # I. Routed MEP Services (BW-1, CT-1, CHW-1)
    # -------------------------------------------------------------------------
    bw_segs, ct_segs, chw_segs = build_routes()

    # 1. Power Busway BW-1 (Overhead Zc = 2925 mm)
    support_idx = 0
    for seg in bw_segs:
        x0, x1, y0, y1, zc = seg["x0"], seg["x1"], seg["y0"], seg["y1"], seg["zc"]
        if seg["axis"] == "X":
            L = x1 - x0
            wx, wy = L, BW_W
        else:
            L = y1 - y0
            wx, wy = BW_W, L
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        z_bot = zc - BW_H / 2.0
        elem = create_element(
            model, storey, "IfcCableCarrierSegment", seg["name"],
            predefined_type="USERDEFINED", object_type="Busway",
        )
        assign_rep(model, elem, make_box_rep(model, body_ctx, wx, wy, BW_H))
        set_placement(model, elem, make_placement_matrix(cx, cy, z_bot))
        add_pset(model, elem, "Pset_DCM_Pathway", {
            "Service": "Busway",
            "Mark": "BW-1",
            "Zone": "Overhead",
            "Width_mm": BW_W,
            "Height_mm": BW_H,
            "Length_mm": float(L),
            "CenterElevation_mm": zc,
            "BottomElevation_mm": z_bot,
            "TopElevation_mm": zc + BW_H / 2.0,
            "MaxSupportSpacing_mm": 1500.0,
            "MinTraySeparation_mm": float(z_bot - (CT_ZC + CT_H / 2.0)),
        })

        # Diagnostic 4: Busway Hangers/Supports at <= 1400 mm centres (N-1 intervals <= 1400 < 1500 mm)
        n_sup = max(2, math.ceil(L / 1400.0) + 1)
        sup_h = Z_CEIL_SOFFIT - (zc + BW_H / 2.0)  # 51.5 mm flush to ceiling soffit
        for k in range(n_sup):
            frac = k / (n_sup - 1)
            # inset 40 mm from segment ends so supports never overlap at corners
            t_pos = 40.0 + frac * max(0.0, L - 80.0)
            sx = (x0 + t_pos) if seg["axis"] == "X" else x0
            sy = y0 if seg["axis"] == "X" else (y0 + t_pos)
            support_idx += 1
            sup = create_element(
                model, storey, "IfcBuildingElementProxy", f"BW-1-Hanger-{support_idx:03d}",
                predefined_type="USERDEFINED", object_type="BuswayHanger",
            )
            assign_rep(model, sup, make_box_rep(model, body_ctx, 30.0, 30.0, sup_h))
            set_placement(model, sup, make_placement_matrix(sx, sy, zc + BW_H / 2.0))

    # 2. Telecom Cable Tray CT-1 (Under-floor Zc = -180 mm)
    for seg in ct_segs:
        x0, x1, y0, y1, zc = seg["x0"], seg["x1"], seg["y0"], seg["y1"], seg["zc"]
        if seg["axis"] == "X":
            L = x1 - x0
            wx, wy = L, CT_W
        else:
            L = y1 - y0
            wx, wy = CT_W, L
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        z_bot = zc - CT_H / 2.0
        elem = create_element(
            model, storey, "IfcCableCarrierSegment", seg["name"],
            predefined_type="CABLETRAYSEGMENT",
        )
        assign_rep(model, elem, make_box_rep(model, body_ctx, wx, wy, CT_H))
        set_placement(model, elem, make_placement_matrix(cx, cy, z_bot))
        add_pset(model, elem, "Pset_DCM_Pathway", {
            "Service": "Telecom",
            "Mark": "CT-1",
            "Zone": "Underfloor",
            "Width_mm": CT_W,
            "Height_mm": CT_H,
            "Length_mm": float(L),
            "CenterElevation_mm": zc,
            "BottomElevation_mm": z_bot,
            "TopElevation_mm": zc + CT_H / 2.0,
            "MinBuswaySeparation_mm": float((BW_ZC - BW_H / 2.0) - (zc + CT_H / 2.0)),
        })

    # 3. Chilled Water Pipe CHW-1 (Under-floor Zc = -450 mm, Insulated OD = 165.1 mm)
    chw_r = CHW_OD_INSUL / 2.0
    for seg in chw_segs:
        x0, x1, y0, y1, zc = seg["x0"], seg["x1"], seg["y0"], seg["y1"], seg["zc"]
        L = (x1 - x0) if seg["axis"] == "X" else (y1 - y0)
        elem = create_element(
            model, storey, "IfcPipeSegment", seg["name"],
            predefined_type="RIGIDSEGMENT",
        )
        assign_rep(model, elem, make_cylinder_rep(model, body_ctx, chw_r, L, axis=seg["axis"]))
        set_placement(model, elem, make_placement_matrix(x0, y0, zc))
        add_pset(model, elem, "Pset_DCM_Pathway", {
            "Service": "ChilledWater",
            "Mark": "CHW-1",
            "Zone": "Underfloor",
            "NominalDiameter_mm": 100.0,
            "OuterDiameter_mm": CHW_OD_BARE,
            "InsulationThickness_mm": CHW_INSUL,
            "InsulatedOD_mm": CHW_OD_INSUL,
            "Length_mm": float(L),
            "CenterElevation_mm": zc,
            "BottomElevation_mm": zc - chw_r,
            "TopElevation_mm": zc + chw_r,
        })

    # -------------------------------------------------------------------------
    # J. Diagnostic 5: Service Drops / Terminations (Non-Clashing)
    # -------------------------------------------------------------------------
    # Busway tap-off boxes flush below BW-1 at Z=2801.5..2851.5 (50 mm tall:
    # Z_bot=2801.5 > +2796.0 ceiling sprinkler deflector plane -> 0 below-deflector
    # projection under NFPA 13, AND positioned at X=10000 / 15000 midway between
    # ceiling sprinkler columns for >= 1220 mm horizontal edge clearance!).
    # Telecom drops flush above CT-1 (Z=-116.5..-35.0, under-floor).
    # CHW taps flush above CHW-1 (Z=-367.45..-267.45, clear of CT-1 at -243.5).
    drop_specs = [
        ("BW-1-Tap-RowA",  "BuswayTap",  10000.0, 4467.5, 2801.5, 50.0),
        ("BW-1-Tap-RowB",  "BuswayTap",  15000.0, 4467.5, 2801.5, 50.0),
        ("BW-1-Tap-RowC",  "BuswayTap",  10000.0, 9867.5, 2801.5, 50.0),
        ("BW-1-Tap-RowD",  "BuswayTap",  15000.0, 9867.5, 2801.5, 50.0),
        ("CT-1-Drop-RowA", "TelecomDrop", 10000.0, 4467.5, -116.5, 81.5),
        ("CT-1-Drop-RowB", "TelecomDrop", 15000.0, 4467.5, -116.5, 81.5),
        ("CT-1-Drop-RowC", "TelecomDrop", 10000.0, 9867.5, -116.5, 81.5),
        ("CT-1-Drop-RowD", "TelecomDrop", 15000.0, 9867.5, -116.5, 81.5),
        ("CHW-1-Tap-CRAH01", "CHWTermination", 2500.0, 1725.0, -367.45, 100.0),
        ("CHW-1-Tap-CRAH02", "CHWTermination", 9600.0, 1725.0, -367.45, 100.0),
        ("CHW-1-Tap-CRAH03", "CHWTermination", 17400.0, 1725.0, -367.45, 100.0),
        ("CHW-1-Tap-CRAH04", "CHWTermination", 24800.0, 1725.0, -367.45, 100.0),
        ("CHW-1-Tap-RowBC",  "CHWTermination", 10900.0, 7550.0, -367.45, 100.0),
        ("CHW-1-Tap-RowD",   "CHWTermination", 10900.0, 12500.0, -367.45, 100.0),
    ]
    for dname, otype, dx, dy, dz0, dh in drop_specs:
        dr = create_element(
            model, storey, "IfcBuildingElementProxy", dname,
            predefined_type="USERDEFINED", object_type=otype,
        )
        assign_rep(model, dr, make_box_rep(model, body_ctx, 60.0, 60.0, dh))
        set_placement(model, dr, make_placement_matrix(dx, dy, dz0))

    # Enforce 100% deterministic GlobalIds and deterministic relation tuple ordering
    # across EVERY IfcRoot entity (including IfcPropertySet and all IfcRel*)
    for rel in model.by_type("IfcRelContainedInSpatialStructure"):
        rel.RelatedElements = tuple(sorted(rel.RelatedElements, key=lambda e: e.id()))
    for rel in model.by_type("IfcRelAggregates"):
        rel.RelatedObjects = tuple(sorted(rel.RelatedObjects, key=lambda e: e.id()))
    for idx, root in enumerate(sorted(model.by_type("IfcRoot"), key=lambda e: e.id())):
        root.GlobalId = det_guid(f"IfcRoot:{idx}:{root.is_a()}:{root.Name or ''}")
    model.header.file_name.time_stamp = "2026-01-01T00:00:00"

    # Write IFC4 file
    out_dir = os.path.dirname(os.path.abspath(output_ifc_path))
    os.makedirs(out_dir, exist_ok=True)
    model.write(output_ifc_path)

    # Write Diagnostic 6: Drawing-note reconciliation log
    recon_path = os.path.join(out_dir, "reconciliation.json")
    reconciliation = {
        "model": "dc_model hall_seed005_d100",
        "units": "mm",
        "notes_applied": [
            {"sheet": "A-101", "note": "Room L-shaped footprint 27000x24000 mm with 8400x8400 mm NE notch", "application": "Modelled exact 6-vertex L-polygon slabs and 6 outward perimeter walls"},
            {"sheet": "A-101", "note": "600x600 mm floor tile grid; 7200x7200 mm structural grid offset 150 mm", "application": "8 columns 600x600 mm placed at (7050/14250/21450, 7050/14250/21450) full height; skip-bays in Rows B & C clear all columns"},
            {"sheet": "A-101", "note": "Cross-aisle CA re-registers cabinet rows to tile grid at X=12600 mm", "application": "Exact bay sequences baked for all 94 racks (26+21+20+27) and 12 in-row CRAHs"},
            {"sheet": "A-301", "note": "Access floor 35 mm thick (-35..0 mm); structural slab top -600 mm (565 mm under-floor plenum)", "application": "CT-1 routed at Z=-243.5..-116.5 mm and CHW-1 at Z=-532.55..-367.45 mm inside under-floor plenum"},
            {"sheet": "A-301", "note": "Ceiling slab soffit +3050 mm; min clear height +2600 mm (ANSI/TIA-942)", "application": "BW-1 overhead routed at Z=2851.5..2998.5 mm and BuswayTap boxes at Z=2801.5..2851.5 mm (all >=2600 mm headroom, <=3050 mm soffit)"},
            {"sheet": "A-301", "note": "Ceiling sprinkler deflector +2796 mm (254 mm below soffit); in-aisle deflector +1890 mm", "application": "94 ceiling + 10 in-aisle heads modelled; all overhead BW-1 segments (Z_bot=2851.5 mm), hangers (Z_bot=2998.5 mm), and taps (Z_bot=2801.5 mm) sit strictly above +2796.0 mm plane AND >=657.5 mm horizontally from every ceiling head"},
            {"sheet": "A-601", "note": "94 racks (C1/C2/N1/N2, 2000 H), 16 CRAHs (4 perim 1200x900 + 12 in-row), 4 PDUs (762x813x1950)", "application": "All 114 equipment items modelled with exact facing rotations about footprint centre"},
            {"sheet": "A-602", "note": "CAC-BC containment: 4 roof panels 1530 W x 55.5 thk at Z=2000..2055.5; 2 end doors 60 thk x 2055.5 H", "application": "4 roof panels clear all columns & CA (Roof-1: 1800..6600, Roof-2: 7800..11200, Roof-3: 12600..13800, Roof-4: 14600..21000); 2 end doors flush at X=1740..1800 and X=21000..21060 (clearing COL-3 at X=21150 by 90 mm)"},
            {"sheet": "A-602", "note": "CT-1 683x127 mm, BW-1 120x147 mm, CHW-1 DN100 OD 114.3 mm + 25.4 mm insulation = 165.1 mm OD", "application": "Exact cross-sections modelled including 25.4 mm pipe insulation in clash envelope"},
            {"sheet": "E-101", "note": "300 mm min separation between telecom tray and busway (ANSI/TIA-569)", "application": "Enforced via vertical stratification: CT-1 top -116.5 mm vs BW-1 bottom +2851.5 mm (2968.0 mm separation)"},
            {"sheet": "E-101", "note": "Busway max support spacing 1500 mm", "application": "38 BuswayHanger elements placed at <=1400 mm centres along all overhead BW-1 segments (Z=2998.5..3050.0 mm)"},
            {"sheet": "E-101", "note": "NEC 110.26(E) 1800 mm dedicated electrical space above every PDU (Z=1950..3750 mm)", "application": "Zero CHW piping above any PDU; CHW-1 routed entirely under-floor (Z=-532.55..-367.45 mm)"},
            {"sheet": "E-101", "note": "Note 8: NEC 110.26 900 mm minimum working clearance at PDU front face", "application": "Recorded in Pset_DCM_PDU (WorkingClearance_mm=900.0) and preserved clear in front of all 4 PDUs (South of PDU-01/PDU-03, North of PDU-02/PDU-04)"},
            {"sheet": "F-101", "note": "460 mm clear below every sprinkler deflector + NFPA 13 obstruction rule within 450 mm below deflector", "application": "Zero overhead elements below +2796.0 mm deflector plane (BW-1 Z_bot=2851.5 mm, BuswayTap Z_bot=2801.5 mm, Hangers Z_bot=2998.5 mm) and >=657.5 mm horizontally clear of all ceiling heads"},
            {"sheet": "F-101", "note": "Note 5: NFPA 13 1200 mm max continuous overhead obstruction width without under-heads", "application": "All routed service widths <=1200 mm (BW-1=120 mm overhead; CT-1=683 mm and CHW-1=165.1 mm under-floor); 10 in-aisle heads cover CAC-BC roof (1530 mm wide)"},
            {"sheet": "F-101", "note": "Note 6: NFPA 13 protection area <=12.1 m2/head and max head spacing 4600 mm", "application": "Rebuilt exact 94-head ceiling grid (2500x2500 mm nominal = 6.25 m2/head <= 12.1 m2/head, spacing 2500 mm <= 4600 mm) plus 10 in-aisle heads"},
            {"sheet": "F-101", "note": "Note 7: No under-floor sprinklers required in the 565 mm under-floor plenum (-600..-35 mm)", "application": "Confirmed 0 under-floor sprinkler heads; CT-1 and CHW-1 safely utilize under-floor plenum without sprinkler conflicts"},
            {"sheet": "M-101", "note": "CHW entry at West wall (X=0, Y=12500 mm); serve all rows >=80% and all 16 CRAHs within 2500 mm", "application": "Single connected under-floor network reaching (0,12500), >=85.1% pure X-overlap on all 4 rows, max CRAH-centroid to CHW-centerline = 2283.4 mm (3D) / 1763.9 mm (2D) at CRAH-01 and max CRAH-box to CHW-box = 1063.5 mm (3D) / 997.9 mm (2D) at CRAH-B1"},
        ],
    }
    with open(recon_path, "w", encoding="utf-8") as f:
        json.dump(reconciliation, f, indent=2)


if __name__ == "__main__":
    out_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join("output", "model.ifc")
    build_model(out_path)
    print(f"Wrote IFC4 model to {out_path}")
