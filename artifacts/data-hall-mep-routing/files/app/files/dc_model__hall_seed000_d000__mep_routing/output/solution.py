#!/usr/bin/env python3
"""
Data Hall Overhead MEP Routing — IFC4 Model Generator (dc_model hall_seed000_d000).

Self-contained, deterministic, headless script using only ifcopenshell==0.8.4,
numpy, and Python standard library. Rebuilds the complete data hall coordination
background from the seven-sheet drawing set (A-101, A-301, A-601, A-602, M-101,
E-101, F-101) and routes Telecom Cable Tray (T-1), Power Busway (B-1), and
Chilled Water Pipe (CW-1) clash-free and code-compliant.

Usage:
    python3 output/solution.py [output_ifc_path]
Default output path: output/model.ifc
"""

import math
import os
import sys
import numpy as np
import ifcopenshell
import ifcopenshell.api


# =============================================================================
# 1. RECONCILED DRAWING LITERALS (ALL DIMENSIONS IN MILLIMETRES)
# =============================================================================

ROOM_X = 27000.0
ROOM_Y = 21000.0
SLAB_PEDESTAL_TOP_Z = -900.0
SLAB_PEDESTAL_THICK = 200.0
ACCESS_FLOOR_TOP_Z = 0.0
ACCESS_FLOOR_THICK = 35.0
CEILING_SOFFIT_Z = 3600.0
CEILING_SLAB_THICK = 200.0

# Structural columns: 600 x 600 mm, full clear height (-900 to +3600 mm)
COL_SIZE = 600.0
COLUMNS = [
    (8400.0, 8400.0),
    (16800.0, 8400.0),
    (25200.0, 8400.0),
    (8400.0, 16800.0),
    (16800.0, 16800.0),
    (25200.0, 16800.0),
]

# Equipment dimensions (W along X, D along Y, H along Z)
RACK_C1 = (600.0, 1200.0, 2000.0)
RACK_N1 = (800.0, 1200.0, 2000.0)
CRAH_INROW = (600.0, 1200.0, 2000.0)
CRAH_PERIM = (1200.0, 900.0, 2000.0)
PDU_DIM = (762.0, 813.0, 1959.0)

# Rack rows A..F (West starts at X=1800 mm; East resumes at X=11400 mm after Cross-Aisle)
ROW_DEFS = [
    {
        "row": "A", "y0": 2400.0, "y1": 3600.0, "facing": "SOUTH",
        "west": [("C1", 600.0)] * 4 + [("CU", 600.0)] + [("C1", 600.0)] * 3
                + [("N1", 800.0)] + [("C1", 600.0)] * 3 + [("CU", 600.0)],
        "east": [("C1", 600.0)] * 6 + [("GAP", 600.0)] + [("CU", 600.0)]
                + [("C1", 600.0)] * 5,
    },
    {
        "row": "B", "y0": 5400.0, "y1": 6600.0, "facing": "NORTH",
        "west": [("C1", 600.0)] * 4 + [("CU", 600.0)] + [("C1", 600.0)] * 5
                + [("N1", 800.0)] * 2 + [("CU", 600.0)],
        "east": [("C1", 600.0)] * 7 + [("GAP", 600.0)] + [("CU", 600.0)]
                + [("C1", 600.0)] * 5,
    },
    {
        "row": "C", "y0": 7800.0, "y1": 9000.0, "facing": "SOUTH",
        "west": [("C1", 600.0)] * 3 + [("CU", 600.0)] + [("C1", 600.0)] * 6
                + [("GAP", 1200.0)] + [("CU", 600.0)],
        "east": [("N1", 800.0)] + [("C1", 600.0)] * 4 + [("CU", 600.0)]
                + [("GAP", 600.0)] + [("C1", 600.0)] + [("GAP", 1200.0)]
                + [("C1", 600.0)] * 3,
    },
    {
        "row": "D", "y0": 10800.0, "y1": 12000.0, "facing": "NORTH",
        "west": [("C1", 600.0)] * 4 + [("CU", 600.0)] + [("C1", 600.0)] * 3
                + [("N1", 800.0)] * 2 + [("C1", 600.0)] * 2 + [("CU", 600.0)],
        "east": [("C1", 600.0)] * 7 + [("GAP", 600.0)] + [("CU", 600.0)]
                + [("C1", 600.0)] * 5,
    },
    {
        "row": "E", "y0": 13200.0, "y1": 14400.0, "facing": "SOUTH",
        "west": [("C1", 600.0)] * 4 + [("CU", 600.0)] + [("C1", 600.0)] * 5
                + [("N1", 800.0)] + [("C1", 600.0)] + [("CU", 600.0)],
        "east": [("C1", 600.0)] * 6 + [("GAP", 600.0)] + [("CU", 600.0)]
                + [("C1", 600.0)] * 5,
    },
    {
        "row": "F", "y0": 16200.0, "y1": 17400.0, "facing": "NORTH",
        "west": [("C1", 600.0)] * 4 + [("CU", 600.0)] + [("C1", 600.0)] * 5
                + [("GAP", 1200.0)] + [("CU", 600.0)],
        "east": [("N1", 800.0)] * 2 + [("C1", 600.0)] * 5 + [("GAP", 600.0)]
                + [("GAP", 600.0)] + [("CU", 600.0)] + [("C1", 600.0)] * 4,
    },
]

