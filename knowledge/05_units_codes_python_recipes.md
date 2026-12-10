# Engineering Units, Codes & Python Verification Recipes

## 1. Exact SI <-> US Customary Conversion Table

| Quantity | US Customary | Exact / High-Precision SI Equivalent | Reverse Factor |
|---|---|---|---|
| Length | `1 in` / `1 ft` | `25.4 mm` (exact) / `0.3048 m` (exact) | `1 m = 3.28084 ft = 39.3701 in` |
| Area | `1 ft^2` / `1 yd^2` / `1 acre` | `0.09290304 m^2` / `0.836127 m^2` / `4046.856 m^2` | `1 m^2 = 10.76391 ft^2`; `1 ha = 2.47105 acre` |
| Volume | `1 ft^3` / `1 yd^3` / `1 US gal` | `0.02831685 m^3` / `0.7645549 m^3` / `3.785412 L` | `1 m^3 = 35.3147 ft^3 = 1.30795 yd^3 = 264.172 gal` |
| Mass / Force | `1 lbm` / `1 lbf` / `1 kip` | `0.45359237 kg` / `4.4482216 N` / `4.4482216 kN` | `1 kN = 0.224809 kip = 224.809 lbf` |
| Stress / Pressure | `1 psi` / `1 ksi` / `1 psf` / `1 ksf` | `6.894757 kPa` / `6.894757 MPa` / `47.88026 Pa` / `47.88026 kPa` | `1 MPa = 145.0377 psi`; `1 kPa = 20.8854 psf` |
| Hydrostatic / Bar | `1 ft H2O` / `1 bar` / `1 atm` | `2.98898 kPa` (`0.43353 psi`) / `100 kPa` / `101.325 kPa` | `1 psi = 2.30666 ft H2O` |
| Unit Weight | `gamma_w = 62.428 pcf` (`1 pcf`) | `gamma_w = 9.80665 kN/m^3` (`0.157087 kN/m^3`) | `1 kN/m^3 = 6.36588 pcf` |
| Distributed Load | `1 plf` / `1 klf` | `14.5939 N/m` / `14.5939 kN/m` | `1 kN/m = 68.5218 plf` |
| Moment / Torque | `1 kip-ft` / `1 kip-in` | `1.355818 kN-m` / `0.112985 kN-m` | `1 kN-m = 0.737562 kip-ft` |
| Flow Rate | `1 GPM` / `1 CFM` / `1 cfs` | `0.0630902 L/s` / `0.471947 L/s` / `0.0283168 m^3/s` | `1 cfs = 448.831 GPM`; `1 m^3/h = 4.40287 GPM` |
| Thermal / Power | `1 BTU` / `1 BTU/h` / `1 RT` / `1 HP` | `1.055056 kJ` / `0.293071 W` / `3.51685 kW` / `0.745700 kW` | `1 kW = 3412.14 BTU/h = 0.284345 RT = 1.34102 HP` |
| Temperature | `T_F` (`Delta_T_F`) | `T_C = (T_F - 32) * 5/9` (`Delta_T_C = Delta_T_F * 5/9`) | `T_F = 1.8 * T_C + 32` |
| Electrical | `1 kcmil` / `1 ohm/kft` | `0.506707 mm^2` / `3.28084 ohm/km` | `1 mm^2 = 1.97353 kcmil`; `1 ohm/km = 0.3048 ohm/kft` |

### Dimensional-Consistency Discipline
1. **Explicit unit suffixes on every variable:** `P_kips`, `q_psf`, `L_ft`, `f_c_psi`, `v_mps`, `Q_gpm`, `T_C`. Never store ambiguous bare names (`load`, `stress`, `len`).
2. **Single canonical internal unit system:** Convert every input at the top of your script into ONE consistent system (all US `kips-in` or `lbf-ft`, OR all SI `N-m` / `kN-m`), perform all math, and convert back only when formatting outputs.
3. **Classic traps:** `sqrt(f'c)` empirical constants (`2*sqrt(f'c [psi]) != 2*sqrt(f'c [MPa])`); `log10` vs. `ln` in consolidation/ICEA/ISO 834; `deg` vs. `rad` in `math.sin`/`tan`; `SY` vs. `SF` (`9x`); `CY` vs. `CF` (`27x`); `kW_AC` vs. `kW_DC`; IFC length unit `mm` vs. `m` (`1000x`); meteorological "wind FROM" azimuth vs. mathematical polar angle.

```python
import math

def compass_from_to_flow_vec(azimuth_from_deg: float) -> tuple[float, float, float]:
    """Convert meteorological 'wind FROM' azimuth (deg CW from +Y North) to Cartesian unit flow (+X=E, +Y=N)."""
    rad = math.radians(azimuth_from_deg)
    return (-math.sin(rad), -math.cos(rad), 0.0)

def ceil_dec(val: float, decimals: int) -> float:
    """Safety-conservative upward rounding for required minimums (endTime, clearance, thickness, count)."""
    scale = 10 ** decimals
    return math.ceil(val * scale - 1e-12) / scale

def floor_dec(val: float, decimals: int) -> float:
    """Safety-conservative downward rounding for maximum limits (writeInterval, deltaT, maxCo, s_max)."""
    scale = 10 ** decimals
    return math.floor(val * scale + 1e-12) / scale
```

