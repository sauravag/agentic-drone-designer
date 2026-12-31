"""Known red tests marked as expected failures (user decision 2026-12-30, "Close now"): each names the after-merge item
that cures it. `conftest.pytest_collection_modifyitems` marks them `xfail(strict=True)`, so a fix (an unexpected pass) is
noticed; the few in NOT_STRICT flip with machine load and are marked without strict. Stale pins are re-pinned, not listed here."""

from pathlib import Path
from typing import Final, Iterable, Sequence

WHEELED_KIT: Final[str] = ("after-merge: the wheeled test kit is replaced by the hand-launched kit (Group 1 has no landing "
                           "gear since 2026-12-30; the wheeled g1 is a test fixture whose nose and tail moved in 17d)")
WHEELED_FLIGHT_FIXTURE: Final[str] = ("after-merge: the flight-control tests move from the wheeled g1 fixture (nose-wheel "
                                      "steering of 17d) to the hand-launched Group 1 reference")
CRUTCH_TIE: Final[str] = ("after-merge: crutch openings that touch (the 0.01 mm tie between component openings on C-1; "
                          "progress.md AFTER-MERGE LIST (crutch) item 1)")
CLOSURE_TIME: Final[str] = ("after-merge: closure time (the 77 s closure budget no longer covers the kit-eligible "
                            "search; flaky across load: 140 s alone at load 2.8-4.4, within budget once at load ~5)")
# The test pins BASE_CD0 = 0.0209 (G1 sized with no correction, Task 11c); plain g1 now sizes to CD0 0.02816; the
# corrected run states sizing's build-up as 0.0256, below the uncorrected figure (red since the baseline df08a5e0)
# test_blunt_nose's OpenVSP drag check: the builder's CD0 0.0287 (blunt) / 0.0275 (pointed) against the test's
# 0.02 + nose + camera = 0.0219 / 0.0213, about 6.6 counts more; first candidate after the merge: the landing
# gear's drag that the wheeled fixture's OpenVSP path books and the test's formula predates
DRAG_BUILDUP: Final[str] = ("after-merge: trace why the drag build-up after the VSPAERO correction (0.0256) is below the "
                            "uncorrected CD0 (0.02816)")
HAND_LAUNCHED_KIT: Final[str] = ("after-merge: the tests that build a kit for a hand-launched design move to the flat "
                                 "hand-launched kit (their fixtures size on a round pod, which gets no kit since Task 16)")

# The forced re-size adds 24 kg to the wheeled g1's CAD ledger; with a flat pod it lands past Group 1, so size_from_cad
# (closure.py ~715-721) re-closes the host's own inputs on a round pod: 3.161 kg, Group 1, no kit, the 24 kg lost.
# pipeline._rerun (~427-429) takes any re-sized design with `built is None` for the K-71 Group 2 cap, so the flag reads
# "the re-sized design is DoD Group 1 (MTOW 3.161 kg; Group 2 ends at 24.95 kg) ... so no kit" (ruling 2026-12-31: (b))
RERUN_FLAG: Final[str] = ("after-merge: a CAD re-size that turns round is reported as the Group 2 kit cap; say the "
                          "round-pod turn and report the design the ledger asked for")

