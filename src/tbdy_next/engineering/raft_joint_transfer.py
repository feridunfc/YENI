"""Qualify Fig. 8.3 moment transfer at the physical column-to-mat joint."""
from hashlib import sha256
from math import fsum, isclose
import re
from struct import iter_unpack, pack, unpack_from
import zlib

from ..column_engine.native_archive import finite
from .analysis_archive import _archive_bytes


def _original_file(packet, manifest, suffix, limit):
    compressed = _archive_bytes(packet["files"][suffix], limit+1_000_000)
    reader = zlib.decompressobj()
    raw = reader.decompress(compressed,limit+1)
    expected, = [v for k,v in manifest.items() if k.endswith("."+suffix)]
    if len(raw)>limit or not reader.eof or reader.unused_data or sha256(raw).hexdigest()!=expected:
        raise ValueError("Original solver file identity or length differs for "+suffix)
    return raw


def original_joint_dofs(packet, manifest):
    schema = _original_file(packet,manifest,"Y_",128_000_000)
    names = {}
    for match in re.finditer(re.escape(pack("<i",11001)),schema):
        at = match.start()
        if at+24 > len(schema):
            continue
        _,_,i,j,ordinal,length = unpack_from("<6i",schema,at)
        end = at+24+2*length
        if i!=1 or j!=1 or ordinal<1 or not 0<length<256 or schema[end:end+5]!=b"\x01\x03\0\0\0":
            continue
        name = schema[at+24:end].decode("utf-16le")
        if name in names:
            raise ValueError("Duplicate native solver point name")
        names[name] = (ordinal,unpack_from("<3d",schema,end+5))
    out = _original_file(packet,manifest,"OUT",16_000_000).decode("latin1")
    _, marker, tail = out.partition("D I S P L A C E M E N T   D E G R E E S   O F   F R E E D O M")
    if not marker:
        return None
    table = tail.split("  CONSTRAINTS ")[0]
    ranges = {}
    for line in table.splitlines():
        ids = line[:20].split()
        if len(ids) not in (1,3) or (len(ids)==3 and ids[1]!="TO") or len(line)<44:
            continue
        if ids[0] in names and ids[-1] in names:
            ranges.setdefault((ids[0],ids[-1]),[]).append([line[i] for i in (23,27,31,35,39,43)])
    constrained = {d for pair in iter_unpack("<2i",_original_file(packet,manifest,"K_E",16_000_000)) for d in pair}
    raw = _original_file(packet,manifest,"K_G",32_000_000)
    offset = 0
    while offset<len(raw):
        slave,count = unpack_from("<2i",raw,offset)
        offset += 8
        if count<=0 or offset+12*count>len(raw):
            raise ValueError("Invalid native constraint equation")
        constrained.add(slave)
        for master,weight in iter_unpack("<id",raw[offset:offset+12*count]):
            if weight:
                constrained.add(master)
        offset += 12*count
    return names,ranges,constrained


def transfer_basis(node, xyz, observed, native, joint):
    """Return a named missing input unless all other rotational action paths vanish."""
    if not observed or not native:
        return "Aynı adıma ait düğüm dönmeleri ve yay uç momentleri"
    names,ranges,constrained = native
    ids=observed.get("range") or []
    if len(ids)!=2:
        return "Özgün çözümde düğüm kimliği ve serbestlikleri"
    first,last = ids
    flags = ranges.get((first,last),[])
    if node not in names or first not in names or last not in names:
        return "Özgün çözümde düğüm kimliği ve serbestlikleri"
    ordinal, coords = names[node]
    if (not names[first][0]<=ordinal<=names[last][0] or any(abs(a-b)>.0001 for a,b in zip(coords,xyz))
            or len(flags)!=1 or flags[0][3:5]!=["A","A"]
            or any(10*ordinal+i in constrained for i in (4,5))):
        return "Kısıtlı dönmelere ait işaretli momentler ve plak moment toplamı"
    if set(observed.get("cases") or {})!=set(joint["cases"]):
        return "Aynı dayanım adımının tüm bileşen yük vakaları"
    for case,actions in observed["cases"].items():
        ends = actions.get("spring_ends") or {}
        vectors = [actions.get(k) for k in ("joint","point_spring","restraint")]+list(ends.values())
        if not ends or any(not v or len(v)!=6 for v in vectors):
            return "Düğüm, mesnet ve yay uçlarının altı işaretli bileşeni"
        if any(any(abs(finite(v[i],"joint moment"))>1e-8 for i in (3,4)) for v in vectors):
            return "Kolon dışındaki düğüm ve yay momentlerinin plağa aktarımı"
        if not isclose(-fsum(finite(v[2],"spring end") for v in ends.values()),joint["cases"][case][1],
                       rel_tol=1e-9,abs_tol=1e-8):
            return "Düğümdeki bütün zemin yayı uçları"
    return None