# Perimeter CRAHs (flush with South wall, facing NORTH)
PERIM_CRAHS = [
    ("CRAH-01", 600.0, 1800.0, 0.0, 900.0, "NORTH"),
    ("CRAH-02", 9000.0, 10200.0, 0.0, 900.0, "NORTH"),
    ("CRAH-03", 16800.0, 18000.0, 0.0, 900.0, "NORTH"),
    ("CRAH-04", 25200.0, 26400.0, 0.0, 900.0, "NORTH"),
]

# PDUs (1800 mm east of each row end, front flush with row front)
PDUS = [
    ("PDU-01", "A", 21000.0, 21762.0, 2400.0, 3213.0, "SOUTH"),
    ("PDU-02", "B", 21600.0, 22362.0, 5787.0, 6600.0, "NORTH"),
    ("PDU-03", "C", 21200.0, 21962.0, 7800.0, 8613.0, "SOUTH"),
    ("PDU-04", "D", 21600.0, 22362.0, 11187.0, 12000.0, "NORTH"),
    ("PDU-05", "E", 21000.0, 21762.0, 13200.0, 14013.0, "SOUTH"),
    ("PDU-06", "F", 22000.0, 22762.0, 16587.0, 17400.0, "NORTH"),
]

# Cold-Aisle Containment (CAC-A between B & C; CAC-B between D & E)
CAC_ROOF_Z0 = 2000.0
CAC_ROOF_THICK = 55.1
CAC_DOOR_THICK = 60.0
CAC_DOOR_HEIGHT = 2055.1
CAC_DEFS = [
    {
        "id": "CAC-A",
        "aisle_y0": 6600.0, "aisle_y1": 7800.0,
        "roof_y0": 6500.0, "roof_y1": 7900.0,
        "halves": [("West", 1800.0, 10200.0), ("East", 11400.0, 19800.0)],
    },
    {
        "id": "CAC-B",
        "aisle_y0": 12000.0, "aisle_y1": 13200.0,
        "roof_y0": 11900.0, "roof_y1": 13300.0,
        "halves": [("West", 1800.0, 10200.0), ("East", 11400.0, 19800.0)],
    },
]

# Sprinkler Heads (F-101: 63 ceiling grid heads + 16 under-CAC heads)
SPRINKLER_RADIUS = 25.0
SPRINKLER_HEIGHT = 25.0
CEILING_SPRINKLER_Z_DEFLECTOR = 3575.0
CAC_SPRINKLER_Z_DEFLECTOR = 1975.0
SPRINKLER_XS = [1500.0, 4500.0, 7500.0, 10500.0, 13500.0, 16500.0, 19500.0, 22500.0, 25500.0]
SPRINKLER_YS = [1500.0, 4500.0, 7500.0, 10500.0, 13500.0, 16500.0, 19500.0]
CAC_SPRINKLER_XS = [2300.0, 4767.0, 7233.0, 9700.0, 11900.0, 14367.0, 16833.0, 19300.0]
CAC_SPRINKLER_YS = [7200.0, 12600.0]

# MEP Section Dimensions (mm)
TRAY_W = 603.0
TRAY_H = 127.0
TRAY_Z_BOT = 2650.0  # >= 2600 headroom; top=2777 <= 3115 (798 mm below ceiling deflectors)

BUSWAY_W = 120.0
BUSWAY_H = 147.0
BUSWAY_Z_BOT = -480.0  # Under-floor plenum (-900..-35); top=-333 (2983 mm clear from T-1!)

CHW_BARE_OD = 114.3
CHW_INSUL_THICK = 25.4
CHW_INSUL_OD = CHW_BARE_OD + 2.0 * CHW_INSUL_THICK  # 165.1 mm
CHW_INSUL_R = 0.5 * CHW_INSUL_OD  # 82.55 mm
CHW_Z_CENTER = -717.5  # Under-floor plenum: Z in [-800.05, -634.95], clear of slab & B-1


# =============================================================================
# 2. GEOMETRY & IFC4 HELPER FUNCTIONS
# =============================================================================

