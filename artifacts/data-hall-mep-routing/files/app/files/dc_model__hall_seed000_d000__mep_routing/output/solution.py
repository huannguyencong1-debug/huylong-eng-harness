#!/usr/bin/env python3
"""
Self-contained IFC4 BIM coordinator & MEP routing script for dc_model hall_seed000_d000.

Rebuilds the complete 27000 x 21000 mm data hall coordination background from the
reconciled 7-sheet drawing set (A-101, A-301, A-601, A-602, M-101, E-101, F-101)
and routes the three MEP services (Telecom Cable Tray CT-1, Power Busway BW-1,
Chilled-Water Pipe CHW-1) clash-free and code-compliant.

Usage:
    python3 output/solution.py [output_path.ifc]
    (defaults to output/model.ifc)
"""

import math
import os
import sys
import uuid
import numpy as np
import ifcopenshell
import ifcopenshell.api
import ifcopenshell.guid


# ==============================================================================
# DETERMINISTIC IFC GUID HELPER
# ==============================================================================
GUID_NS = uuid.UUID("7f3b5c10-9a2e-4d88-b411-dc0000000000")


def det_guid(key: str) -> str:
    return ifcopenshell.guid.compress(uuid.uuid5(GUID_NS, key).hex)


# ==============================================================================
# BAKED-IN VERIFIED LITERALS FROM THE 7 DRAWING SHEETS (NO RUNTIME PNG I/O)
# ==============================================================================
HALL_WIDTH_MM = 27000.0          # X (East-West, 45 tiles x 600 mm, A..AS)
HALL_DEPTH_MM = 21000.0          # Y (South-North, 35 tiles x 600 mm, 01..35)
TILE_PITCH_MM = 600.0
ACCESS_FLOOR_THK_MM = 35.0       # Z = -35..0 (A-301 N6, A-602 T3)
PLENUM_SLAB_TOP_MM = -900.0      # Z = -900 (A-301 N3, A-602 T3)
MIN_CLEAR_HEIGHT_MM = 2600.0     # Z >= +2600 overhead (A-301 N2, A-602 T3)
CEILING_SOFFIT_MM = 3600.0       # Z = +3600 (A-301, A-602 T3)
SPRINKLER_CEIL_DEFL_MM = 3575.0  # 25 mm below +3600 soffit (A-301 S1, A-602 D1)
SPRINKLER_AISLE_DEFL_MM = 1900.0 # 100 mm below +2000 containment roof (A-301 D3)
SPRINKLER_STANDOFF_MM = 460.0    # NFPA 13, 10.2.7.2 (max OH top = 3115 mm)
UF_PANEL_CLEAR_MM = 20.0         # A-301 N3 / D2 (max UF top = -55 mm)
ENTRY_XY_MM = (0.0, 9900.0)      # West wall, Y = 9900 mm (M-101, E-101)

# Pathway dimensions (A-602 T2, M-101 N4, E-101 N4-N5)
CT_WIDTH_MM = 603.0              # 610 mm nominal ladder tray, 603 mm actual
CT_HEIGHT_MM = 127.0
BW_WIDTH_MM = 120.0
BW_HEIGHT_MM = 147.0
BW_MAX_SUPPORT_MM = 1500.0       # NFPA 70 Art. 368 (design spacing <= 1450 mm)
CHW_BARE_OD_MM = 114.3           # DN 100 (4 NPS)
CHW_INSUL_THK_MM = 25.4          # 1 in insulation (ASHRAE 90.1 / M-101 N4)
CHW_INSUL_OD_MM = 165.1          # 114.3 + 2 * 25.4 = 165.1 mm (counts in clashes)

# Bay widths (A-601 Table 3 & Notes; east half always starts at X = 11400 mm per A-101 N5)
BAY_WIDTH_MM = {"C1": 600.0, "N1": 800.0, "CU": 600.0, "SP": 600.0, "COL": 600.0}

# Verified row sequences (A-601 Table 1 & Note 3, A-101 Plan)
ROW_SPECS = [
    ("A",  2400.0, "SOUTH",
     [("C1", 4), ("CU", 1), ("C1", 3), ("N1", 1), ("C1", 3), ("CU", 1)],
     [("C1", 6), ("SP", 1), ("CU", 1), ("C1", 5)]),
    ("B",  5400.0, "NORTH",
     [("C1", 4), ("CU", 1), ("C1", 5), ("N1", 2), ("CU", 1)],
     [("C1", 7), ("SP", 1), ("CU", 1), ("C1", 5)]),
    ("C",  7800.0, "SOUTH",
     [("C1", 3), ("CU", 1), ("C1", 6), ("COL", 2), ("CU", 1)],
     [("N1", 1), ("C1", 4), ("CU", 1), ("SP", 1), ("C1", 1), ("COL", 2), ("C1", 3)]),
    ("D", 10800.0, "NORTH",
     [("C1", 4), ("CU", 1), ("C1", 3), ("N1", 2), ("C1", 2), ("CU", 1)],
     [("C1", 7), ("SP", 1), ("CU", 1), ("C1", 5)]),
    ("E", 13200.0, "SOUTH",
     [("C1", 4), ("CU", 1), ("C1", 5), ("N1", 1), ("C1", 1), ("CU", 1)],
     [("C1", 6), ("SP", 1), ("CU", 1), ("C1", 5)]),
    ("F", 16200.0, "NORTH",
     [("C1", 4), ("CU", 1), ("C1", 5), ("COL", 2), ("CU", 1)],
     [("N1", 2), ("C1", 5), ("SP", 1), ("COL", 1), ("CU", 1), ("C1", 4)]),
]