EXPECTED_FAILURES: Final[dict[str, str]] = {
    "tests/test_boom_end.py::test_the_kit_is_ready_and_balances_with_room_to_spare[g1]": WHEELED_KIT,
    "tests/test_boom_end.py::test_the_tail_s_load_takes_pitch_yaw_twist_and_four_g_together[g1]": WHEELED_KIT,
    "tests/test_boom_end.py::test_the_plywood_by_hand": WHEELED_KIT,
    "tests/test_boom_end.py::test_a_boom_with_a_missing_or_loose_mount_is_refused[a crutch that ends ahead]": WHEELED_KIT,
    "tests/test_boom_end.py::test_a_kit_whose_boom_nobody_looked_at_is_not_ready": WHEELED_KIT,
    "tests/test_nose_leg.py::test_the_sheets_spring_is_for_the_packed_aircraft_and_the_booms_root[g1]": WHEELED_KIT,
    "tests/test_nose_leg.py::test_the_servo_holds_the_wheel_against_the_landing_drag[g1]": WHEELED_KIT,
    "tests/test_nose_leg.py::test_the_cooling_air_has_as_wide_a_way_out_as_in": WHEELED_KIT,
    "tests/test_nose_leg.py::test_a_seven_millimetre_wire_on_a_leg_too_short_for_its_crank_is_refused_in_words": WHEELED_KIT,
    "tests/test_nose_mount.py::test_it_balances_by_the_codes_own_neutral_point[g1-0.117]": WHEELED_KIT,
    "tests/test_nose_mount.py::test_what_stands_in_the_legs_way_is_named[nose_servo-by4-leg or its block stands in the steering servo]": WHEELED_KIT,
    "tests/test_nose_mount.py::test_the_wheel_is_steered_by_its_own_servo[g1]": WHEELED_KIT,
    "tests/test_nose_mount.py::test_the_sheet_says_how_the_nose_is_built_and_what_is_not_checked[g1]": WHEELED_KIT,
    "tests/test_tail_hold.py::test_spar_and_pin_go_through_both_walls_and_the_root_rib[g1-HR]": WHEELED_KIT,
    "tests/test_tail_hold.py::test_spar_and_pin_go_through_both_walls_and_the_root_rib[g1-HL]": WHEELED_KIT,
    "tests/test_tail_hold.py::test_the_leads_leave_the_boom_well_ahead_of_the_tail[g1-189-192]": WHEELED_KIT,
    "tests/test_tail_hold.py::test_without_room_ahead_of_the_tail_the_leads_come_out_at_the_boom_s_end": WHEELED_KIT,
    "tests/test_tail_hold.py::test_the_sheet_gives_the_holes_the_angle_and_the_load_test": WHEELED_KIT,
    "tests/test_tail_hold.py::test_the_last_load_test_twists_the_boom_as_hard_as_its_check[g1]": WHEELED_KIT,
    "tests/test_flight_control_surfaces.py::test_channels_from_surface_records_keep_tractor_values": WHEELED_FLIGHT_FIXTURE,
    "tests/test_flight_control_surfaces.py::test_fixed_wing_does_not_reserve_quad_servos": WHEELED_FLIGHT_FIXTURE,
    "tests/test_flight_control_surfaces.py::test_flight_model_gear_comes_from_the_launch_method_and_the_real_propeller": WHEELED_FLIGHT_FIXTURE,
    "tests/test_flight_control_surfaces.py::test_hand_launch_params_omit_runway_takeoff": WHEELED_FLIGHT_FIXTURE,
    "tests/test_flight_control_surfaces.py::test_gearless_aircraft_needs_no_steering_channel": WHEELED_FLIGHT_FIXTURE,
    "tests/test_flight_control_surfaces.py::test_vtail_panels_carry_their_own_measured_derivatives": WHEELED_FLIGHT_FIXTURE,
    "tests/test_flight_control_surfaces.py::test_vtail_damping_reads_the_effective_tail_areas": WHEELED_FLIGHT_FIXTURE,
    "tests/test_flight_control_surfaces.py::test_tractor_thrust_stays_at_the_nose": WHEELED_FLIGHT_FIXTURE,
    "tests/test_cost_wiring.py::test_g1_wire_metres_and_connectors": WHEELED_KIT,
    "tests/test_flat_packing.py::test_a_flat_reference_packs_without_collisions[g1_epp_hand]": CRUTCH_TIE,
    "tests/test_flat_packing.py::test_a_pointed_g1_balances_at_041_by_the_codes_own_neutral_point[0.39-0.044-False]": WHEELED_KIT,
    "tests/test_flat_packing.py::test_a_pointed_g1_balances_at_041_by_the_codes_own_neutral_point[0.41-0.11-True]": WHEELED_KIT,
    "tests/test_flat_packing.py::test_nothing_in_the_pod_shares_wood_with_the_kit[g1_epp_hand]": CRUTCH_TIE,
    "tests/test_flat_packing.py::test_the_battery_stands_ahead_of_or_behind_the_tubes_never_under[g1_epp_hand]": CRUTCH_TIE,
    "tests/test_flat_packing.py::test_the_avionics_pass_under_the_tubes": CRUTCH_TIE,
    "tests/test_flat_packing.py::test_the_hatch_is_over_the_packed_battery[g1_epp_hand]": CRUTCH_TIE,
    "tests/test_flat_packing.py::test_the_gps_mast_stands_on_the_flat_top_off_the_hatches[g1_epp_hand]": CRUTCH_TIE,
    "tests/test_flat_packing.py::test_inertia_is_positive_and_iyy_grows_with_a_longer_boom": WHEELED_KIT,
    "tests/test_flat_packing.py::test_a_hand_launched_camera_stays_flush_with_the_belly": CRUTCH_TIE,
    "tests/test_flat_packing.py::test_a_camera_inside_a_flat_pod_packs_and_is_held": WHEELED_KIT,
    "tests/test_control_servos.py::test_the_tail_s_servo_has_room_and_a_way_for_its_lead[g1]": WHEELED_KIT,
    "tests/test_control_servos.py::test_every_part_a_sheet_names_is_in_its_kit[packed g1-True]": WHEELED_KIT,
    "tests/test_wiring.py::test_build_sheet_electrical_section_with_kit": CRUTCH_TIE,
    "tests/test_pod_switch.py::test_sizing_and_the_kit_agree_on_battery_pod_joint_and_tube[g1]": WHEELED_KIT,
    "tests/test_pod_switch.py::test_a_design_whose_battery_sets_the_width_has_no_growth[g1]": WHEELED_KIT,
    "tests/test_upright_tail.py::test_the_spar_slants_with_the_quarter_chord_and_everything_stays_on_the_boom[g1]": WHEELED_KIT,
    "tests/test_flat_balance.py::test_the_battery_stands_as_far_aft_as_the_boom_lets_it_and_balances_inside_the_band[g1]": WHEELED_KIT,
    "tests/test_flat_balance.py::test_on_a_longer_pod_the_battery_has_room_both_ways_and_balances_at_the_target[g1]": WHEELED_KIT,
    "tests/test_flat_balance.py::test_the_sheet_says_where_the_aircraft_balances_and_how_to_check[g1]": WHEELED_KIT,
    "tests/test_explorer_budget.py::test_a_kit_eligible_failing_design_evaluates_every_lever_within_the_budget": CLOSURE_TIME,
    "tests/test_drag_correction_agent.py::test_the_warning_states_sizings_build_up_and_the_measured_correction": DRAG_BUILDUP,
    "tests/test_aero_cad_kit.py::test_artifact_kit_mass_is_the_packed_kit_mass": CRUTCH_TIE,
    "tests/test_aero_cad_kit.py::test_artifacts_carry_kit_paths": CRUTCH_TIE,
    "tests/test_aero_cad_kit.py::test_artifacts_carry_the_kit_structure_checks": CRUTCH_TIE,
    "tests/test_aero_cad_kit.py::test_as_built_mass_is_kit_plus_gear_plus_components[g1]": CRUTCH_TIE,
    "tests/test_aero_cad_kit.py::test_assembly_carries_the_kit_solids_not_shell_ribs": CRUTCH_TIE,
    "tests/test_aero_cad_kit.py::test_battery_never_overlaps_the_socket[g1]": CRUTCH_TIE,
    "tests/test_aero_cad_kit.py::test_formers_have_openings_for_the_placed_battery[g1]": CRUTCH_TIE,
    "tests/test_aero_cad_kit.py::test_kit_designs_pack_with_the_kit_and_a_positive_margin[g1]": CRUTCH_TIE,
    "tests/test_aero_cad_kit.py::test_kit_file_failure_does_not_fail_the_run[error0]": CRUTCH_TIE,
    "tests/test_aero_cad_kit.py::test_kit_file_failure_does_not_fail_the_run[error1]": CRUTCH_TIE,
    "tests/test_aero_cad_kit.py::test_kit_replaces_the_shell_mass[g1]": CRUTCH_TIE,
    "tests/test_aero_cad_kit.py::test_kit_solid_failure_keeps_the_assembly_without_structure": CRUTCH_TIE,
    "tests/test_aero_cad_kit.py::test_one_export_builds_the_kit_mass_items_and_solids_once": CRUTCH_TIE,
    "tests/test_aero_cad_pusher.py::test_packed_kit_notes_the_folding_prop_when_the_clearance_needs_one": CRUTCH_TIE,
    "tests/test_aero_cad.py::test_balancing_hits_static_margin_without_collisions[g1]": CRUTCH_TIE,
    "tests/test_belly_window.py::test_a_window_payload_kit_has_one_belly_window": WHEELED_KIT,
    "tests/test_belly_window.py::test_an_internal_payload_is_no_turret_strike": WHEELED_KIT,
    "tests/test_belly_window.py::test_cover_area_loses_the_window": WHEELED_KIT,
    "tests/test_belly_window.py::test_no_ply_part_or_stringer_blocks_the_view": WHEELED_KIT,
    "tests/test_belly_window.py::test_no_window_for_an_rf_payload": WHEELED_KIT,
    "tests/test_belly_window.py::test_only_the_stringers_under_the_window_are_split": WHEELED_KIT,
    "tests/test_belly_window.py::test_payload_tray_is_the_window_frame": WHEELED_KIT,
    "tests/test_belly_window.py::test_split_stringers_keep_their_line": WHEELED_KIT,
    "tests/test_belly_window.py::test_the_view_column_reaches_past_the_thickest_belly_pad": WHEELED_KIT,
    "tests/test_belly_window.py::test_window_note_is_on_the_build_sheet": WHEELED_KIT,
    "tests/test_cad_rerun.py::test_the_cad_artifacts_carry_the_ledger_and_pod": CRUTCH_TIE,
    "tests/test_cad_rerun.py::test_the_cad_ledger_books_the_final_mass_items": CRUTCH_TIE,
    "tests/test_fabrication_structure.py::test_g1_g2_still_build_kits_with_positive_margin[g1]": CRUTCH_TIE,
    "tests/test_foam_export.py::test_assembly_steps_cover_tail_roots_and_servo_only_with_ailerons": HAND_LAUNCHED_KIT,
    "tests/test_foam_export.py::test_build_sheet_foam_table_columns": HAND_LAUNCHED_KIT,
    "tests/test_foam_export.py::test_foam_parts_are_in_the_kit_solids_and_viewer_group": HAND_LAUNCHED_KIT,
    "tests/test_foam_export.py::test_one_step_file_per_foam_part": HAND_LAUNCHED_KIT,
    "tests/test_foam_export.py::test_profiles_have_the_leading_edge_at_x_zero": HAND_LAUNCHED_KIT,
    "tests/test_foam_export.py::test_rerun_removes_stale_foam_files": HAND_LAUNCHED_KIT,
    "tests/test_foam_export.py::test_root_and_tip_dxf_in_millimetres_with_channel_hinge_and_chord_line": HAND_LAUNCHED_KIT,
    "tests/test_boom_root.py::test_a_flat_pods_boom_is_the_25_mm_tube[g1]": WHEELED_KIT,
    "tests/test_aero_cad_pusher.py::test_packing_carries_the_real_gear_and_clearance": CRUTCH_TIE,
    "tests/test_upright_tail_docker.py::test_a_fin_thicker_than_its_boom_trims_too[0.44]": WHEELED_KIT,
    "tests/test_payload_containment_docker.py::test_built_skins_contain_the_internal_payload[g1-Multispectral 5-band camera]": WHEELED_KIT,
    "tests/test_cad_rerun_docker.py::test_a_rerun_that_loses_the_kit_keeps_the_first_cad": HAND_LAUNCHED_KIT,
    "tests/test_blunt_nose.py::test_the_openvsp_drag_adds_nose_and_camera_as_sizing_does[pod0]": DRAG_BUILDUP,
    "tests/test_blunt_nose.py::test_the_openvsp_drag_adds_nose_and_camera_as_sizing_does[pod1]": DRAG_BUILDUP,
    "tests/test_layouts.py::test_gear_is_one_description": WHEELED_FLIGHT_FIXTURE,
    "tests/test_layouts.py::test_flight_model_gear_uses_the_cad_propeller_station": WHEELED_FLIGHT_FIXTURE,
    "tests/test_layouts.py::test_flight_model_gear_uses_the_cad_tail_point": WHEELED_FLIGHT_FIXTURE,
    "tests/test_cost_references.py::test_g1_kits_price_their_airframe[g1_epp_hand]": HAND_LAUNCHED_KIT,
    "tests/test_nose_without_camera.py::test_g1_with_an_internal_window_payload_builds_a_kit_with_its_nose_checked": WHEELED_KIT,
    "tests/test_cad_rerun_docker.py::test_a_forced_resize_past_the_group_2_line_reports_the_resized_design_without_a_kit": RERUN_FLAG,
}

# Entries marked without strict: a test that flips with machine load, so its unexpected pass is not a failure
# (ruling 2026-12-31). Every other entry is strict.
NOT_STRICT: Final[frozenset[str]] = frozenset({
    "tests/test_explorer_budget.py::test_a_kit_eligible_failing_design_evaluates_every_lever_within_the_budget",
})


def is_whole_suite(args: Sequence[str], root: Path, keyword: str, markexpr: str) -> bool:
    """Whether a run collects the whole `tests/` folder: no file, test or filter named (`pytest`, `pytest tests`)."""
    tests = (root / "tests").resolve()
    named = [Path(a.split("::")[0]) for a in args]
    paths = [(n if n.is_absolute() else root / n).resolve() for n in named]
    return not keyword and not markexpr and all(p in (root.resolve(), tests) for p in paths)


def missing(collected: Iterable[str]) -> list[str]:
    """The listed ids no collected test has: a renamed or deleted test must not shed its mark unnoticed."""
    seen = set(collected)
    return sorted(nodeid for nodeid in EXPECTED_FAILURES if nodeid not in seen)