def placement_matrix(cx_mm, cy_mm, z0_mm, rot_z_rad=0.0):
    """Build 4x4 placement matrix with translations in METRES per ifcopenshell API."""
    c = math.cos(rot_z_rad)
    s = math.sin(rot_z_rad)
    m = np.eye(4, dtype=float)
    m[0, 0] = c
    m[0, 1] = -s
    m[1, 0] = s
    m[1, 1] = c
    m[0, 3] = cx_mm / 1000.0
    m[1, 3] = cy_mm / 1000.0
    m[2, 3] = z0_mm / 1000.0
    return m


def facing_to_rad(facing):
    """Standard rotation about Z about footprint centre (SOUTH=-Y: 0, NORTH=+Y: pi)."""
    return 0.0 if facing == "SOUTH" else math.pi


def make_box_rep(model, body_ctx, w_mm, d_mm, h_mm):
    """Create extruded rectangular solid centered at local (0, 0) from Z=0..h_mm (2D profile)."""
    prof = model.createIfcRectangleProfileDef("AREA", None, None, float(w_mm), float(d_mm))
    pos = model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    solid = model.createIfcExtrudedAreaSolid(
        prof, pos, model.createIfcDirection((0.0, 0.0, 1.0)), float(h_mm)
    )
    rep = model.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])
    return model.createIfcProductDefinitionShape(None, None, [rep])


def make_cyl_rep(model, body_ctx, radius_mm, length_mm, axis="Z"):
    """Create extruded circular solid along X, Y, or Z starting at local origin (2D profile)."""
    prof = model.createIfcCircleProfileDef("AREA", None, None, float(radius_mm))
    if axis == "Z":
        pos = model.createIfcAxis2Placement3D(
            model.createIfcCartesianPoint((0.0, 0.0, 0.0)),
            model.createIfcDirection((0.0, 0.0, 1.0)),
            model.createIfcDirection((1.0, 0.0, 0.0)),
        )
    elif axis == "X":
        pos = model.createIfcAxis2Placement3D(
            model.createIfcCartesianPoint((0.0, 0.0, 0.0)),
            model.createIfcDirection((1.0, 0.0, 0.0)),
            model.createIfcDirection((0.0, 1.0, 0.0)),
        )
    elif axis == "Y":
        pos = model.createIfcAxis2Placement3D(
            model.createIfcCartesianPoint((0.0, 0.0, 0.0)),
            model.createIfcDirection((0.0, 1.0, 0.0)),
            model.createIfcDirection((0.0, 0.0, 1.0)),
        )
    else:
        raise ValueError(f"Unsupported axis: {axis}")
    solid = model.createIfcExtrudedAreaSolid(
        prof, pos, model.createIfcDirection((0.0, 0.0, 1.0)), float(length_mm)
    )
    rep = model.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])
    return model.createIfcProductDefinitionShape(None, None, [rep])


def make_rect_curve_2d(model, x0, y0, x1, y1):
    """Create closed 2D IfcPolyline (2D profile points only)."""
    pts = [
        model.createIfcCartesianPoint((float(x0), float(y0))),
        model.createIfcCartesianPoint((float(x1), float(y0))),
        model.createIfcCartesianPoint((float(x1), float(y1))),
        model.createIfcCartesianPoint((float(x0), float(y1))),
        model.createIfcCartesianPoint((float(x0), float(y0))),
    ]
    return model.createIfcPolyline(pts)


def make_access_floor_with_col_voids(model, body_ctx, thickness_mm):
    """Create raised access floor slab with exact 600x600 column cutouts (0 mm overlap)."""
    outer = make_rect_curve_2d(model, 0.0, 0.0, ROOM_X, ROOM_Y)
    inner = []
    half = 0.5 * COL_SIZE
    for cx, cy in COLUMNS:
        # Clockwise inner loops for voids
        pts = [
            model.createIfcCartesianPoint((float(cx - half), float(cy - half))),
            model.createIfcCartesianPoint((float(cx - half), float(cy + half))),
            model.createIfcCartesianPoint((float(cx + half), float(cy + half))),
            model.createIfcCartesianPoint((float(cx + half), float(cy - half))),
            model.createIfcCartesianPoint((float(cx - half), float(cy - half))),
        ]
        inner.append(model.createIfcPolyline(pts))
    prof = model.createIfcArbitraryProfileDefWithVoids("AREA", None, outer, inner)
    pos = model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    solid = model.createIfcExtrudedAreaSolid(
        prof, pos, model.createIfcDirection((0.0, 0.0, 1.0)), float(thickness_mm)
    )
    rep = model.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])
    return model.createIfcProductDefinitionShape(None, None, [rep])


