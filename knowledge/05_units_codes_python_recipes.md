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

Always run `inspect_xlsx_live(path)` to check formulas, caches, errors, hardcoded totals and live propagation. Before replacing a recalculated workbook, compare both formula inventories, check cached values and errors, then stage beside the destination for atomic replacement.

```python
import os, re, shutil, subprocess, tempfile
from pathlib import Path
import openpyxl
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

EXCEL_ERRS = {"#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!", "#SPILL!", "#CALC!"}

def _is_formula(cell) -> bool:
    v = cell.value
    return isinstance(v, (ArrayFormula, DataTableFormula)) or cell.data_type == "f" or (
        isinstance(v, str) and v.startswith("=") and cell.data_type != "s"
    )

def _formula_sig(cell) -> tuple:
    """Fold case outside Excel string literals and preserve formula metadata."""
    v = cell.value
    if isinstance(v, ArrayFormula):
        sig, text = ("array", v.ref), v.text or ""
    elif isinstance(v, DataTableFormula):
        return ("dt", v.ref, v.r1, v.r2, v.dt2D)
    else:
        sig, text = ("std",), str(v)
    parts = re.split(r'("(?:[^"]|"")*")', text)
    return (*sig, "".join(w if i % 2 else w.upper() for i, w in enumerate(parts)))

def recalc_xlsx_inplace(xlsx_path: str) -> None:
    """Recalculate in an isolated LibreOffice profile and replace after verification."""
    lo = shutil.which("libreoffice") or shutil.which("soffice")
    if not lo:
        raise RuntimeError("LibreOffice is required for recalculation")
    p = Path(xlsx_path).resolve()
    wb_orig = openpyxl.load_workbook(p, data_only=False)
    orig_formulas = {
        (s, c.coordinate): _formula_sig(c)
        for s in wb_orig.sheetnames if hasattr(wb_orig[s], "iter_rows")
        for row in wb_orig[s].iter_rows() for c in row if _is_formula(c)
    }
    wb_orig.close()
    with tempfile.TemporaryDirectory(prefix="lo_recalc_") as tmp:
        prof, out = (Path(tmp) / "prof").resolve(), Path(tmp) / "out"
        out.mkdir()
        subprocess.run(
            [lo, "--headless", "--norestore", "--nolockcheck",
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
            new_formulas = {
                (s, c.coordinate): _formula_sig(c)
                for s in wb_f.sheetnames if hasattr(wb_f[s], "iter_rows")
                for row in wb_f[s].iter_rows() for c in row if _is_formula(c)
            }
            if new_formulas != orig_formulas:
                raise RuntimeError("Formula inventory changed during LibreOffice recalc")
            for (s, coord) in orig_formulas:
                cell = wb_v[s][coord]
                if cell.value is None and cell.data_type != "str":
                    raise RuntimeError(f"Empty formula cache at {s}!{coord}")
            for s in wb_v.sheetnames:
                if not hasattr(wb_v[s], "iter_rows"): continue
                for row in wb_v[s].iter_rows():
                    for cv in row:
                        if cv.data_type == "e" or (
                            isinstance(cv.value, str) and (cv.value.strip() in EXCEL_ERRS or cv.value.startswith("Err:"))
                        ):
                            raise RuntimeError(f"Excel error at {s}!{cv.coordinate}: {cv.value!r}")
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

**Use `inspect_ifc_3d(ifc_path=...)` for release.** It hashes the IFC and checks schema, units, profiles, mesh coverage, clashes and MEP clearances. Non-MEP building face contacts and shallow verified port/opening interfaces are reported separately. Supported contacts (`supported_contacts_count`) include equipment or furniture resting on supports and equipment mounted on walls, columns or curtain walls. Deep interface penetrations and unintended contacts fail. Review bounding-box overlap candidates. `overlap_depth_mm` estimates depth. `clash_metric_mm` is the BVH measure (pierced length for `pierce`). `not_applicable` is valid for clearance checks outside scope. `schema_only` leaves EXPRESS unverified. Set `require_express=True` when EXPRESS validation is required.

```python
def evaluate_ifc_audit_report(rep: dict, *, require_express=False) -> tuple[str, list[str]]:
    if not isinstance(rep, dict):
        return "UNVERIFIED", ["invalid IFC report"]
    validation = rep.get("validation_status", "")
    schema_only = str(validation).startswith("schema_only:")
    if (
        rep.get("geometry_status") != "complete"
        or any(
            rep.get(k) is not True and rep.get(k) != "not_applicable"
            for k in ("datum_complete", "headroom_complete")
        )
        or rep.get("status") not in ("ok", "issues_found")
        or not (schema_only or validation in ("ok", "errors"))
    ):
        return "UNVERIFIED", [f"incomplete IFC verification: {rep.get('status')}, {validation}"]
    issues = []
    if validation == "errors":
        issues.append("schema or EXPRESS errors")
    if not rep.get("has_length_unit_declaration"):
        issues.append("missing LENGTHUNIT declaration")
    for k in (
        "schema_error_count", "express_validation_error_count", "bad_2d_profile_count",
        "unchecked_profile_curve_count", "bvh_penetration_clash_count",
        "bvh_penetration_on_interfaces_count", "bvh_touching_collision_count",
        "stacked_headroom_violation_count", "clear_height_band_count",
        "upper_boundary_violation_count", "underfloor_plenum_violation_count",
        "sprinkler_zone_violation_count", "ambiguous_fire_terminals_count",
    ):
        val = rep.get(k)
        if val is None:
            return "UNVERIFIED", [f"missing metric {k}"]
        if val != 0:
            issues.append(f"{k}={val}")
    if rep.get("status") != "ok" and not issues:
        issues.append(f"unexpected non-ok status={rep.get('status')}")
    if not issues and schema_only and require_express:
        return "UNVERIFIED", [validation]
    return ("PASS" if not issues else "FAIL"), issues