def check_v33_column_joint_reaction_equilibrium(
    column_forces,
    joint_reactions,
    *,
    abs_tol_kn: float = 1.0,
    rel_tol: float = 0.01,
) -> dict:
    """Combination-name-blind V33 column axial N vs direct JointReact FZ equilibrium check."""
    from collections.abc import Mapping, Sequence
    from math import isfinite

    def _to_finite(value):
        if isinstance(value, bool) or value is None:
            return None
        try:
            num = float(value)
        except (TypeError, ValueError):
            return None
        return num if isfinite(num) else None

    jr_map: dict[tuple[str, str], float] = {}
    if isinstance(joint_reactions, Mapping):
        for key, raw_val in joint_reactions.items():
            if isinstance(key, tuple) and len(key) == 2:
                val = _to_finite(raw_val)
                if val is not None:
                    jr_map[(str(key[0]).strip(), str(key[1]).strip())] = val
    elif isinstance(joint_reactions, Sequence) and not isinstance(joint_reactions, (str, bytes)):
        for entry in joint_reactions:
            if not isinstance(entry, Mapping):
                continue
            node = str(entry.get("node") or "").strip()
            case = str(entry.get("case") or "").strip()
            raw_fz = entry.get("fz_kn") if "fz_kn" in entry else entry.get("FZ")
            val = _to_finite(raw_fz)
            if node and case and val is not None:
                jr_map[(node, case)] = val

    col_rows = list(column_forces or ())
    if not col_rows:
        return {
            "schema": "tbdy.next.v33-joint-reaction-equilibrium.v1",
            "status": "HOLD_NO_COLUMN_SUPPORTS",
            "abs_tol_kn": float(abs_tol_kn),
            "rel_tol": float(rel_tol),
            "expected": 0,
            "evaluated": 0,
            "verified": 0,
            "discrepancy_count": 0,
            "held": 0,
            "max_abs_diff_kn": None,
            "rows": [],
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        }

    out_rows = []
    evaluated = 0
    verified = 0
    discrepancy_count = 0
    held = 0
    max_abs_diff = None
    for item in col_rows:
        cid = str(item.get("column_id") or "").strip()
        node = str(item.get("node") or "").strip()
        case = str(item.get("case") or "").strip()
        n_comp = _to_finite(item.get("n_compression_kn"))
        if n_comp is None or not node or not case:
            held += 1
            out_rows.append({
                "column_id": cid,
                "node": node,
                "case": case,
                "n_compression_kn": n_comp,
                "joint_react_fz_kn": None,
                "diff_kn": None,
                "rel_diff": None,
                "status": "HOLD",
                "reason": "HOLD_INVALID_COLUMN_FORCE_ROW",
            })
            continue
        fz_kn = jr_map.get((node, case))
        if fz_kn is None:
            held += 1
            out_rows.append({
                "column_id": cid,
                "node": node,
                "case": case,
                "n_compression_kn": n_comp,
                "joint_react_fz_kn": None,
                "diff_kn": None,
                "rel_diff": None,
                "status": "HOLD",
                "reason": "HOLD_MISSING_DIRECT_JOINTREACT_ROW",
            })
            continue
        diff_kn = abs(fz_kn - n_comp)
        tol_kn = max(float(abs_tol_kn), float(rel_tol) * abs(n_comp))
        rel_diff = diff_kn / max(abs(n_comp), 1e-9)
        max_abs_diff = diff_kn if max_abs_diff is None else max(max_abs_diff, diff_kn)
        evaluated += 1
        if diff_kn <= tol_kn:
            verified += 1
            row_status = "EQUILIBRIUM_VERIFIED"
            row_reason = None
        else:
            discrepancy_count += 1
            row_status = "DISCREPANCY_DETECTED"
            row_reason = "COLUMN_N_JOINTREACT_FZ_MISMATCH"
        out_rows.append({
            "column_id": cid,
            "node": node,
            "case": case,
            "n_compression_kn": n_comp,
            "joint_react_fz_kn": fz_kn,
            "diff_kn": diff_kn,
            "rel_diff": rel_diff,
            "status": row_status,
            "reason": row_reason,
        })

    if discrepancy_count > 0:
        status = "DISCREPANCY_DETECTED"
    elif held > 0 or evaluated == 0:
        status = "HOLD_MISSING_DIRECT_JOINTREACT"
    else:
        status = "EQUILIBRIUM_VERIFIED"

    return {
        "schema": "tbdy.next.v33-joint-reaction-equilibrium.v1",
        "status": status,
        "abs_tol_kn": float(abs_tol_kn),
        "rel_tol": float(rel_tol),
        "expected": len(col_rows),
        "evaluated": evaluated,
        "verified": verified,
        "discrepancy_count": discrepancy_count,
        "held": held,
        "max_abs_diff_kn": max_abs_diff,
        "rows": out_rows,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }


def _restraint_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().casefold() in ("yes", "true", "1", "y")
    return False


def _table_rows(table_reads, key: str):
    from collections.abc import Mapping, Sequence

    if not isinstance(table_reads, Mapping):
        return []
    entry = table_reads.get(key)
    if isinstance(entry, Mapping):
        if entry.get("status") not in (None, "CAPTURED"):
            return []
        rows = entry.get("rows")
        return list(rows) if isinstance(rows, Sequence) and not isinstance(rows, (str, bytes)) else []
    if isinstance(entry, Sequence) and not isinstance(entry, (str, bytes)):
        return list(entry)
    return []


def extract_v33_direct_joint_reactions(
    table_reads,
    *,
    restrained_nodes: set[str] | None = None,
) -> dict:
    """Extract signed static Joint Reactions and UZ-restrained base nodes from ETABS tables.

    Filters out spectral Max/Min envelope rows so non-simultaneous envelopes are never
    mixed into static equilibrium checks. Zero hardcoded combination names.
    """
    from collections.abc import Mapping
    from math import isfinite

    restraint_rows = _table_rows(table_reads, "Joint Assignments - Restraints")
    uz_nodes: set[str] = {str(n).strip() for n in (restrained_nodes or ()) if str(n).strip()}
    for r in restraint_rows:
        if not isinstance(r, Mapping):
            continue
        raw_id = r.get("joint_id")
        if raw_id in (None, "", "None"):
            raw_id = r.get("UniqueName")
        if raw_id in (None, "", "None"):
            raw_id = r.get("Joint")
        if raw_id in (None, "", "None"):
            raw_id = r.get("Name")
        if raw_id in (None, "", "None"):
            continue
        jid = str(raw_id).strip()
        uz_val = r["uz"] if "uz" in r else r.get("UZ")
        if jid and _restraint_bool(uz_val):
            uz_nodes.add(jid)

    jr_rows = _table_rows(table_reads, "Joint Reactions")
    if not jr_rows:
        return {
            "captured": False,
            "status": "HOLD_MISSING_DIRECT_JOINTREACT",
            "reactions": {},
            "restrained_uz_nodes": sorted(uz_nodes),
            "restraint_table_captured": bool(restraint_rows),
            "skipped_envelope_rows": 0,
        }

    reactions: dict[tuple[str, str], float] = {}
    skipped_env = 0
    for r in jr_rows:
        if not isinstance(r, Mapping):
            continue
        step_type = str(r.get("StepType") or "").strip().casefold()
        if step_type in ("max", "min"):
            skipped_env += 1
            continue
        raw_node = r.get("UniqueName")
        if raw_node in (None, "", "None"):
            raw_node = r.get("Joint")
        if raw_node in (None, "", "None"):
            raw_node = r.get("Elm")
        raw_case = r.get("OutputCase")
        if raw_case in (None, "", "None"):
            raw_case = r.get("LoadCase")
        raw_fz = r.get("FZ")
        if raw_fz is None:
            raw_fz = r.get("fz_kn")
        if raw_node in (None, "", "None") or raw_case in (None, "", "None") or isinstance(raw_fz, bool) or raw_fz is None:
            continue
        try:
            fz_val = float(raw_fz)
        except (TypeError, ValueError):
            continue
        if not isfinite(fz_val):
            continue
        node = str(raw_node).strip()
        case = str(raw_case).strip()
        if node and case:
            reactions[(node, case)] = fz_val

    if not reactions:
        return {
            "captured": False,
            "status": "HOLD_MISSING_DIRECT_JOINTREACT",
            "reactions": {},
            "restrained_uz_nodes": sorted(uz_nodes),
            "restraint_table_captured": bool(restraint_rows),
            "skipped_envelope_rows": skipped_env,
        }

    return {
        "captured": True,
        "status": "CAPTURED",
        "reactions": reactions,
        "restrained_uz_nodes": sorted(uz_nodes),
        "restraint_table_captured": bool(restraint_rows),
        "skipped_envelope_rows": skipped_env,
    }