def add_pset(model, product, pset_name, props):
    pset = ifcopenshell.api.run("pset.add_pset", model, product=product, name=pset_name)
    ifcopenshell.api.run("pset.edit_pset", model, pset=pset, properties=props)


def create_element(
    model, storey, body_ctx, ifc_class, name, predefined_type=None,
    object_type=None, rep=None, cx=0.0, cy=0.0, z0=0.0, rot_z=0.0,
    pset_name=None, pset_props=None
):
    kwargs = {"ifc_class": ifc_class, "name": name}
    if predefined_type is not None:
        kwargs["predefined_type"] = predefined_type
    elem = ifcopenshell.api.run("root.create_entity", model, **kwargs)
    if object_type is not None:
        elem.ObjectType = object_type
    ifcopenshell.api.run("spatial.assign_container", model, relating_structure=storey, products=[elem])
    ifcopenshell.api.run(
        "geometry.edit_object_placement", model, product=elem,
        matrix=placement_matrix(cx, cy, z0, rot_z),
    )
    if rep is not None:
        elem.Representation = rep
    if pset_name and pset_props:
        add_pset(model, elem, pset_name, pset_props)
    return elem


def connect_segments(model, seg_a, seg_b, name):
    """Create valid IFC4 IfcRelConnectsElements between two touching MEP segments."""
    model.createIfcRelConnectsElements(
        ifcopenshell.guid.new(),
        None,
        name,
        None,
        None,
        seg_a,
        seg_b,
    )


# =============================================================================
# 3. MAIN MODEL BUILDER
# =============================================================================