---

## 2. Excel (`openpyxl`) + LibreOffice Recalculation & Live Propagation Audit

Always call the built-in **`inspect_xlsx_live(path)`** tool (or run the pattern below) to recalculate via headless LibreOffice with an isolated user profile (`-env:UserInstallation=file://...`), verify zero formula errors (`#REF!`, `#DIV/0!`, `#VALUE!`, `#NAME?`, `#N/A`, `#NUM!`, `#SPILL!`, `Err:*`), verify zero uncached (`None`) formula cells on disk, detect hardcoded static floats in calculated/total columns, AND prove live input-perturbation propagation (`propagates == True`, `dead_input_sheets == []`):

```python
import subprocess, tempfile
from pathlib import Path
import openpyxl

EXCEL_ERRORS = {"#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!", "#SPILL!", "#CALC!"}

def recalc_xlsx_inplace(xlsx_path: str) -> None:
    """Recalculate workbook via isolated headless LibreOffice and save cached values."""
    p = Path(xlsx_path)
    with tempfile.TemporaryDirectory(prefix="lo_recalc_") as tmp:
        prof = Path(tmp) / "prof"
        out = Path(tmp) / "out"
        out.mkdir()
        subprocess.run(
            ["libreoffice", "--headless", "--norestore", "--nolockcheck",
             f"-env:UserInstallation=file://{prof}", "--convert-to", "xlsx",
             "--outdir", str(out), str(p)],
            check=True, capture_output=True, text=True, timeout=90,
        )
        p.write_bytes((out / p.name).read_bytes())
```

---

## 3. Word (`python-docx`) & PDF (`pypdf` / `pdfplumber`) Inspection

```python
import re
from docx import Document
import pdfplumber

PLACEHOLDER_RE = re.compile(r"\b(?:TBD|TODO|FIXME|XXX|PLACEHOLDER|NaN|inf)\b|\[insert\]", re.I)

def _collect_container_text(container) -> list[str]:
    out = [p.text for p in container.paragraphs]
    for tbl in container.tables:
        for row in tbl.rows:
            out.extend(c.text for c in row.cells)
    return out

def audit_docx(docx_path: str) -> dict:
    doc = Document(docx_path)
    texts = _collect_container_text(doc)
    for sec in doc.sections:
        for hf in (sec.header, sec.first_page_header, sec.even_page_header,
                   sec.footer, sec.first_page_footer, sec.even_page_footer):
            if hf is not None:
                texts.extend(_collect_container_text(hf))
    full = "\n".join(texts)
    return {
        "paragraphs": len(doc.paragraphs),
        "tables": len(doc.tables),
        "chars": len(full),
        "placeholders": PLACEHOLDER_RE.findall(full),
    }

def extract_pdf_summary(pdf_path: str) -> dict:
    with pdfplumber.open(pdf_path) as pdf:
        pages = [p.extract_text() or "" for p in pdf.pages]
        tables = sum(len(p.extract_tables()) for p in pdf.pages)
    return {"pages": len(pages), "tables": tables, "nonempty_pages": sum(bool(t.strip()) for t in pages)}
```
*(When `pdftoppm -png -r 150 file.pdf /tmp/page` is available, render PDFs/converted DOCX/XLSX pages to inspect visual layout, truncation, and overlapping labels.)*

---

## 4. IFC4 (`ifcopenshell`) Dual-BVH Clash, Stacked-Headroom & Z-Envelope Audit

Prefer calling the built-in **`inspect_ifc_3d(ifc_path, generator_script=...)`** tool directly. When writing custom scripts, ALWAYS run **both** penetration (`clash_intersection_many`) AND zero-gap coplanar touching (`clash_collision_many(..., allow_touching=False)`) via `ifcopenshell.geom.tree`, plus stacked-run XY-overlap vertical access headroom (`>= 300 mm` overhead AND under-floor) and full Z-envelopes across ALL `IfcProduct` shapes (note: `ifcopenshell.geom` always emits vertices in **metres**):

