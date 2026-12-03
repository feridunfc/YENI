"""Read two solved static cases from the open ETABS model for workbench 2.3."""
import argparse
from hashlib import sha256
from pathlib import Path

from tbdy_next.etabs_source_gateway_windows import (
    SourceError, capture, model_file, read_json, save_new, seal, selected_combinations,
    set_combinations,
)
from tbdy_next.live_etabs import _with_etabs
from tbdy_next.wall_modal_capture import _native


def generation(model):
    return {key: sha256(model.with_suffix(ext).read_bytes()).hexdigest()
            for key, ext in (("edb_sha256", ".EDB"), ("export_sha256", ".$et"),
                             ("solver_log_sha256", ".LOG"))}


def capture_static(sap, model, expected, cases):
    if (Path(model_file(sap)).resolve() != model or not sap.GetModelIsLocked()
            or generation(model) != expected):
        raise SourceError("Open model, model lock or solved generation differs from the period record")
    n, names, flags = _native(sap.Analyze.GetCaseStatus(0, [], []), "GetCaseStatus")
    status = dict(zip(names, flags, strict=True))
    if len(status) != n or any(status.get(case) != 4 for case in cases):
        raise SourceError("Both named static cases must already be solved")
    db = sap.DatabaseTables
    original = selected_combinations(db)
    try:
        if original:
            set_combinations(db, ())
        if selected_combinations(db):
            raise SourceError("Could not isolate the static cases")
        receipt = capture(sap, action="capture", cases=cases, exact=("Base Reactions", "Story Forces"))
    finally:
        if original:
            set_combinations(db, original)
        if selected_combinations(db) != original:
            raise SourceError("ETABS combination display selection restoration failed")
    if (Path(model_file(sap)).resolve() != model or not sap.GetModelIsLocked()
            or generation(model) != expected):
        raise SourceError("Model or solution changed during the read")
    return seal({"generation": expected, "solved_cases": {name: status[name] for name in cases},
                 "combinations_restored": True, "capture": receipt})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--period-readback", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--pid", type=int)
    args = parser.parse_args()
    readback = read_json(args.period_readback)
    expected = {key: readback[key] for key in ("edb_sha256", "export_sha256", "solver_log_sha256")}
    rows = readback["rows"]
    cases = tuple(r["case"] for r in rows)
    if len(rows) != 2 or {r["direction"] for r in rows} != {"X", "Y"} or len(set(cases)) != 2:
        raise SourceError("One solved case per direction is required")
    result = _with_etabs(args.pid, lambda sap: capture_static(sap, args.model.resolve(), expected, cases))
    save_new(args.out, result)
    print(args.out, result["capture"]["status"], flush=True)


if __name__ == "__main__":
    main()