def evaluate_v33_from_tables(
    column_forces,
    table_reads,
    *,
    is_distributed_mat_spring_nodes: set[str] | None = None,
    abs_tol_kn: float = 1.0,
    rel_tol: float = 0.01,
) -> dict:
    """Evaluate V33 equilibrium from raw ETABS tables without false mat-spring failures.

    Distributed Winkler mat spring nodes (without rigid UZ restraint) carry only a
    tributary share of column axial force and are separated explicitly from direct
    vertically-restrained column bases. When 'Joint Reactions' is missing, every
    column remains HOLD so HOLD counts never decrease.
    """
    extracted = extract_v33_direct_joint_reactions(table_reads)
    col_rows = list(column_forces or ())
    if not extracted["captured"]:
        res = check_v33_column_joint_reaction_equilibrium(
            col_rows, {}, abs_tol_kn=abs_tol_kn, rel_tol=rel_tol
        )
        res["restraint_table_captured"] = extracted["restraint_table_captured"]
        res["distributed_mat_spring_count"] = 0
        res["skipped_envelope_rows"] = extracted["skipped_envelope_rows"]
        return res

    uz_nodes = set(extracted["restrained_uz_nodes"])
    spring_nodes = {str(n).strip() for n in (is_distributed_mat_spring_nodes or ()) if str(n).strip()}
    direct_cols = []
    distributed_cols = []
    for item in col_rows:
        node = str((item or {}).get("node") or "").strip()
        if node in spring_nodes and node not in uz_nodes:
            distributed_cols.append(item)
        else:
            direct_cols.append(item)

    if col_rows and not direct_cols:
        global_fz_by_case: dict[str, float] = {}
        for (_node, case), fz in extracted["reactions"].items():
            global_fz_by_case[case] = global_fz_by_case.get(case, 0.0) + fz
        return {
            "schema": "tbdy.next.v33-joint-reaction-equilibrium.v1",
            "status": "NOT_APPLICABLE_DISTRIBUTED_MAT_SPRINGS",
            "abs_tol_kn": float(abs_tol_kn),
            "rel_tol": float(rel_tol),
            "expected": len(col_rows),
            "evaluated": 0,
            "verified": 0,
            "discrepancy_count": 0,
            "held": 0,
            "max_abs_diff_kn": None,
            "distributed_mat_spring_count": len(distributed_cols),
            "restraint_table_captured": extracted["restraint_table_captured"],
            "skipped_envelope_rows": extracted["skipped_envelope_rows"],
            "global_joint_react_fz_by_case": global_fz_by_case,
            "rows": [],
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        }

    res = check_v33_column_joint_reaction_equilibrium(
        direct_cols,
        extracted["reactions"],
        abs_tol_kn=abs_tol_kn,
        rel_tol=rel_tol,
    )
    res["restraint_table_captured"] = extracted["restraint_table_captured"]
    res["distributed_mat_spring_count"] = len(distributed_cols)
    res["skipped_envelope_rows"] = extracted["skipped_envelope_rows"]
    return res
