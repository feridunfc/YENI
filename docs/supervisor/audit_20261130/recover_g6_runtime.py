"""Recover the exact Windows G6 producer from its public Git revision in a new directory."""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


PRODUCER = "e17c33a400a944063af144e1e1e4604cebd9b5e6"
METHOD = {
    "package_sha256": "e41905cad630569afe198c0efee33d172e9ec590c716ecb74c885fab79ee27b7",
    "configuration_sha256": "244536913d755dc77f372bd72f7a3f1f8ceb6d2f77837e3d73a98ab6d2c946a1",
    "file_count": 213, "configuration_file_count": 9,
    "python_implementation": "CPython", "python_version": "3.12.10",
}

# Most tracked Python and configuration files used CRLF in the recorded Windows
# checkout. These paths, relative to src/tbdy_next, used LF throughout.
LF_FILES = frozenset("""
b1_source_bridge.py
check_labels.py
column_engine/beam_capacity.py
config/design_combination_groups.json
config/second_order_kompakt_b_candidate.json
engineering/column_axial.py
engineering/column_gates.py
engineering/column_live_gates.py
engineering/column_mat_support.py
engineering/column_pmm.py
engineering/column_pmm_section.py
engineering/live_column.py
engineering/seismic_input_review.py
engineering/seismic_profile.py
member_groups.py
story_second_order_capture.py
verification/__init__.py
verification/frame_shear.py
verification/golden_gate.py
verification/references/column_oracle.py
verification/references/column_section_pilot.py
verification/references/test_b7_oracle_matrix.py
verification/references/test_v11_reference_regression.py
verification/report_oracles.py
wall_transition_capture.py
""".split())


def recorded_bytes(path, data):
    name = path.as_posix().removeprefix("src/tbdy_next/")
    is_config = name.startswith("config/") and path.suffix in (".json", ".yml", ".yaml")
    if path.suffix != ".py" and not is_config:
        return data
    lf = data.replace(b"\r\n", b"\n")
    if path.is_relative_to("src/tbdy_next") and name in LF_FILES:
        return lf
    mixed = {"column_engine/column_pmm_quality.py": (b"\r\n", 17, b"\n"),
             "engineering/gravity_wall_cut.py": (b"\n", 109, b"\r\n")}
    if name in mixed:
        normal, line, exception = mixed[name]
        parts = lf.split(b"\n")
        return b"".join(part + (exception if index == line else normal)
                        for index, part in enumerate(parts[:-1], 1)) + parts[-1]
    return lf.replace(b"\n", b"\r\n")


def recover(destination):
    if destination.exists():
        raise FileExistsError(destination)
    repository = Path(__file__).resolve().parents[3]
    archive = subprocess.check_output(["git", "archive", "--format=zip", PRODUCER, "--", "src/tbdy_next", "config"],
                                      cwd=repository)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        staged = Path(tmp) / "producer"
        with ZipFile(BytesIO(archive)) as files:
            if files.comment.decode() != PRODUCER:
                raise ValueError("Archive revision differs from the recorded G6 producer")
            for entry in files.infolist():
                if entry.is_dir():
                    continue
                name = PurePosixPath(entry.filename)
                in_source = name.is_relative_to("src/tbdy_next") or name.is_relative_to("config")
                if name.is_absolute() or ".." in name.parts or not in_source:
                    raise ValueError(f"Unexpected archive path {name}")
                target = staged.joinpath(*name.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(recorded_bytes(name, files.read(entry)))
        probe = ("import json, tbdy_next\n"
                "from tbdy_next.engineering.pipeline_snapshot import method_fingerprint\n"
                "print(json.dumps([tbdy_next.__file__, method_fingerprint()]))")
        result = subprocess.check_output([sys.executable, "-B", "-c", probe], cwd=staged,
                                         env={**os.environ, "PYTHONPATH": str(staged / "src")})
        module, method = json.loads(result)
        if Path(module).resolve().parent != staged / "src/tbdy_next" or method != METHOD:
            raise ValueError("Recovered runtime differs from the recorded G6 producer")
        staged.rename(destination)
    print(destination / "src")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New directory for the recovered producer")
    recover(parser.parse_args().destination.resolve())