# Perimeter CRAH units (A-601 Table 2, M-101)
PERIMETER_CRAHS = [
    ("CRAH-01",  600.0, 0.0, "B01"),
    ("CRAH-02", 9000.0, 0.0, "P01"),
    ("CRAH-03", 16800.0, 0.0, "AC01"),
    ("CRAH-04", 25200.0, 0.0, "AQ01"),
]

# Structural columns (A-101 grid 8400x8400, A-301 N4, F-101 D2: 600x600 mm, Z = 0..3600)
COLUMNS = [
    ("Col-B2",  8400.0,  8400.0, "B-2"),
    ("Col-C2", 16800.0,  8400.0, "C-2"),
    ("Col-D2", 25200.0,  8400.0, "D-2"),
    ("Col-B3",  8400.0, 16800.0, "B-3"),
    ("Col-C3", 16800.0, 16800.0, "C-3"),
    ("Col-D3", 25200.0, 16800.0, "D-3"),
]

# Cold-aisle containment kits (A-602 T1, A-101 N5, A-301 D3-D4)
CONTAINMENT_KITS = [
    ("CAC-BC", 6600.0, 7800.0),
    ("CAC-DE", 12000.0, 13200.0),
]

# In-aisle sprinkler X coordinates (F-101: 4 per roof panel, 8 per aisle, 16 total)
IN_AISLE_SPRINKLER_XS = [
    2300.0, 4766.7, 7233.3, 9700.0,
    11900.0, 14366.7, 16833.3, 19300.0,
]

# Optimized clash-free, code-compliant route elevations & branch definitions:
#   CHW-1 (Overhead, Tier 1): Zc = +2715.0 mm -> insulated Z = [2632.45, 2797.55] mm
#     - Headroom: 2632.45 >= 2600 (+32.45 mm; even with +25.4 extra buffer = 2607.05 >= 2600)
#     - Sprinkler standoff: 3575 - 2797.55 = 777.45 >= 460 mm
#   CT-1  (Overhead, Tier 2): Zc = +2898.5 mm -> Z = [2835.0, 2962.0] mm
#     - Dry above wet: 2835.0 - 2797.55 = 37.45 mm clear above CHW-1
#     - Sprinkler standoff: 3575 - 2962.0 = 613.0 >= 460 mm
#   BW-1  (Under-Floor):      Zc = -146.5 mm  -> Z = [-220.0, -73.0] mm
#     - Under-panel clearance: -35 - (-73) = 38.0 >= 20 mm; slab clearance = 680.0 mm
#     - Tray-Busway separation: 2835.0 - (-73.0) = 2908.0 >> 300 mm everywhere
CHW_ZC_MM = 2715.0
CT_ZC_MM = 2898.5
BW_ZC_MM = -146.5

CT_SPINE_X_MM = 1495.0
CT_BRANCHES = [
    (4500.0, 16750.0),
    (9900.0, 16750.0),
    (15300.0, 17750.0),
]

BW_SPINE_X_MM = 1735.0
BW_BRANCHES = [
    (5050.0, 16550.0),
    (9900.0, 16550.0),
    (15000.0, 16900.0),
]

CHW_SPINE_X_MM = 1690.0
CHW_BRANCHES = [
    (1500.0, 24500.0),
    (4500.0, 16550.0),
    (9900.0, 16550.0),
    (15300.0, 17200.0),
]