```

---

## 5. DXF (`ezdxf`) Geometry, Layout & Block Audit

```python
import ezdxf
from collections import Counter

def audit_dxf(dxf_path: str) -> dict:
    with open(dxf_path, "rb") as fh:
        hdr = fh.read(32)
    enc_fmt = "binary" if hdr.startswith(b"AutoCAD Binary DXF") else "ascii"
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()
    by_type = Counter(e.dxftype() for e in msp)
    by_layer = Counter(e.dxf.layer for e in msp)
    inserts = [(e.dxf.name, round(e.dxf.xscale, 4), round(e.dxf.yscale, 4)) for e in msp if e.dxftype() == "INSERT"]
    return {"encoding_format": enc_fmt, "dxf_version": doc.dxfversion, "insunits": doc.header.get("$INSUNITS"),
            "layouts": [l.name for l in doc.layouts], "entity_counts": dict(by_type),
            "layer_counts": dict(by_layer), "block_inserts_sample": inserts[:20]}
```

---

## 6. Finite, Hard-Safety-Gated Optimization Pattern (`scipy` & Discrete Catalog Sweep)

Reject nonfinite/out-of-domain candidates. Supply FOS thresholds per mode and load combination: use the project basis, then governing standards, then documented conservative practice. For a practice threshold, label the basis `ASSUMED` and show sensitivity. If none is defensible, hold `OPEN`. Use explicit checks that Python optimization cannot disable.

```python
import json, math, os, tempfile
from decimal import Decimal
from pathlib import Path

def _walk_finite(obj, path: str, errs: list[str]) -> None:
    if isinstance(obj, bool): return
    if isinstance(obj, Decimal):
        if not obj.is_finite(): errs.append(f"non-finite Decimal at {path}={obj!r}")
    elif isinstance(obj, (int, float)):
        if not math.isfinite(float(obj)): errs.append(f"non-finite number at {path}={obj!r}")
    elif isinstance(obj, dict):
        for k, v in obj.items(): _walk_finite(v, f"{path}.{k}", errs)
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj): _walk_finite(v, f"{path}[{i}]", errs)

def validate_candidate_vars(cand: dict, bounds: dict[str, tuple[float, float]]) -> list[str]:
    """Recursively validate finiteness (incl. Decimal/nested) and domain bounds on EVERY variable."""
    errs: list[str] = []
    _walk_finite(cand, "cand", errs)
    for name, (lo, hi) in bounds.items():
        v = cand.get(name)
        if isinstance(v, bool) or not isinstance(v, (int, float, Decimal)):
            errs.append(f"missing/invalid required var {name}={v!r}")
        elif not math.isfinite(float(v)) or not (lo <= float(v) <= hi):
            errs.append(f"{name}={v} outside finite [{lo}, {hi}]")
    return errs

