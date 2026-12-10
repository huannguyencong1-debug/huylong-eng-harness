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
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR

def compass_from_to_flow_vec(azimuth_from_deg: float, grid_north_cw_deg: float = 0.0) -> tuple[float, float, float]:
    """Convert meteorological 'wind FROM' azimuth (deg CW from True North) to ENU (+X=E, +Y=N) flow vector."""
    rad = math.radians(azimuth_from_deg - grid_north_cw_deg)
    return (-math.sin(rad), -math.cos(rad), 0.0)

def ceil_dec(val: str | int | float | Decimal, decimals: int) -> Decimal:
    """Exact Decimal upward rounding for required minimums (re-verify inequalities after formatting)."""
    q = Decimal(1).scaleb(-decimals)
    return Decimal(str(val)).quantize(q, rounding=ROUND_CEILING)

def floor_dec(val: str | int | float | Decimal, decimals: int) -> Decimal:
    """Exact Decimal downward rounding for maximum limits (re-verify inequalities after formatting)."""
    q = Decimal(1).scaleb(-decimals)
    return Decimal(str(val)).quantize(q, rounding=ROUND_FLOOR)
```

---

## 2. Excel (`openpyxl`) + LibreOffice Recalculation & Live Propagation Audit

Always call the built-in **`inspect_xlsx_live(path)`** tool to audit original formulas (`ArrayFormula`/`DataTableFormula`), uncached/lost formulas, Excel error cells (`data_type == "e"`), hardcoded totals, and live perturbation propagation. When recalculating a deliverable workbook in-place before running `inspect_xlsx_live`, use an isolated `/tmp` profile URI, verify the converted output parses with zero formula errors, and replace atomically:

```python
import os, subprocess, tempfile
from pathlib import Path
import openpyxl

def recalc_xlsx_inplace(xlsx_path: str) -> None:
    """Recalculate workbook via isolated headless LibreOffice, verify, and replace atomically."""
    p = Path(xlsx_path).resolve()
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="lo_recalc_") as tmp:
        prof = (Path(tmp) / "prof").resolve()
        out = Path(tmp) / "out"
        out.mkdir()
        subprocess.run(
            ["libreoffice", "--headless", "--norestore", "--nolockcheck",
             f"-env:UserInstallation={prof.as_uri()}", "--convert-to", "xlsx",
             "--outdir", str(out), str(p)],
            check=True, capture_output=True, text=True, timeout=90,
        )
        rec = out / p.name
        if not rec.exists() or rec.stat().st_size == 0:
            raise RuntimeError(f"LibreOffice produced no output for {p.name}")
        wb = openpyxl.load_workbook(rec, data_only=True)
        wb.close()
        tmp_dst = p.with_suffix(".tmp.xlsx")
        tmp_dst.write_bytes(rec.read_bytes())
        os.replace(tmp_dst, p)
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

Prefer calling the built-in **`inspect_ifc_3d(ifc_path)`** tool directly (which handles STEP-ID extraction `c.a.id()`, `convert-back-units=False`, `geometry_status` completeness, `allow_touching=True` with intentional IFC port/opening separation, FFL-relative clear height, spatial-indexed stacked headroom, and sprinkler obstructions). Minimal standalone pattern:

