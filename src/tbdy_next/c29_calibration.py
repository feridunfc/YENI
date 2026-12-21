"""Single declaration site for the original-building C29 reference calibration (AUD-04).

The C29 stack study is a frozen *reference fixture* of the original building
(analogous to the kompakt_b regression fixture), NOT a generic model profile.
Its project identities and archive seals are declared here once so the kernels
(``engineering/c29_joint_detail.py`` and ``engineering/g2_contract.py``) read a
declared calibration instead of compiling project literals inline. A foreign
model that does not match this stack correctly yields NOT_APPLICABLE rather
than a wrong scope; moving the declaration here changes no computed value and
no sealed digest. Generic Mode B case/pattern roles live in ``case_roles.py``;
this module is the separate, explicitly project-bound reference calibration.
"""
from __future__ import annotations

# --- Original-building C29 column stack, joints and connected-beam identities ---
C29_STACK_IDS = ("225", "142", "64")
C29_COLUMN_BAY = "C29"
C29_FOUNDATION_MEMBER = "225"
# (member_id, story) top-to-bottom stack roster.
C29_MEMBER_STORIES = (("225", "+0.00"), ("142", "+4.50"), ("64", "+9.00"))
C29_EXPECTED_FACE_JOINTS = {"225": ["934", "40"], "142": ["40", "6"], "64": ["6", "25"]}
C29_MAT_BASE_JOINT_ID = "934"
C29_MAT_BASE_ELEVATION_M = -5.15
# (joint, story, z_m, column, x_w, x_e, y_s, y_n, is_roof); beam ends are (id, side).
C29_JOINT_SPECS = (
    ("40", "+0.00", 0.0, "225", ("788", "J"), ("789", "I"), ("778", "J"), ("791", "I"), False),
    ("6", "+4.50", 4.5, "142", ("541", "J"), ("542", "I"), ("533", "J"), ("545", "I"), False),
    ("25", "+9.00", 9.0, "64", ("361", "J"), ("362", "I"), ("354", "J"), ("364", "I"), True),
)

# --- Constructible hoop / crosstie station offsets (mm) for the reference cage ---
HOOP_Z_OFFSETS_MM = (-322.0, -238.0, -152.0, -76.0, 0.0, 76.0, 152.0, 238.0, 322.0)
DETAILED_HOOP_Z_OFFSETS_MM = (-320.0, -230.0, -140.0, -70.0, 0.0, 70.0, 140.0, 230.0, 320.0)
DETAILED_CROSSTIE_OFFSETS_MM = (-11.0, 11.0)

# --- Independent eight-element C29 section study + original-building seals ---
C29_REFERENCE_DIGEST = "9ad3e6faa6cc6facb3aa5a6cc757e9e35b1b0704375ba2b806cb3e340a2c8bb1"
C29_INDEPENDENT_RECEIPT_SHA256 = "3e5cd9361b889400502be143931eecb8fe56d1bef50e4c9be27aca8ad9280e3a"
C29_INDEPENDENT_MODEL_SHA256 = "685f5f45e7448c8c471a2c041c65c681447cc02175846bbf82ae172139a8c283"
C29_ORIGINAL_EDB_SHA256 = "0ce0e970988def9776f9d4804b8897f6e08d6ac3e4937aa72ebec941314cfb15"
C29_GRAVITY_ORDER_PAIR_DIGEST = "c71ec940b1cb367a2aa799a556f5d1c9807de41e8474cf2f25044da2d3d5efeb"
C29_ORIGINAL_REFERENCE_RESULTS_SHA256 = "998c1098a8fdaab11a4789c30564dc8ab31dac949a59294377769b1d317d5565"
C29_CALIBRATION_KEYS = (
    "stiffness_and_euler", "magnified_selected_pmm",
    "spectral_envelope_pmm_scenario", "combination_scenarios",
)
C29_CALIBRATION_MEMBERS = ("142", "225")
C29_CALIBRATION_EXPECTED = {
    "142": "97c070f420c0c76ec23e4b3c844da89953a94acd3a1178201941b65fd0d7311f",
    "225": "c0d01a5b8e0f6c2bf77ec1a3f90697e5fa0600365f8cc42d989b68af4782b7c3",
}