# ==============================================================================
# UTILITY FUNCTIONS
# ==============================================================================
def col_letter(x_mm: float) -> str:
    idx = int(x_mm // TILE_PITCH_MM)
    if idx < 26:
        return chr(ord("A") + idx)
    return chr(ord("A") + (idx // 26) - 1) + chr(ord("A") + (idx % 26))


def tile_addr(x_mm: float, y_mm: float) -> str:
    row_num = int(y_mm // TILE_PITCH_MM) + 1
    return f"{col_letter(x_mm)}{row_num:02d}"


def build_butt_joint_tree(service: str, w: float, h: float, zc: float,
                          spine_x: float, branches: list, entry_y: float = 9900.0) -> list:
    """
    Build a single connected, 100% axis-aligned, butt-jointed (0.0 mm overlap,
    0.0 mm contact gap) route network starting at West wall (X = 0, Y = entry_y).
    """
    segs = []
    ys = [yb for yb, _ in branches] + [entry_y]
    y_min = min(ys) - 0.5 * w
    y_max = max(ys) + 0.5 * w

    # 1. Entry segment from West wall X=0 to West face of Spine (X = spine_x - w/2)
    segs.append({
        "service": service,
        "role": "Entry",
        "p0": (0.0, entry_y, zc),
        "p1": (spine_x - 0.5 * w, entry_y, zc),
        "w": w,
        "h": h,
        "axis": "X",
    })
    # 2. North-South Spine at X = spine_x inside West Service Strip
    segs.append({
        "service": service,
        "role": "Spine",
        "p0": (spine_x, y_min, zc),
        "p1": (spine_x, y_max, zc),
        "w": w,
        "h": h,
        "axis": "Y",
    })
    # 3. Eastward Branches starting flush at East face of Spine (X = spine_x + w/2)
    for idx, (yb, x_end) in enumerate(branches, start=1):
        segs.append({
            "service": service,
            "role": f"Branch-{idx:02d}",
            "p0": (spine_x + 0.5 * w, yb, zc),
            "p1": (x_end, yb, zc),
            "w": w,
            "h": h,
            "axis": "X",
        })
    return segs


# ==============================================================================
# IFC4 GEOMETRY & PROPERTY-SET BUILDERS (2D PROFILE POINTS ONLY, METRE MATRIX)
# ==============================================================================
def make_pset(model, element, pset_name: str, props: dict):
    pset = ifcopenshell.api.run("pset.add_pset", model, product=element, name=pset_name)
    pset.GlobalId = det_guid(f"pset:{element.GlobalId}:{pset_name}")
    ifcopenshell.api.run("pset.edit_pset", model, pset=pset, properties=props)
    return pset


def place_matrix(cx_mm: float, cy_mm: float, z0_mm: float, rot_z_rad: float = 0.0) -> np.ndarray:
    """Placement matrix with translation in METRES (required by ifcopenshell.api)."""
    c = math.cos(rot_z_rad)
    s = math.sin(rot_z_rad)
    M = np.eye(4, dtype=float)
    M[0, 0], M[0, 1] = c, -s
    M[1, 0], M[1, 1] = s, c
    M[0, 3] = cx_mm / 1000.0
    M[1, 3] = cy_mm / 1000.0
    M[2, 3] = z0_mm / 1000.0
    return M


def add_box_element(model, body_ctx, storey, ifc_class: str, predefined_type: str,
                    object_type: str, name: str, w_mm: float, d_mm: float, h_mm: float,
                    cx_mm: float, cy_mm: float, z0_mm: float, facing: str = "NORTH"):
    """Create a vertical extruded rectangular prism rotated about its footprint centre."""
    elem = ifcopenshell.api.run(
        "root.create_entity", model,
        ifc_class=ifc_class, name=name, predefined_type=predefined_type
    )
    elem.GlobalId = det_guid(f"{ifc_class}:{name}")
    elem.ObjectType = object_type
    ifcopenshell.api.run("spatial.assign_container", model, products=[elem], relating_structure=storey)

    # 2D profile (no 3D points!)
    prof = model.createIfcRectangleProfileDef("AREA", None, None, float(w_mm), float(d_mm))
    pos = model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    extr_dir = model.createIfcDirection((0.0, 0.0, 1.0))
    solid = model.createIfcExtrudedAreaSolid(prof, pos, extr_dir, float(h_mm))
    rep = model.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])
    ifcopenshell.api.run("geometry.assign_representation", model, product=elem, representation=rep)

    # Facing rotation about footprint centre: NORTH (+Y) = 0 rad, SOUTH (-Y) = pi rad
    rot_z = 0.0 if facing == "NORTH" else math.pi
    M = place_matrix(cx_mm, cy_mm, z0_mm, rot_z_rad=rot_z)
    ifcopenshell.api.run("geometry.edit_object_placement", model, product=elem, matrix=M)
    return elem


def add_cylinder_element(model, body_ctx, storey, ifc_class: str, predefined_type: str,
                         object_type: str, name: str, radius_mm: float, h_mm: float,
                         cx_mm: float, cy_mm: float, z0_mm: float):
    """Create a vertical cylinder using a 2D IfcCircleProfileDef."""
    elem = ifcopenshell.api.run(
        "root.create_entity", model,
        ifc_class=ifc_class, name=name, predefined_type=predefined_type
    )
    elem.GlobalId = det_guid(f"{ifc_class}:{name}")
    elem.ObjectType = object_type
    ifcopenshell.api.run("spatial.assign_container", model, products=[elem], relating_structure=storey)

    prof = model.createIfcCircleProfileDef("AREA", None, None, float(radius_mm))
    pos = model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    extr_dir = model.createIfcDirection((0.0, 0.0, 1.0))
    solid = model.createIfcExtrudedAreaSolid(prof, pos, extr_dir, float(h_mm))
    rep = model.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])
    ifcopenshell.api.run("geometry.assign_representation", model, product=elem, representation=rep)

    M = place_matrix(cx_mm, cy_mm, z0_mm, rot_z_rad=0.0)
    ifcopenshell.api.run("geometry.edit_object_placement", model, product=elem, matrix=M)
    return elem


