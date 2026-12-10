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

Always call the built-in **`inspect_xlsx_live(path)`** tool to audit original formulas (`ArrayFormula`/`DataTableFormula`), uncached/lost formulas (including missing sheets), Excel error cells (`data_type == "e"`), hardcoded totals, volatile-filtered live perturbation propagation, and `status == "ok"`. When recalculating a deliverable workbook in-place before running `inspect_xlsx_live`, inventory original formulas FIRST, verify the converted output in BOTH formula mode (`data_only=False`) and cached-value mode (`data_only=True`) with zero lost formulas/errors/blank caches, and only then stage via a unique temp file in the destination directory before `os.replace()`:

```python
import os, subprocess, tempfile
from pathlib import Path
import openpyxl
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

EXCEL_ERRS = {"#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!", "#SPILL!", "#CALC!"}

def _is_formula(cell) -> bool:
    v = cell.value
    return isinstance(v, (ArrayFormula, DataTableFormula)) or cell.data_type == "f" or (
        isinstance(v, str) and v.startswith("=") and cell.data_type != "s"
    )

def recalc_xlsx_inplace(xlsx_path: str) -> None:
    """Recalculate via isolated LibreOffice, verify formula & cache integrity, then atomically replace."""
    p = Path(xlsx_path).resolve()
    wb_orig = openpyxl.load_workbook(p, data_only=False)
    orig_coords = {
        (s, c.coordinate)
        for s in wb_orig.sheetnames if hasattr(wb_orig[s], "iter_rows")
        for row in wb_orig[s].iter_rows() for c in row if _is_formula(c)
    }
    wb_orig.close()
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="lo_recalc_") as tmp:
        prof, out = (Path(tmp) / "prof").resolve(), Path(tmp) / "out"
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
        wb_f = openpyxl.load_workbook(rec, data_only=False)
        wb_v = openpyxl.load_workbook(rec, data_only=True)
        try:
            for s, coord in orig_coords:
                if s not in wb_f.sheetnames or not _is_formula(wb_f[s][coord]):
                    raise RuntimeError(f"Formula lost during LibreOffice recalc: {s}!{coord}")
                cv = wb_v[s][coord]
                if cv.data_type == "e" or cv.value is None or (
                    isinstance(cv.value, str) and (cv.value.strip() in EXCEL_ERRS or cv.value.startswith("Err:"))
                ):
                    raise RuntimeError(f"Broken or empty formula cache at {s}!{coord}: {cv.value!r}")
        finally:
            wb_f.close()
            wb_v.close()
        fd, tmp_name = tempfile.mkstemp(dir=str(p.parent), prefix=f".{p.stem}_", suffix=".xlsx")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(rec.read_bytes())
            os.replace(tmp_name, p)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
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

## 4. IFC (`ifcopenshell`) Release Verification Contract (`inspect_ifc_3d`)

**ALWAYS use the built-in `inspect_ifc_3d(ifc_path=...)` tool for release decisions** — NEVER rely on ad-hoc snippets that ignore `it.initialize() == False`, unmeshed `Body` elements, missing length-unit declarations, multi-storey FFL datums, or deep penetrations. `inspect_ifc_3d` snapshots and hashes the exact bytes verified, verifies bundled EXPRESS rules from a private empty directory, checks finite non-degenerate triangle meshes against every expected `Body`/`Facetation`/`Surface` product, separates verified port/opening touching interfaces from deep penetrations, checks global-and-local stacked-run clearances, resolves per-storey world FFL datums, and checks IFC4/IFC2X3 sprinkler zones.

```python
def evaluate_ifc_audit_report(rep: dict) -> tuple[str, list[str]]:
    """Enforce strict UNVERIFIED vs FAIL vs PASS semantics on inspect_ifc_3d JSON output."""
    if rep.get("status") != "ok":
        if rep.get("status") == "incomplete" or rep.get("geometry_status") != "complete" or not rep.get("datum_complete"):
            return "UNVERIFIED", [f"incomplete IFC verification: status={rep.get('status')}, geom={rep.get('geometry_status')}, val={rep.get('validation_status')}"]
    issues = []
    if rep.get("validation_status") not in ("ok",):
        issues.append(f"validation_status={rep.get('validation_status')}")
    if not rep.get("has_length_unit_declaration"):
        issues.append("missing LENGTHUNIT declaration")
    for k in (
        "schema_error_count", "express_validation_error_count", "bad_2d_profile_count",
        "unchecked_profile_curve_count", "bvh_penetration_clash_count",
        "bvh_penetration_on_interfaces_count", "bvh_touching_collision_count",
        "stacked_headroom_violation_count", "clear_height_band_count",
        "upper_boundary_violation_count", "underfloor_plenum_violation_count",
        "sprinkler_zone_violation_count",
    ):
        if rep.get(k) not in (0, None):
            issues.append(f"{k}={rep.get(k)}")
        elif rep.get(k) is None:
            return "UNVERIFIED", [f"missing metric {k}"]
    return ("PASS" if not issues else "FAIL"), issues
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