```python
import numpy as np
import ifcopenshell, ifcopenshell.geom, ifcopenshell.util.unit

def audit_ifc_3d(ifc_path: str, tol_mm: float = 2.0, ffl_mm: float = 0.0, clear_h_mm: float = 2600.0) -> dict:
    model = ifcopenshell.open(ifc_path)
    scale = ifcopenshell.util.unit.calculate_unit_scale(model)
    settings = ifcopenshell.geom.settings()
    settings.set(settings.USE_WORLD_COORDS, True)
    try: settings.set("convert-back-units", False)
    except Exception: pass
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
    sid = lambda n: n.id() if callable(getattr(n, "id", None)) else model.by_guid(n.get_guid()).id()
    pk = lambda c: tuple(sorted((sid(c.a), sid(c.b))))
    pen = {pk(c) for c in tree.clash_intersection_many(prods, prods, tolerance=tol_mm / 1000.0, check_all=True) if sid(c.a) != sid(c.b)}
    col = {pk(c) for c in tree.clash_collision_many(prods, prods, allow_touching=True) if sid(c.a) != sid(c.b)}
    touch = sorted(col - pen)  # filter intentional IfcRelConnectsPorts / IfcRelFillsElement pairs!
    low = [(c, n, round(float(lo[2] - ffl_mm), 1)) for c, n, lo, _ in meta.values() if 0.0 <= (lo[2] - ffl_mm) < clear_h_mm]
    return {"unit_scale": scale, "geom_elements": len(meta), "penetrations": len(pen),
            "touching_contacts": len(touch), "low_elements": low[:20]}
```

---

## 5. DXF (`ezdxf`) Geometry, Layout & Block Audit

```python
import ezdxf
from collections import Counter

def audit_dxf(dxf_path: str) -> dict:
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()
    by_type = Counter(e.dxftype() for e in msp)
    by_layer = Counter(e.dxf.layer for e in msp)
    inserts = [(e.dxf.name, round(e.dxf.xscale, 4), round(e.dxf.yscale, 4)) for e in msp if e.dxftype() == "INSERT"]
    return {"dxf_version": doc.dxfversion, "insunits": doc.header.get("$INSUNITS"),
            "layouts": [l.name for l in doc.layouts], "entity_counts": dict(by_type),
            "layer_counts": dict(by_layer), "block_inserts_sample": inserts[:20]}
```

---

## 6. Finite, Hard-Safety-Gated Optimization Pattern (`scipy` & Discrete Catalog Sweep)

Never rely on `assert` alone (Python `-O` strips `assert`), and ALWAYS check `math.isfinite()` on inputs, solver states, and objectives (because `NaN < 3.0` and `NaN > 1.0` both evaluate `False`!):

```python
import math
from scipy.optimize import minimize, differential_evolution

def hard_safety_violations(x) -> list[str]:
    """Return list of violated constraints (empty list == 100% finite & safe, G = 1)."""
    errs = []
    fos = compute_fos(x)
    dcr = compute_max_dcr(x)
    if not math.isfinite(fos) or fos < 3.0:
        errs.append(f"FOS={fos!r} < 3.0 or non-finite")
    if not math.isfinite(dcr) or dcr > 1.0:
        errs.append(f"DCR={dcr!r} > 1.0 or non-finite")
    return errs

def optimize_catalog_safely(candidates, objective_fn):
    feasible = []
    for cand in candidates:
        errs = hard_safety_violations(cand)
        if not errs:
            obj = objective_fn(cand)
            if math.isfinite(obj):
                feasible.append((obj, cand))
    if not feasible:
        raise ValueError("No feasible finite candidate satisfied all hard safety constraints!")
    best_obj, best_cand = min(feasible, key=lambda t: t[0])
    final_errs = hard_safety_violations(best_cand)
    if final_errs:
        raise ValueError(f"SAFETY GATE FAILED: {final_errs}")
    return best_cand, best_obj
```
- **Discrete optimization tip:** Exhaustive evaluation over a finite feasible catalog guarantees the optimum within that set; for branch-and-bound, verify valid lower bounds and optimality gap explicitly.
- **Continuous optimization tip:** Use `scipy.optimize.minimize` (SLSQP/COBYLA) from multiple feasible starting points or `scipy.optimize.differential_evolution(...)` (standalone function, NOT a `minimize` method!), verify `res.success` and `math.isfinite`, round to constructible increments, and RE-RUN `hard_safety_violations(rounded_solution)` (raising `ValueError` on any violation) on the final serialized values!