def add_route_segment(model, body_ctx, storey, system, ifc_class: str, predefined_type: str,
                      object_type: str, name: str, seg: dict, is_pipe: bool = False):
    """Create a straight axis-aligned route segment using a 2D profile extruded along its axis."""
    (x0, y0, z0), (x1, y1, z1) = seg["p0"], seg["p1"]
    w_mm, h_mm = float(seg["w"]), float(seg["h"])
    length_mm = math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2 + (z1 - z0) ** 2)
    assert length_mm > 1.0, f"Degenerate segment {name}"

    elem = ifcopenshell.api.run(
        "root.create_entity", model,
        ifc_class=ifc_class, name=name, predefined_type=predefined_type
    )
    elem.GlobalId = det_guid(f"{ifc_class}:{name}")
    elem.ObjectType = object_type
    ifcopenshell.api.run("spatial.assign_container", model, products=[elem], relating_structure=storey)
    ifcopenshell.api.run("system.assign_system", model, products=[elem], system=system)

    if is_pipe:
        prof = model.createIfcCircleProfileDef("AREA", None, None, 0.5 * w_mm)
    else:
        prof = model.createIfcRectangleProfileDef("AREA", None, None, w_mm, h_mm)

    pos = model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    extr_dir = model.createIfcDirection((0.0, 0.0, 1.0))
    solid = model.createIfcExtrudedAreaSolid(prof, pos, extr_dir, float(length_mm))
    rep = model.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])
    ifcopenshell.api.run("geometry.assign_representation", model, product=elem, representation=rep)

    # Proper right-handed orientation mapping local +Z -> segment direction
    M = np.eye(4, dtype=float)
    if seg["axis"] == "X":
        # Local +X (W) -> World +Y, Local +Y (H) -> World +Z, Local +Z (L) -> World +X
        sx = 1.0 if x1 >= x0 else -1.0
        M[0:3, 0] = [0.0, sx, 0.0]
        M[0:3, 1] = [0.0, 0.0, 1.0]
        M[0:3, 2] = [sx, 0.0, 0.0]
    elif seg["axis"] == "Y":
        # Local +X (W) -> World +X, Local +Y (H) -> World -Z, Local +Z (L) -> World +Y
        sy = 1.0 if y1 >= y0 else -1.0
        M[0:3, 0] = [sy, 0.0, 0.0]
        M[0:3, 1] = [0.0, 0.0, -1.0]
        M[0:3, 2] = [0.0, sy, 0.0]
    else:
        sz = 1.0 if z1 >= z0 else -1.0
        M[0:3, 0] = [1.0, 0.0, 0.0]
        M[0:3, 1] = [0.0, sz, 0.0]
        M[0:3, 2] = [0.0, 0.0, sz]

    # Translation in METRES
    M[0, 3] = x0 / 1000.0
    M[1, 3] = y0 / 1000.0
    M[2, 3] = z0 / 1000.0
    ifcopenshell.api.run("geometry.edit_object_placement", model, product=elem, matrix=M)
    return elem, length_mm