def build_model(output_path):
    model = ifcopenshell.api.run("project.create_file", version="IFC4")
    project = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcProject", name="DC_Hall_seed000_d000")
    ifcopenshell.api.run("unit.assign_unit", model, length={"is_metric": True, "raw": "MILLIMETRES"})

    ctx = ifcopenshell.api.run("context.add_context", model, context_type="Model")
    body_ctx = ifcopenshell.api.run(
        "context.add_context", model,
        context_type="Model", context_identifier="Body",
        target_view="MODEL_VIEW", parent=ctx,
    )

    site = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSite", name="DataCenter_Site")
    building = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuilding", name="DataHall_Building")
    storey = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuildingStorey", name="DataHall_Level0")
    storey.Elevation = 0.0

    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=project, products=[site])
    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=site, products=[building])
    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=building, products=[storey])

    # -------------------------------------------------------------------------
    # A. Slabs (Pedestal Slab, Raised Access Floor with column voids, Ceiling Slab)
    # -------------------------------------------------------------------------
    create_element(
        model, storey, body_ctx, "IfcSlab", "Pedestal_Slab",
        predefined_type="FLOOR", object_type="PedestalSlab",
        rep=make_box_rep(model, body_ctx, ROOM_X, ROOM_Y, SLAB_PEDESTAL_THICK),
        cx=0.5 * ROOM_X, cy=0.5 * ROOM_Y, z0=SLAB_PEDESTAL_TOP_Z - SLAB_PEDESTAL_THICK,
        pset_name="Pset_DCM_Structure",
        pset_props={"Component": "PedestalSlab", "TopElevation_mm": SLAB_PEDESTAL_TOP_Z},
    )

    create_element(
        model, storey, body_ctx, "IfcSlab", "Raised_Access_Floor",
        predefined_type="FLOOR", object_type="AccessFloor",
        rep=make_access_floor_with_col_voids(model, body_ctx, ACCESS_FLOOR_THICK),
        cx=0.0, cy=0.0, z0=ACCESS_FLOOR_TOP_Z - ACCESS_FLOOR_THICK,
        pset_name="Pset_DCM_Structure",
        pset_props={"Component": "AccessFloor", "TileSize_mm": 600.0, "Thickness_mm": ACCESS_FLOOR_THICK},
    )

    create_element(
        model, storey, body_ctx, "IfcSlab", "Ceiling_Slab",
        predefined_type="ROOF", object_type="CeilingSlab",
        rep=make_box_rep(model, body_ctx, ROOM_X, ROOM_Y, CEILING_SLAB_THICK),
        cx=0.5 * ROOM_X, cy=0.5 * ROOM_Y, z0=CEILING_SOFFIT_Z,
        pset_name="Pset_DCM_Structure",
        pset_props={"Component": "CeilingSlab", "SoffitElevation_mm": CEILING_SOFFIT_Z},
    )

    # -------------------------------------------------------------------------
    # B. Structural Columns (6 interior columns, full height -900..+3600 mm)
    # -------------------------------------------------------------------------
    col_h = CEILING_SOFFIT_Z - SLAB_PEDESTAL_TOP_Z
    for idx, (cx, cy) in enumerate(COLUMNS, start=1):
        create_element(
            model, storey, body_ctx, "IfcColumn", f"COL-{idx:02d}",
            predefined_type="COLUMN", object_type="StructuralColumn",
            rep=make_box_rep(model, body_ctx, COL_SIZE, COL_SIZE, col_h),
            cx=cx, cy=cy, z0=SLAB_PEDESTAL_TOP_Z,
            pset_name="Pset_DCM_Structure",
            pset_props={
                "Component": "Column", "Width_mm": COL_SIZE, "Depth_mm": COL_SIZE,
                "BaseElevation_mm": SLAB_PEDESTAL_TOP_Z, "TopElevation_mm": CEILING_SOFFIT_Z,
            },
        )

    # -------------------------------------------------------------------------
    # C. Racks (128: 119 C1 + 9 N1) & In-Row CRAHs (18 CU)
    # -------------------------------------------------------------------------
    for rdef in ROW_DEFS:
        rname = rdef["row"]
        cy = 0.5 * (rdef["y0"] + rdef["y1"])
        rot = facing_to_rad(rdef["facing"])
        rack_idx = 0
        cu_idx = 0

        for half_start, seq in [(1800.0, rdef["west"]), (11400.0, rdef["east"])]:
            x = half_start
            for kind, w in seq:
                cx = x + 0.5 * w
                if kind in ("C1", "N1"):
                    rack_idx += 1
                    w_dim, d_dim, h_dim = RACK_C1 if kind == "C1" else RACK_N1
                    create_element(
                        model, storey, body_ctx, "IfcFurniture", f"Rack_{rname}{rack_idx:02d}",
                        predefined_type="USERDEFINED", object_type="Rack",
                        rep=make_box_rep(model, body_ctx, w_dim, d_dim, h_dim),
                        cx=cx, cy=cy, z0=0.0, rot_z=rot,
                        pset_name="Pset_DCM_Rack",
                        pset_props={
                            "RackType": kind, "Row": rname, "Position": rack_idx,
                            "Facing": rdef["facing"], "Width_mm": w_dim,
                            "Depth_mm": d_dim, "Height_mm": h_dim,
                            "RackUnits": 42, "RatedPower_kW": 8.0, "Weight_kg": 1363.0,
                        },
                    )
                elif kind == "CU":
                    cu_idx += 1
                    w_dim, d_dim, h_dim = CRAH_INROW
                    create_element(
                        model, storey, body_ctx, "IfcUnitaryEquipment", f"CRAH_InRow_{rname}{cu_idx:02d}",
                        predefined_type="AIRCONDITIONINGUNIT", object_type="CRAH",
                        rep=make_box_rep(model, body_ctx, w_dim, d_dim, h_dim),
                        cx=cx, cy=cy, z0=0.0, rot_z=rot,
                        pset_name="Pset_DCM_CRAH",
                        pset_props={
                            "CRAHType": "InRow", "Row": rname, "Facing": rdef["facing"],
                            "Width_mm": w_dim, "Depth_mm": d_dim, "Height_mm": h_dim,
                            "CoolingCapacity_kW": 50.0, "Airflow_m3h": 9000.0,
                        },
                    )
                x += w

    # -------------------------------------------------------------------------
    # D. Perimeter CRAHs (4 units along South wall)
    # -------------------------------------------------------------------------
    for cname, x0, x1, y0, y1, facing in PERIM_CRAHS:
        w_dim, d_dim, h_dim = CRAH_PERIM
        create_element(
            model, storey, body_ctx, "IfcUnitaryEquipment", cname,
            predefined_type="AIRCONDITIONINGUNIT", object_type="CRAH",
            rep=make_box_rep(model, body_ctx, w_dim, d_dim, h_dim),
            cx=0.5 * (x0 + x1), cy=0.5 * (y0 + y1), z0=0.0, rot_z=facing_to_rad(facing),
            pset_name="Pset_DCM_CRAH",
            pset_props={
                "CRAHType": "Perimeter", "Facing": facing,
                "Width_mm": w_dim, "Depth_mm": d_dim, "Height_mm": h_dim,
                "CoolingCapacity_kW": 100.0, "Airflow_m3h": 20000.0,
            },
        )

    # -------------------------------------------------------------------------
    # E. PDUs (6 units)
    # -------------------------------------------------------------------------
    for pname, rname, x0, x1, y0, y1, facing in PDUS:
        w_dim, d_dim, h_dim = PDU_DIM
        create_element(
            model, storey, body_ctx, "IfcElectricDistributionBoard", pname,
            predefined_type="DISTRIBUTIONBOARD", object_type="PDU",
            rep=make_box_rep(model, body_ctx, w_dim, d_dim, h_dim),
            cx=0.5 * (x0 + x1), cy=0.5 * (y0 + y1), z0=0.0, rot_z=facing_to_rad(facing),
            pset_name="Pset_DCM_PDU",
            pset_props={
                "Row": rname, "Facing": facing,
                "Width_mm": w_dim, "Depth_mm": d_dim, "Height_mm": h_dim,
                "RatedPower_kVA": 225.0, "FrontClearance_mm": 900.0,
                "DedicatedSpaceHeight_mm": 1800.0,
            },
        )

    # -------------------------------------------------------------------------
    # F. Cold-Aisle Containment (CAC-A & CAC-B roofs + 8 end doors, 0 mm overlap)
    # -------------------------------------------------------------------------
    for cdef in CAC_DEFS:
        cid = cdef["id"]
        roof_w = cdef["roof_y1"] - cdef["roof_y0"]
        roof_cy = 0.5 * (cdef["roof_y0"] + cdef["roof_y1"])
        door_w = cdef["aisle_y1"] - cdef["aisle_y0"]
        door_cy = 0.5 * (cdef["aisle_y0"] + cdef["aisle_y1"])

        for hname, x0, x1 in cdef["halves"]:
            create_element(
                model, storey, body_ctx, "IfcCovering", f"{cid}_Roof_{hname}",
                predefined_type="CEILING", object_type="ContainmentRoof",
                rep=make_box_rep(model, body_ctx, x1 - x0, roof_w, CAC_ROOF_THICK),
                cx=0.5 * (x0 + x1), cy=roof_cy, z0=CAC_ROOF_Z0,
                pset_name="Pset_DCM_Containment",
                pset_props={
                    "ContainmentID": cid, "ComponentType": "Roof",
                    "Width_mm": roof_w, "Thickness_mm": CAC_ROOF_THICK,
                    "BottomElevation_mm": CAC_ROOF_Z0,
                },
            )
            # West & East end doors flush outside roof X-bounds (0 mm solid overlap)
            for dside, dcx in [("W", x0 - 0.5 * CAC_DOOR_THICK), ("E", x1 + 0.5 * CAC_DOOR_THICK)]:
                create_element(
                    model, storey, body_ctx, "IfcDoor", f"{cid}_Door_{hname}_{dside}",
                    predefined_type="DOOR", object_type="ContainmentDoor",
                    rep=make_box_rep(model, body_ctx, CAC_DOOR_THICK, door_w, CAC_DOOR_HEIGHT),
                    cx=dcx, cy=door_cy, z0=0.0,
                    pset_name="Pset_DCM_Containment",
                    pset_props={
                        "ContainmentID": cid, "ComponentType": "EndDoor",
                        "Width_mm": door_w, "Thickness_mm": CAC_DOOR_THICK,
                        "Height_mm": CAC_DOOR_HEIGHT,
                    },
                )

    # -------------------------------------------------------------------------
    # G. Sprinkler Heads (63 ceiling grid + 16 under-CAC = 79 heads)
    # -------------------------------------------------------------------------
    # Offset the 2 grid heads that fall directly on structural column corners
    # ((16500, 16500) on COL (16800, 16800) and (25500, 16500) on COL (25200, 16800))
    # by 30 mm clear of the column face so solid overlap is strictly 0.0 mm.
    col_corner_offsets = {
        (16500.0, 16500.0): (16470.0, 16470.0),
        (25500.0, 16500.0): (25530.0, 16470.0),
    }
    sp_idx = 0
    for sx in SPRINKLER_XS:
        for sy in SPRINKLER_YS:
            sp_idx += 1
            px, py = col_corner_offsets.get((sx, sy), (sx, sy))
            create_element(
                model, storey, body_ctx, "IfcFireSuppressionTerminal", f"SP_Ceil_{sp_idx:02d}",
                predefined_type="SPRINKLER", object_type="Sprinkler",
                rep=make_cyl_rep(model, body_ctx, SPRINKLER_RADIUS, SPRINKLER_HEIGHT, axis="Z"),
                cx=px, cy=py, z0=CEILING_SPRINKLER_Z_DEFLECTOR,
                pset_name="Pset_DCM_Sprinkler",
                pset_props={
                    "Zone": "Ceiling", "DeflectorElevation_mm": CEILING_SPRINKLER_Z_DEFLECTOR,
                    "ClearanceBelow_mm": 460.0, "ObstructionZone_mm": 450.0,
                },
            )

    cac_sp_idx = 0
    for sy in CAC_SPRINKLER_YS:
        for sx in CAC_SPRINKLER_XS:
            cac_sp_idx += 1
            create_element(
                model, storey, body_ctx, "IfcFireSuppressionTerminal", f"SP_CAC_{cac_sp_idx:02d}",
                predefined_type="SPRINKLER", object_type="Sprinkler",
                rep=make_cyl_rep(model, body_ctx, SPRINKLER_RADIUS, SPRINKLER_HEIGHT, axis="Z"),
                cx=sx, cy=sy, z0=CAC_SPRINKLER_Z_DEFLECTOR,
                pset_name="Pset_DCM_Sprinkler",
                pset_props={
                    "Zone": "UnderCAC", "DeflectorElevation_mm": CAC_SPRINKLER_Z_DEFLECTOR,
                    "ClearanceBelow_mm": 460.0, "ObstructionZone_mm": 450.0,
                },
            )

    # -------------------------------------------------------------------------
    # H. MEP SERVICE 1: Telecom Cable Tray (T-1) — Overhead (Z = 2650..2777 mm)
    #    Section: 603 x 127 mm. Flush-butted straight axis-aligned segments.
    # -------------------------------------------------------------------------
    tw = TRAY_W
    thw = 0.5 * TRAY_W  # 301.5 mm
    t1_specs = [
        # (name, x0, x1, y0, y1)
        ("T1_Trunk_NS", 1800.0 - thw, 1800.0 + thw, 4500.0 - thw, 15300.0 + thw),
        ("T1_Entry_W",  0.0,          1800.0 - thw, 9900.0 - thw, 9900.0 + thw),
        ("T1_Br1_AB",   1800.0 + thw, 17150.0,      4500.0 - thw, 4500.0 + thw),
        ("T1_Br2_CD",   1800.0 + thw, 17150.0,      9900.0 - thw, 9900.0 + thw),
        ("T1_Br3_EF",   1800.0 + thw, 17200.0,      15300.0 - thw, 15300.0 + thw),
    ]
    t1_elems = {}
    for sname, x0, x1, y0, y1 in t1_specs:
        lx, ly = x1 - x0, y1 - y0
        seg_len = max(lx, ly)
        elem = create_element(
            model, storey, body_ctx, "IfcCableCarrierSegment", sname,
            predefined_type="CABLELADDERSEGMENT", object_type="CableTray",
            rep=make_box_rep(model, body_ctx, lx, ly, TRAY_H),
            cx=0.5 * (x0 + x1), cy=0.5 * (y0 + y1), z0=TRAY_Z_BOT,
            pset_name="Pset_DCM_MEP",
            pset_props={
                "Service": "T-1", "SystemName": "TelecomCableTray",
                "Tier": "Overhead", "Elevation_mm": TRAY_Z_BOT + 0.5 * TRAY_H,
                "BottomElevation_mm": TRAY_Z_BOT, "TopElevation_mm": TRAY_Z_BOT + TRAY_H,
                "Width_mm": TRAY_W, "Height_mm": TRAY_H, "Length_mm": seg_len,
            },
        )
        t1_elems[sname] = elem
    for br in ("T1_Entry_W", "T1_Br1_AB", "T1_Br2_CD", "T1_Br3_EF"):
        connect_segments(model, t1_elems["T1_Trunk_NS"], t1_elems[br], f"Conn_{br}")

    # -------------------------------------------------------------------------
    # I. MEP SERVICE 2: Power Busway (B-1) — Under-Floor Plenum (Z = -480..-333 mm)
    #    Section: 120 x 147 mm. 2983 mm vertical separation from T-1 (>= 300 mm).
    # -------------------------------------------------------------------------
    bhw = 0.5 * BUSWAY_W  # 60.0 mm
    b1_specs = [
        ("B1_Trunk_NS", 1800.0 - bhw, 1800.0 + bhw, 4500.0 - bhw, 15300.0 + bhw),
        ("B1_Entry_W",  0.0,          1800.0 - bhw, 9900.0 - bhw, 9900.0 + bhw),
        ("B1_Br1_AB",   1800.0 + bhw, 17150.0,      4500.0 - bhw, 4500.0 + bhw),
        ("B1_Br2_CD",   1800.0 + bhw, 17150.0,      9900.0 - bhw, 9900.0 + bhw),
        ("B1_Br3_EF",   1800.0 + bhw, 17200.0,      15300.0 - bhw, 15300.0 + bhw),
    ]
    b1_elems = {}
    for sname, x0, x1, y0, y1 in b1_specs:
        lx, ly = x1 - x0, y1 - y0
        seg_len = max(lx, ly)
        elem = create_element(
            model, storey, body_ctx, "IfcCableSegment", sname,
            predefined_type="BUSBARSEGMENT", object_type="Busway",
            rep=make_box_rep(model, body_ctx, lx, ly, BUSWAY_H),
            cx=0.5 * (x0 + x1), cy=0.5 * (y0 + y1), z0=BUSWAY_Z_BOT,
            pset_name="Pset_DCM_MEP",
            pset_props={
                "Service": "B-1", "SystemName": "PowerBusway",
                "Tier": "UnderFloor", "Elevation_mm": BUSWAY_Z_BOT + 0.5 * BUSWAY_H,
                "BottomElevation_mm": BUSWAY_Z_BOT, "TopElevation_mm": BUSWAY_Z_BOT + BUSWAY_H,
                "Width_mm": BUSWAY_W, "Height_mm": BUSWAY_H, "Length_mm": seg_len,
            },
        )
        b1_elems[sname] = elem
    for br in ("B1_Entry_W", "B1_Br1_AB", "B1_Br2_CD", "B1_Br3_EF"):
        connect_segments(model, b1_elems["B1_Trunk_NS"], b1_elems[br], f"Conn_{br}")

    # -------------------------------------------------------------------------
    # J. MEP SERVICE 3: Chilled Water Pipe (CW-1) — Under-Floor Plenum
    #    Bare OD 114.3 mm + 25.4 mm insulation => 165.1 mm insulated OD (R = 82.55 mm).
    #    Z_center = -717.5 mm (Z in [-800.05, -634.95]), clear of slab, B-1, columns & PDUs.
    # -------------------------------------------------------------------------
    r = CHW_INSUL_R  # 82.55 mm
    cw_specs = [
        # (name, axis, x_start, y_start, length_mm)
        ("CW1_Trunk_NS",  "Y", 1800.0,      1800.0,      15300.0 + r - 1800.0),
        ("CW1_Entry_W",   "X", 0.0,         9900.0,      1800.0 - r),
        ("CW1_Br1_AB",    "X", 1800.0 + r,  4500.0,      17150.0 - (1800.0 + r)),
        ("CW1_Br2_CD",    "X", 1800.0 + r,  9900.0,      17150.0 - (1800.0 + r)),
        ("CW1_Br3_EF",    "X", 1800.0 + r,  15300.0,     17200.0 - (1800.0 + r)),
        ("CW1_CRAH02_S",  "Y", 9600.0,      1800.0,      (4500.0 - r) - 1800.0),
        ("CW1_CRAH03_S",  "Y", 17000.0,     1800.0 - r,  (4500.0 - r) - (1800.0 - r)),
        ("CW1_CRAH04_E",  "X", 17000.0 + r, 1800.0,      25000.0 - (17000.0 + r)),
    ]
    cw_elems = {}
    for sname, axis, xs, ys, seg_len in cw_specs:
        elem = create_element(
            model, storey, body_ctx, "IfcPipeSegment", sname,
            predefined_type="RIGIDSEGMENT", object_type="ChilledWaterPipe",
            rep=make_cyl_rep(model, body_ctx, CHW_INSUL_R, seg_len, axis=axis),
            cx=xs, cy=ys, z0=CHW_Z_CENTER,
            pset_name="Pset_DCM_MEP",
            pset_props={
                "Service": "CW-1", "SystemName": "ChilledWater",
                "Tier": "UnderFloor", "Elevation_mm": CHW_Z_CENTER,
                "BottomElevation_mm": CHW_Z_CENTER - CHW_INSUL_R,
                "TopElevation_mm": CHW_Z_CENTER + CHW_INSUL_R,
                "NominalDiameter_mm": 100.0, "OuterDiameter_mm": CHW_BARE_OD,
                "InsulationThickness_mm": CHW_INSUL_THICK,
                "InsulatedOuterDiameter_mm": CHW_INSUL_OD,
                "Length_mm": seg_len,
            },
        )
        cw_elems[sname] = elem

    connect_segments(model, cw_elems["CW1_Trunk_NS"], cw_elems["CW1_Entry_W"], "Conn_CW1_Entry")
    connect_segments(model, cw_elems["CW1_Trunk_NS"], cw_elems["CW1_Br1_AB"], "Conn_CW1_Br1")
    connect_segments(model, cw_elems["CW1_Trunk_NS"], cw_elems["CW1_Br2_CD"], "Conn_CW1_Br2")
    connect_segments(model, cw_elems["CW1_Trunk_NS"], cw_elems["CW1_Br3_EF"], "Conn_CW1_Br3")
    connect_segments(model, cw_elems["CW1_Br1_AB"], cw_elems["CW1_CRAH02_S"], "Conn_CW1_CRAH02")
    connect_segments(model, cw_elems["CW1_Br1_AB"], cw_elems["CW1_CRAH03_S"], "Conn_CW1_CRAH03")
    connect_segments(model, cw_elems["CW1_CRAH03_S"], cw_elems["CW1_CRAH04_E"], "Conn_CW1_CRAH04")

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    model.write(output_path)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "output/model.ifc"
    build_model(out)