def _to_dec(v) -> Decimal | None:
    if isinstance(v, bool) or not isinstance(v, (int, float, Decimal)): return None
    d = v if isinstance(v, Decimal) else Decimal(str(v))
    return d if d.is_finite() else None

def hard_safety_violations(
    cand: dict,
    *,
    fos_min_by_mode: dict[str, Decimal | float],
    required_modes: set[str],
    bounds: dict[str, tuple[float, float]],
    dcr_max: Decimal = Decimal("1.0"),
) -> list[str]:
    """Return violated hard constraints using exact Decimal boundary comparisons (empty == G = 1)."""
    errs = validate_candidate_vars(cand, bounds)
    if errs: return errs
    missing_modes = sorted(required_modes - set(fos_min_by_mode.keys()))
    if not required_modes or missing_modes:
        return [f"UNVERIFIED: missing supplied FOS criteria (governing or documented ASSUMED) for {missing_modes or 'all modes'}"]
    for mode in sorted(required_modes):
        req_d = _to_dec(fos_min_by_mode[mode])
        if req_d is None or req_d <= 0:
            return [f"UNVERIFIED: invalid FOS threshold for {mode}: {fos_min_by_mode[mode]!r}"]
        fos_d = _to_dec(compute_fos(cand, mode))
        if fos_d is None or fos_d < req_d:
            errs.append(f"{mode}: FOS={fos_d!r} < {req_d} or non-finite")
    dcr_d = _to_dec(compute_max_dcr(cand))
    if dcr_d is None or dcr_d > dcr_max:
        errs.append(f"DCR={dcr_d!r} > {dcr_max} or non-finite")
    return errs

def _encode_exact_json(value) -> str:
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("JSON numbers must be finite")
        return str(value)
    if isinstance(value, dict):
        if any(not isinstance(k, str) for k in value):
            raise TypeError("JSON object keys must be strings")
        return "{" + ",".join(json.dumps(k) + ":" + _encode_exact_json(v)
                              for k, v in value.items()) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_encode_exact_json(v) for v in value) + "]"
    return json.dumps(value, allow_nan=False)

def optimize_and_verify_serialized(candidates, objective_fn, out_json: Path, *, fos_min_by_mode, required_modes, bounds):
    feasible = []
    for cand in candidates:
        if not hard_safety_violations(cand, fos_min_by_mode=fos_min_by_mode, required_modes=required_modes, bounds=bounds):
            obj_d = _to_dec(objective_fn(cand))
            if obj_d is not None:
                feasible.append((obj_d, cand))
    if not feasible:
        raise ValueError("No feasible finite candidate satisfied all hard safety constraints!")
    best_obj, best_cand = min(feasible, key=lambda t: t[0])
    fd, tmp_name = tempfile.mkstemp(dir=str(out_json.parent), prefix=f".{out_json.stem}_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(_encode_exact_json(best_cand))
        reloaded = json.loads(Path(tmp_name).read_text(encoding="utf-8"), parse_float=Decimal, parse_int=Decimal)
        final_errs = hard_safety_violations(reloaded, fos_min_by_mode=fos_min_by_mode, required_modes=required_modes, bounds=bounds)
        if final_errs:
            raise ValueError(f"POST-SERIALIZATION SAFETY GATE FAILED: {final_errs}")
        os.replace(tmp_name, out_json)
    except Exception:
        if os.path.exists(tmp_name): os.unlink(tmp_name)
        raise
    return reloaded, best_obj
```
- **Discrete optimization tip:** Exhaustive evaluation over a finite feasible catalog guarantees the optimum within that set; for branch-and-bound, verify valid lower bounds and optimality gap explicitly.
- **Continuous optimization tip:** Use `scipy.optimize.minimize` (SLSQP/COBYLA) from multiple feasible starting points or `scipy.optimize.differential_evolution(...)` (standalone function, NOT a `minimize` method!), check `res.success` AND `all(math.isfinite(v) for v in res.x)` AND `math.isfinite(res.fun)`, round to constructible increments, serialize deliverables, and **re-read the serialized values from disk** to re-run ALL applicable gates (marking `G = 1` only after that post-serialization pass!).