# ==============================================================================
# MAIN MODEL BUILDER
# ==============================================================================
def build_model(output_path: str):
    model = ifcopenshell.api.run("project.create_file", version="IFC4")

    # Spatial structure: IfcProject -> IfcSite -> IfcBuilding -> IfcBuildingStorey
    project = ifcopenshell.api.run(
        "root.create_entity", model, ifc_class="IfcProject", name="dc_model__hall_seed000_d000"
    )
    project.GlobalId = det_guid("project:hall_seed000_d000")
    ifcopenshell.api.run("unit.assign_unit", model, length={"is_metric": True, "raw": "MILLIMETRES"})

    model_ctx = ifcopenshell.api.run("context.add_context", model, context_type="Model")
    body_ctx = ifcopenshell.api.run(
        "context.add_context", model,
        context_type="Model", context_identifier="Body",
        target_view="MODEL_VIEW", parent=model_ctx
    )

    site = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSite", name="Site")
    site.GlobalId = det_guid("site:Site")
    building = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuilding", name="Data Center")
    building.GlobalId = det_guid("building:DataCenter")
    storey = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuildingStorey", name="Data Hall")
    storey.GlobalId = det_guid("storey:DataHall")
    storey.Elevation = 0.0

    ifcopenshell.api.run("aggregate.assign_object", model, products=[site], relating_object=project)
    ifcopenshell.api.run("aggregate.assign_object", model, products=[building], relating_object=site)
    ifcopenshell.api.run("aggregate.assign_object", model, products=[storey], relating_object=building)

    # Set explicit identity placements on spatial containers
    for sp in (site, building, storey):
        ifcopenshell.api.run("geometry.edit_object_placement", model, product=sp, matrix=np.eye(4))

    make_pset(model, storey, "Pset_DCM_DataHall", {
        "HallWidth_mm": HALL_WIDTH_MM,
        "HallDepth_mm": HALL_DEPTH_MM,
        "TilePitch_mm": TILE_PITCH_MM,
        "ClearHeight_mm": MIN_CLEAR_HEIGHT_MM,
        "CeilingSoffit_mm": CEILING_SOFFIT_MM,
        "PlenumDepth_mm": abs(PLENUM_SLAB_TOP_MM),
        "AccessFloorThickness_mm": ACCESS_FLOOR_THK_MM,
        "CeilingSprinklerDeflector_mm": SPRINKLER_CEIL_DEFL_MM,
        "InAisleSprinklerDeflector_mm": SPRINKLER_AISLE_DEFL_MM,
        "SprinklerStandoff_mm": SPRINKLER_STANDOFF_MM,
        "CabinetCount": 128,
        "CRAHCount": 22,
        "PDUCount": 6,
        "ColumnCount": 6,
        "SprinklerCount": 79,
    })

    # --------------------------------------------------------------------------
    # 1. ACCESS FLOOR, STRUCTURAL SLAB & CEILING SLAB
    # --------------------------------------------------------------------------
    af = add_box_element(
        model, body_ctx, storey, "IfcSlab", "FLOOR", "AccessFloor", "AccessFloor",
        HALL_WIDTH_MM, HALL_DEPTH_MM, ACCESS_FLOOR_THK_MM,
        0.5 * HALL_WIDTH_MM, 0.5 * HALL_DEPTH_MM, -ACCESS_FLOOR_THK_MM, "NORTH"
    )
    make_pset(model, af, "Pset_DCM_AccessFloor", {
        "Thickness_mm": ACCESS_FLOOR_THK_MM,
        "TopElevation_mm": 0.0,
        "UndersideElevation_mm": -ACCESS_FLOOR_THK_MM,
        "PlenumClearHeight_mm": abs(PLENUM_SLAB_TOP_MM) - ACCESS_FLOOR_THK_MM,
        "TilePitch_mm": TILE_PITCH_MM,
    })

    ss = add_box_element(
        model, body_ctx, storey, "IfcSlab", "BASESLAB", "StructuralSlab", "StructuralSlab",
        HALL_WIDTH_MM, HALL_DEPTH_MM, 200.0,
        0.5 * HALL_WIDTH_MM, 0.5 * HALL_DEPTH_MM, PLENUM_SLAB_TOP_MM - 200.0, "NORTH"
    )
    make_pset(model, ss, "Pset_DCM_Slab", {"TopElevation_mm": PLENUM_SLAB_TOP_MM})

    cs = add_box_element(
        model, body_ctx, storey, "IfcSlab", "ROOF", "CeilingSlab", "CeilingSlab",
        HALL_WIDTH_MM, HALL_DEPTH_MM, 200.0,
        0.5 * HALL_WIDTH_MM, 0.5 * HALL_DEPTH_MM, CEILING_SOFFIT_MM, "NORTH"
    )
    make_pset(model, cs, "Pset_DCM_Slab", {"SoffitElevation_mm": CEILING_SOFFIT_MM})

    # --------------------------------------------------------------------------
    # 2. STRUCTURAL COLUMNS (6 x 600 x 600 mm, Z = 0..3600)
    # --------------------------------------------------------------------------
    for cname, cx, cy, grid_id in COLUMNS:
        col = add_box_element(
            model, body_ctx, storey, "IfcColumn", "COLUMN", "StructuralColumn", cname,
            600.0, 600.0, CEILING_SOFFIT_MM, cx, cy, 0.0, "NORTH"
        )
        make_pset(model, col, "Pset_DCM_Column", {
            "GridLine": grid_id,
            "Width_mm": 600.0,
            "Depth_mm": 600.0,
            "BaseElevation_mm": 0.0,
            "TopElevation_mm": CEILING_SOFFIT_MM,
        })

    # --------------------------------------------------------------------------
    # 3. CABINETS (128) & IN-ROW CRAHs (18) — PIECEWISE WEST-TO-EAST ACCUMULATION
    # --------------------------------------------------------------------------
    row_east_ends = {}
    row_y_bounds = {}
    row_facings = {}

    for rname, y0, facing, wseq, eseq in ROW_SPECS:
        cab_idx = 0
        cu_idx = 0
        for half_start, seq in [(1800.0, wseq), (11400.0, eseq)]:
            x = half_start
            for btype, cnt in seq:
                w = BAY_WIDTH_MM[btype]
                for _ in range(cnt):
                    if btype in ("C1", "N1"):
                        cab_idx += 1
                        r_name = f"Rack-{rname}{cab_idx:02d}"
                        rack = add_box_element(
                            model, body_ctx, storey,
                            "IfcFurniture", "USERDEFINED", "Rack", r_name,
                            w, 1200.0, 2000.0, x + 0.5 * w, y0 + 600.0, 0.0, facing
                        )
                        make_pset(model, rack, "Pset_DCM_Rack", {
                            "Row": rname,
                            "BayType": btype,
                            "Width_mm": w,
                            "Depth_mm": 1200.0,
                            "Height_mm": 2000.0,
                            "RackUnits": 42,
                            "Power_kW": 8.0,
                            "Load_kg": 1363.0,
                            "Facing": facing,
                            "TileAddress": tile_addr(x, y0),
                        })
                    elif btype == "CU":
                        cu_idx += 1
                        c_name = f"CRAH-{rname}-{cu_idx:02d}"
                        crah = add_box_element(
                            model, body_ctx, storey,
                            "IfcUnitaryEquipment", "AIRCONDITIONINGUNIT", "CRAH", c_name,
                            w, 1200.0, 2000.0, x + 0.5 * w, y0 + 600.0, 0.0, facing
                        )
                        make_pset(model, crah, "Pset_DCM_CRAH", {
                            "CRAHType": "InRow",
                            "Row": rname,
                            "Width_mm": w,
                            "Depth_mm": 1200.0,
                            "Height_mm": 2000.0,
                            "CoolingCapacity_kW": 50.0,
                            "Airflow_m3h": 9000.0,
                            "PipeConnectionDN": 50,
                            "Facing": facing,
                            "TileAddress": tile_addr(x, y0),
                        })
                    x += w
            if half_start > 5000.0:
                row_east_ends[rname] = x
                row_y_bounds[rname] = (y0, y0 + 1200.0)
                row_facings[rname] = facing

    # --------------------------------------------------------------------------
    # 4. PERIMETER CRAH UNITS (4 x 1200 x 900 x 2000 mm, Facing NORTH)
    # --------------------------------------------------------------------------
    for cname, x0, y0, taddr in PERIMETER_CRAHS:
        crah = add_box_element(
            model, body_ctx, storey,
            "IfcUnitaryEquipment", "AIRCONDITIONINGUNIT", "CRAH", cname,
            1200.0, 900.0, 2000.0, x0 + 600.0, y0 + 450.0, 0.0, "NORTH"
        )
        make_pset(model, crah, "Pset_DCM_CRAH", {
            "CRAHType": "Perimeter",
            "Row": "Perimeter",
            "Width_mm": 1200.0,
            "Depth_mm": 900.0,
            "Height_mm": 2000.0,
            "CoolingCapacity_kW": 100.0,
            "Airflow_m3h": 20000.0,
            "PipeConnectionDN": 100,
            "Facing": "NORTH",
            "TileAddress": taddr,
        })

    # --------------------------------------------------------------------------
    # 5. PDU UNITS (6 x 762 x 813 x 1959 mm, 1800 mm east of each row)
    # --------------------------------------------------------------------------
    for idx, rname in enumerate(["A", "B", "C", "D", "E", "F"], start=1):
        px0 = row_east_ends[rname] + 1800.0
        y0, y1 = row_y_bounds[rname]
        facing = row_facings[rname]
        py0 = y0 if facing == "SOUTH" else (y1 - 813.0)
        pname = f"PDU-{idx:02d}"
        pdu = add_box_element(
            model, body_ctx, storey,
            "IfcElectricDistributionBoard", "DISTRIBUTIONBOARD", "PDU", pname,
            762.0, 813.0, 1959.0, px0 + 381.0, py0 + 406.5, 0.0, facing
        )
        make_pset(model, pdu, "Pset_DCM_PDU", {
            "Row": rname,
            "Width_mm": 762.0,
            "Depth_mm": 813.0,
            "Height_mm": 1959.0,
            "Rating_kVA": 225.0,
            "WorkingSpaceFront_mm": 900.0,
            "DedicatedSpaceAbove_mm": 1800.0,
            "Facing": facing,
            "TileAddress": tile_addr(px0, py0),
        })

    # --------------------------------------------------------------------------
    # 6. COLD-AISLE CONTAINMENT (CAC-BC & CAC-DE: 4 Roof Panels + 8 End Doors)
    # --------------------------------------------------------------------------
    for tag, y_aisle0, y_aisle1 in CONTAINMENT_KITS:
        yc = 0.5 * (y_aisle0 + y_aisle1)
        for suffix, rx0, rx1 in [("Roof-W", 1800.0, 10200.0), ("Roof-E", 11400.0, 19800.0)]:
            r_elem = add_box_element(
                model, body_ctx, storey,
                "IfcCovering", "CEILING", "ContainmentRoof", f"{tag}-{suffix}",
                rx1 - rx0, 1400.0, 55.5, 0.5 * (rx0 + rx1), yc, 2000.0, "NORTH"
            )
            make_pset(model, r_elem, "Pset_DCM_Containment", {
                "KitTag": tag,
                "ComponentType": "RoofPanel",
                "Length_mm": rx1 - rx0,
                "Width_mm": 1400.0,
                "Thickness_mm": 55.5,
                "UndersideElevation_mm": 2000.0,
                "OverlapPerSide_mm": 100.0,
            })
        for suffix, dx0, dx1 in [
            ("Door-WW", 1740.0, 1800.0),
            ("Door-WE", 10200.0, 10260.0),
            ("Door-EW", 11340.0, 11400.0),
            ("Door-EE", 19800.0, 19860.0),
        ]:
            d_elem = add_box_element(
                model, body_ctx, storey,
                "IfcDoor", "DOOR", "ContainmentDoor", f"{tag}-{suffix}",
                dx1 - dx0, 1200.0, 2055.5, 0.5 * (dx0 + dx1), yc, 0.0, "NORTH"
            )
            make_pset(model, d_elem, "Pset_DCM_Containment", {
                "KitTag": tag,
                "ComponentType": "EndDoor",
                "Thickness_mm": 60.0,
                "Width_mm": 1200.0,
                "Height_mm": 2055.5,
            })

    # --------------------------------------------------------------------------
    # 7. SPRINKLER HEADS (63 Ceiling @ +3575 + 16 In-Aisle @ +1900 = 79 Heads)
    # --------------------------------------------------------------------------
    c_idx = 0
    for j in range(7):
        ny = 1500.0 + 3000.0 * j
        for i in range(9):
            nx = 1500.0 + 3000.0 * i
            x, y = nx, ny
            # Column-relocated heads verified from F-101
            if (nx, ny) == (16500.0, 16500.0):
                x = 16435.0
            elif (nx, ny) == (25500.0, 16500.0):
                y = 16435.0
            c_idx += 1
            spr = add_cylinder_element(
                model, body_ctx, storey,
                "IfcFireSuppressionTerminal", "SPRINKLER", "CeilingSprinkler",
                f"SPR-C{c_idx:02d}", 25.0, CEILING_SOFFIT_MM - SPRINKLER_CEIL_DEFL_MM,
                x, y, SPRINKLER_CEIL_DEFL_MM
            )
            make_pset(model, spr, "Pset_DCM_Sprinkler", {
                "MountType": "Ceiling",
                "DeflectorElevation_mm": SPRINKLER_CEIL_DEFL_MM,
                "StandoffClearance_mm": SPRINKLER_STANDOFF_MM,
                "CoverageArea_m2": 9.0,
                "NFPA13Reference": "10.2.7.2",
            })

    i_idx = 0
    for y_aisle in (7200.0, 12600.0):
        for x_head in IN_AISLE_SPRINKLER_XS:
            i_idx += 1
            spr = add_cylinder_element(
                model, body_ctx, storey,
                "IfcFireSuppressionTerminal", "SPRINKLER", "InAisleSprinkler",
                f"SPR-I{i_idx:02d}", 25.0, 2000.0 - SPRINKLER_AISLE_DEFL_MM,
                x_head, y_aisle, SPRINKLER_AISLE_DEFL_MM
            )
            make_pset(model, spr, "Pset_DCM_Sprinkler", {
                "MountType": "InAisle",
                "DeflectorElevation_mm": SPRINKLER_AISLE_DEFL_MM,
                "StandoffClearance_mm": SPRINKLER_STANDOFF_MM,
                "NFPA13Reference": "10.2.7.4.2",
            })

    # --------------------------------------------------------------------------
    # 8. THREE ROUTED MEP SERVICES (CT-1, BW-1, CHW-1) + SYSTEMS
    # --------------------------------------------------------------------------
    sys_ct = ifcopenshell.api.run(
        "system.add_system", model, ifc_class="IfcDistributionSystem"
    )
    sys_ct.GlobalId = det_guid("system:CT-1")
    sys_ct.Name = "Telecom Cable Tray (CT-1)"
    sys_ct.PredefinedType = "COMMUNICATION"

    sys_bw = ifcopenshell.api.run(
        "system.add_system", model, ifc_class="IfcDistributionSystem"
    )
    sys_bw.GlobalId = det_guid("system:BW-1")
    sys_bw.Name = "Power Busway (BW-1)"
    sys_bw.PredefinedType = "ELECTRICAL"

    sys_chw = ifcopenshell.api.run(
        "system.add_system", model, ifc_class="IfcDistributionSystem"
    )
    sys_chw.GlobalId = det_guid("system:CHW-1")
    sys_chw.Name = "Chilled Water (CHW-1)"
    sys_chw.PredefinedType = "CHILLEDWATER"

    # Service 1: Telecom Cable Tray (CT-1, Overhead Tier 2)
    ct_segs = build_butt_joint_tree(
        "CT-1", CT_WIDTH_MM, CT_HEIGHT_MM, CT_ZC_MM, CT_SPINE_X_MM, CT_BRANCHES, ENTRY_XY_MM[1]
    )
    for idx, seg in enumerate(ct_segs, start=1):
        elem, seg_l = add_route_segment(
            model, body_ctx, storey, sys_ct,
            "IfcCableCarrierSegment", "CABLELADDERSEGMENT", "CableTray",
            f"CT-1-Seg{idx:02d}", seg, is_pipe=False
        )
        make_pset(model, elem, "Pset_DCM_CableTray", {
            "Service": "Telecom",
            "Tag": "CT-1",
            "Role": seg["role"],
            "Width_mm": CT_WIDTH_MM,
            "Height_mm": CT_HEIGHT_MM,
            "Length_mm": round(seg_l, 2),
            "CenterlineElevation_mm": CT_ZC_MM,
            "BottomElevation_mm": CT_ZC_MM - 0.5 * CT_HEIGHT_MM,
            "TopElevation_mm": CT_ZC_MM + 0.5 * CT_HEIGHT_MM,
            "RoutingZone": "Overhead",
            "MinPowerSeparation_mm": 300.0,
        })

    # Service 2: Power Busway (BW-1, Under-Floor Plenum)
    bw_segs = build_butt_joint_tree(
        "BW-1", BW_WIDTH_MM, BW_HEIGHT_MM, BW_ZC_MM, BW_SPINE_X_MM, BW_BRANCHES, ENTRY_XY_MM[1]
    )
    for idx, seg in enumerate(bw_segs, start=1):
        elem, seg_l = add_route_segment(
            model, body_ctx, storey, sys_bw,
            "IfcCableCarrierSegment", "CABLETRUNKINGSEGMENT", "Busway",
            f"BW-1-Seg{idx:02d}", seg, is_pipe=False
        )
        make_pset(model, elem, "Pset_DCM_Busway", {
            "Service": "Power",
            "Tag": "BW-1",
            "Role": seg["role"],
            "Width_mm": BW_WIDTH_MM,
            "Height_mm": BW_HEIGHT_MM,
            "Length_mm": round(seg_l, 2),
            "CenterlineElevation_mm": BW_ZC_MM,
            "BottomElevation_mm": BW_ZC_MM - 0.5 * BW_HEIGHT_MM,
            "TopElevation_mm": BW_ZC_MM + 0.5 * BW_HEIGHT_MM,
            "RoutingZone": "UnderFloor",
            "MaxSupportSpacing_mm": BW_MAX_SUPPORT_MM,
            "MinTelecomSeparation_mm": 300.0,
        })

    # Service 3: Chilled Water Pipe (CHW-1, Overhead Tier 1, 165.1 mm insulated OD)
    chw_segs = build_butt_joint_tree(
        "CHW-1", CHW_INSUL_OD_MM, CHW_INSUL_OD_MM, CHW_ZC_MM, CHW_SPINE_X_MM, CHW_BRANCHES, ENTRY_XY_MM[1]
    )
    for idx, seg in enumerate(chw_segs, start=1):
        elem, seg_l = add_route_segment(
            model, body_ctx, storey, sys_chw,
            "IfcPipeSegment", "RIGIDSEGMENT", "CHWPipe",
            f"CHW-1-Seg{idx:02d}", seg, is_pipe=True
        )
        make_pset(model, elem, "Pset_DCM_Pipe", {
            "Service": "ChilledWater",
            "Tag": "CHW-1",
            "Role": seg["role"],
            "NominalDiameter_mm": 100.0,
            "BareOD_mm": CHW_BARE_OD_MM,
            "InsulationThickness_mm": CHW_INSUL_THK_MM,
            "InsulatedOD_mm": CHW_INSUL_OD_MM,
            "Length_mm": round(seg_l, 2),
            "CenterlineElevation_mm": CHW_ZC_MM,
            "BottomElevation_mm": round(CHW_ZC_MM - 0.5 * CHW_INSUL_OD_MM, 2),
            "TopElevation_mm": round(CHW_ZC_MM + 0.5 * CHW_INSUL_OD_MM, 2),
            "RoutingZone": "Overhead",
        })

    # --------------------------------------------------------------------------
    # 9. OPTIONAL DIAGNOSTICS: BUSWAY SUPPORTS (<= 1450 mm <= 1500 mm MAX) & TERMINATIONS
    # --------------------------------------------------------------------------
    # Floor-mounted under-floor busway support pedestals from structural slab (-900)
    # up to busway underside (-220). Strictly enforces L / (N - 1) <= 1450 mm <= 1500 mm!
    sup_idx = 0
    bw_bot_z = BW_ZC_MM - 0.5 * BW_HEIGHT_MM  # -220.0 mm
    sup_h = bw_bot_z - PLENUM_SLAB_TOP_MM     # 680.0 mm
    sup_size = 40.0
    max_design_spacing = 1450.0

    for seg in bw_segs:
        (x0, y0, _), (x1, y1, _) = seg["p0"], seg["p1"]
        seg_l = math.hypot(x1 - x0, y1 - y0)
        # Keep 100 mm edge inset from butt joints so supports never touch perpendicular pedestals
        inset = min(100.0, 0.25 * seg_l)
        span = max(0.0, seg_l - 2.0 * inset)
        n_sup = max(2, math.ceil(span / max_design_spacing) + 1)
        actual_spacing = span / (n_sup - 1) if n_sup > 1 else 0.0
        assert actual_spacing <= BW_MAX_SUPPORT_MM, f"Support spacing {actual_spacing} > 1500"
        ux, uy = (x1 - x0) / seg_l, (y1 - y0) / seg_l
        for k in range(n_sup):
            d = inset + k * actual_spacing
            sx, sy = x0 + d * ux, y0 + d * uy
            sup_idx += 1
            sup = add_box_element(
                model, body_ctx, storey,
                "IfcBuildingElementProxy", "USERDEFINED", "BuswaySupport",
                f"BW-1-Support-{sup_idx:03d}",
                sup_size, sup_size, sup_h, sx, sy, PLENUM_SLAB_TOP_MM, "NORTH"
            )
            make_pset(model, sup, "Pset_DCM_Support", {
                "ServiceTag": "BW-1",
                "SegmentRole": seg["role"],
                "Spacing_mm": round(actual_spacing, 2),
                "MaxAllowedSpacing_mm": BW_MAX_SUPPORT_MM,
                "BaseElevation_mm": PLENUM_SLAB_TOP_MM,
                "TopElevation_mm": bw_bot_z,
            })

    # Compact branch-end termination markers (40x40x40 mm, flush at each branch East end,
    # strictly inside each service's legal vertical band, 0 mm clash)
    term_idx = 0
    for tag, segs in [("CT-1", ct_segs), ("BW-1", bw_segs), ("CHW-1", chw_segs)]:
        for seg in segs:
            if seg["role"].startswith("Branch-"):
                x_end, y_end, z_c = seg["p1"]
                term_idx += 1
                t_elem = add_box_element(
                    model, body_ctx, storey,
                    "IfcBuildingElementProxy", "USERDEFINED", "ServiceTermination",
                    f"{tag}-Termination-{term_idx:02d}",
                    40.0, 40.0, 40.0, x_end + 20.0, y_end, z_c - 20.0, "NORTH"
                )
                make_pset(model, t_elem, "Pset_DCM_Termination", {
                    "ServiceTag": tag,
                    "BranchRole": seg["role"],
                    "Elevation_mm": z_c,
                })

    # Make every IfcRelationship GlobalId, set ordering, and STEP header 100% deterministic
    for ua in model.by_type("IfcUnitAssignment"):
        if ua.Units:
            ua.Units = tuple(sorted(ua.Units, key=lambda u: u.id()))
    for r_idx, rel in enumerate(model.by_type("IfcRelationship")):
        rel.GlobalId = det_guid(f"rel:{rel.is_a()}:{r_idx}")
        if hasattr(rel, "RelatedElements") and rel.RelatedElements:
            rel.RelatedElements = tuple(sorted(rel.RelatedElements, key=lambda e: e.id()))
        if hasattr(rel, "RelatedObjects") and rel.RelatedObjects:
            rel.RelatedObjects = tuple(sorted(rel.RelatedObjects, key=lambda e: e.id()))
    model.header.file_name.time_stamp = "2026-01-01T00:00:00"
    model.header.file_name.name = os.path.basename(output_path)

    # Write IFC4 file
    out_dir = os.path.dirname(os.path.abspath(output_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    model.write(output_path)


if __name__ == "__main__":
    out_file = sys.argv[1] if len(sys.argv) > 1 else "output/model.ifc"
    build_model(out_file)