```python
import numpy as np
import ifcopenshell, ifcopenshell.geom, ifcopenshell.util.unit

MEP_DIST = ("IfcCableCarrierSegment", "IfcCableSegment", "IfcPipeSegment", "IfcDuctSegment",
            "IfcCableCarrierFitting", "IfcPipeFitting", "IfcDuctFitting")

def audit_ifc_3d(ifc_path: str, tol_mm: float = 2.0, clear_h_mm: float = 2600.0, stack_h_mm: float = 300.0) -> dict:
    model = ifcopenshell.open(ifc_path)
    scale = ifcopenshell.util.unit.calculate_unit_scale(model)  # 0.001=mm, 1.0=m
    settings = ifcopenshell.geom.settings()
    settings.set(settings.USE_WORLD_COORDS, True)
    it, tree = ifcopenshell.geom.iterator(settings, model, 2), ifcopenshell.geom.tree()
    meta, prods = {}, []
    if it.initialize():
        while True:
            sh = it.get()
            e = model.by_id(sh.id)
            if not (e.is_a("IfcOpeningElement") or e.is_a("IfcSpace")):
                tree.add_element(sh)
                v = np.asarray(sh.geometry.verts, float).reshape(-1, 3) * 1000.0
                if len(v):
                    meta[e.id()] = (e.is_a(), e.Name or f"#{e.id()}", v.min(0), v.max(0))
                    prods.append(e)
            if not it.next():
                break
    pk = lambda c: tuple(sorted((model.by_guid(c.a.get_guid()).id(), model.by_guid(c.b.get_guid()).id())))
    pen = {pk(c) for c in tree.clash_intersection_many(prods, prods, tolerance=tol_mm / 1000.0, check_all=True)}
    pen = {(i, j) for i, j in pen if i != j}
    col = {pk(c) for c in tree.clash_collision_many(prods, prods, allow_touching=False)}
    touch = sorted((col - pen) - {(i, i) for i in meta})
    runs = [(k, v) for k, v in meta.items() if v[0] in MEP_DIST]
    stacks = []
    for i in range(len(runs)):
        _, (_, n1, lo1, hi1) = runs[i]
        for j in range(i + 1, len(runs)):
            _, (_, n2, lo2, hi2) = runs[j]
            if min(hi1[0], hi2[0]) - max(lo1[0], lo2[0]) > 1.0 and min(hi1[1], hi2[1]) - max(lo1[1], lo2[1]) > 1.0:
                dz = max(lo2[2] - hi1[2], lo1[2] - hi2[2])
                if 1.0 < dz < stack_h_mm:
                    stacks.append((n1, n2, round(float(dz), 1)))
    low = [(c, n, round(float(lo[2]), 1)) for c, n, lo, _ in meta.values() if 1.0 < lo[2] < clear_h_mm]
    return {"unit_scale": scale, "geom_elements": len(meta), "penetrations": len(pen),
            "touching_bvh0": len(touch), "stacked_headroom_viols": stacks[:20], "low_elements": low[:20]}
```

---

## 5. DXF (`ezdxf`) Geometry & Layer Audit

```python
import ezdxf
from collections import Counter

def audit_dxf(dxf_path: str) -> dict:
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()
    by_type = Counter(e.dxftype() for e in msp)
    by_layer = Counter(e.dxf.layer for e in msp)
    return {"dxf_version": doc.dxfversion, "insunits": doc.header.get("$INSUNITS"),
            "entity_counts": dict(by_type), "layer_counts": dict(by_layer)}
```

---

## 6. Hard-Safety-Gated Optimization Pattern (`scipy` & Discrete Catalog Sweep)

Never accept an optimized parameter or catalog choice unless EVERY hard safety gate passes with `assert`:

```python
from scipy.optimize import minimize

def hard_safety_violations(x) -> list[str]:
    """Return list of violated constraints (empty list == 100% safe, G = 1)."""
    errs = []
    # Example gates: FOS >= FOS_min, DCR <= 1.0, VD <= 3.0%, clash_count == 0
    if compute_fos(x) < 3.0:
        errs.append(f"FOS={compute_fos(x):.3f} < 3.0")
    if compute_max_dcr(x) > 1.0:
        errs.append(f"DCR={compute_max_dcr(x):.4f} > 1.0")
    return errs

def optimize_catalog_safely(candidates, objective_fn):
    feasible = []
    for cand in candidates:
        errs = hard_safety_violations(cand)
        if not errs:
            feasible.append((objective_fn(cand), cand))
    assert feasible, "No feasible candidate satisfied all hard safety constraints!"
    best_obj, best_cand = min(feasible, key=lambda t: t[0])
    # Final non-negotiable safety gate before exporting deliverables
    final_errs = hard_safety_violations(best_cand)
    assert not final_errs, f"SAFETY GATE FAILED: {final_errs}"
    return best_cand, best_obj
```
- **Discrete optimization tip:** For catalog sizes (wire gauges, wide-flange shapes, footing increments, deck fasteners), exhaustive enumeration or branch-and-bound over feasible discrete choices guarantees the global optimum without rounding bugs.
- **Continuous optimization tip:** Run `scipy.optimize.minimize` (SLSQP/COBYLA/differential_evolution) from multiple feasible starting points, round to practical constructible increments, and RE-RUN `assert not hard_safety_violations(rounded_solution)` after rounding!
