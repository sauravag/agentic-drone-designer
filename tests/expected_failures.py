"""Known red tests marked as expected failures (user decision 2026-12-30, "Close now"): each names the after-merge item
that cures it. `conftest.pytest_collection_modifyitems` marks them `xfail(strict=True)`, so a fix (an unexpected pass) is
noticed. Stale pins are re-pinned, not listed here."""

from typing import Final

WHEELED_KIT: Final[str] = ("after-merge: the wheeled test kit is replaced by the hand-launched kit (Group 1 has no landing "
                           "gear since 2026-12-30; the wheeled g1 is a test fixture whose nose and tail moved in 17d)")
WHEELED_FLIGHT_FIXTURE: Final[str] = ("after-merge: the flight-control tests move from the wheeled g1 fixture (nose-wheel "
                                      "steering of 17d) to the hand-launched Group 1 reference")
CRUTCH_TIE: Final[str] = ("after-merge: crutch openings that touch (the 0.01 mm tie between component openings on C-1; "
                          "progress.md AFTER-MERGE LIST (crutch) item 1)")
CLOSURE_TIME: Final[str] = ("after-merge: closure time (the 77 s closure budget no longer covers the kit-eligible "
                            "search; three levers are cut at load 8)")
# The test pins BASE_CD0 = 0.0209 (G1 sized with no correction, Task 11c); plain g1 now sizes to CD0 0.02816; the
# corrected run states sizing's build-up as 0.0256, below the uncorrected figure (red since the baseline df08a5e0)
DRAG_BUILDUP: Final[str] = ("after-merge: trace why the drag build-up after the VSPAERO correction (0.0256) is below the "
                            "uncorrected CD0 (0.02816)")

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
}