Never rely on `assert` alone (Python `-O` strips `assert`), NEVER hardcode fixed `FOS` thresholds (always pass source-governed `fos_min_by_mode` per failure mode & load combo; mark `UNVERIFIED` if basis is absent!), and ALWAYS validate `math.isfinite()` and domain bounds on **EVERY numeric field of candidate `x`** before computing (so an unread `NaN` variable cannot slip into `G = 1`!):

```python
import math
from scipy.optimize import minimize, differential_evolution

def validate_candidate_vars(cand: dict, bounds: dict[str, tuple[float, float]]) -> list[str]:
    """Validate finiteness and domain bounds for EVERY numeric decision variable."""
    errs = []
    for name, val in cand.items():
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            if not math.isfinite(float(val)):
                errs.append(f"non-finite candidate var {name}={val!r}")
    for name, (lo, hi) in bounds.items():
        v = cand.get(name)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(float(v)):
            errs.append(f"missing/non-finite required var {name}={v!r}")
        elif not (lo <= float(v) <= hi):
            errs.append(f"{name}={v} outside [{lo}, {hi}]")
    return errs

def hard_safety_violations(
    cand: dict,
    *,
    fos_min_by_mode: dict[str, float],
    bounds: dict[str, tuple[float, float]],
    dcr_max: float = 1.0,
) -> list[str]:
    """Return violated hard constraints (empty == finite & compliant, G = 1).
    `fos_min_by_mode` MUST come from governing spec/code (e.g., {'bearing_static': ..., 'sliding': ...}).
    """
    errs = validate_candidate_vars(cand, bounds)
    if errs:
        return errs
    if not fos_min_by_mode:
        return ["UNVERIFIED: missing source-governed FOS criteria by failure mode"]
    for mode, fos_req in fos_min_by_mode.items():
        fos = compute_fos(cand, mode)
        if not math.isfinite(fos) or fos < fos_req:
            errs.append(f"{mode}: FOS={fos!r} < {fos_req} or non-finite")
    dcr = compute_max_dcr(cand)
    if not math.isfinite(dcr) or dcr > dcr_max:
        errs.append(f"DCR={dcr!r} > {dcr_max} or non-finite")
    return errs

def optimize_catalog_safely(candidates, objective_fn, *, fos_min_by_mode, bounds):
    feasible = []
    for cand in candidates:
        if not hard_safety_violations(cand, fos_min_by_mode=fos_min_by_mode, bounds=bounds):
            obj = objective_fn(cand)
            if isinstance(obj, (int, float)) and not isinstance(obj, bool) and math.isfinite(float(obj)):
                feasible.append((float(obj), cand))
    if not feasible:
        raise ValueError("No feasible finite candidate satisfied all hard safety constraints!")
    best_obj, best_cand = min(feasible, key=lambda t: t[0])
    # After serializing/rounding best_cand to disk, RE-READ serialized values and re-run ALL gates!
    final_errs = hard_safety_violations(best_cand, fos_min_by_mode=fos_min_by_mode, bounds=bounds)
    if final_errs:
        raise ValueError(f"SAFETY GATE FAILED: {final_errs}")
    return best_cand, best_obj
```
- **Discrete optimization tip:** Exhaustive evaluation over a finite feasible catalog guarantees the optimum within that set; for branch-and-bound, verify valid lower bounds and optimality gap explicitly.
- **Continuous optimization tip:** Use `scipy.optimize.minimize` (SLSQP/COBYLA) from multiple feasible starting points or `scipy.optimize.differential_evolution(...)` (standalone function, NOT a `minimize` method!), check `res.success` AND `all(math.isfinite(v) for v in res.x)` AND `math.isfinite(res.fun)`, round to constructible increments, serialize deliverables, and **re-read the serialized values from disk** to re-run ALL applicable gates (marking `G = 1` only after that post-serialization pass!).
