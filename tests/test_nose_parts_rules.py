"""The blunt nose's parts by their own rules (Task 13p), on stand-in frames: what the nose's checks ask of the pod
(length, width), where the cheeks end, the sheets the cheeks, the firewall and the motor box are cut from, and the
cheeks' tabs beside the steering servo's shelf. The nose on a whole kit is `test_nose_mount.py`'s."""

import copy
import dataclasses

import pytest

pytest.importorskip("build123d")
from src.tools.aero_cad.nose_gear import SERVO_NAME  # noqa: E402
from src.tools.aero_cad.placed import PlacedComponent  # noqa: E402
from src.tools.fabrication import nose_checks, nose_mount  # noqa: E402
from src.tools.fabrication.tubes import StationRefusal  # noqa: E402
from tests.pod_fixtures import S  # noqa: E402


def test_a_short_lap_says_the_pod_length_at_which_the_wing_s_former_would_give_it() -> None:
    """Task 13p: g1 at 3.94 kg put its wing box's forward former 27 mm behind the crutch's start. That former stands with
    the wing at its share of the pod's length (`layout.wing_station`), so the pod's length plus what the lap lacks over
    that share gives the lap; the pod search grows the pod to it (`kit_pod._cured`)."""
    from types import SimpleNamespace
    pod = SimpleNamespace(length_m=0.6935)
    frame = SimpleNamespace(stations=(0.060, 0.2427, 0.2801), settings=S, crutch_x=(0.216, 0.5648), components=(),
                            mount=SimpleNamespace(x_min_m=0.2427),
                            layout=SimpleNamespace(wing_station=0.30, pod=pod),
                            inner_section=lambda _x: SimpleNamespace(half_width_m=0.05))
    with pytest.raises(StationRefusal, match="reach only 27 mm past the camera") as refused:
        nose_mount.nose_places(frame)
    assert refused.value.grows == "length"
    assert refused.value.needed_m == pytest.approx(0.6935 + (0.040 - (0.2427 - 0.216)) / 0.30, abs=1e-12)
    assert copy.copy(refused.value).needed_m == refused.value.needed_m  # a kept refusal is raised afresh as a copy


def test_the_cheeks_end_at_the_wing_box_s_foremost_sheet(monkeypatch: pytest.MonkeyPatch) -> None:
    """Task 13p: a wing box whose fore former has extra sheets on its front face (`Mount.former_sheets`) stands first at
    its foremost sheet, ahead of its station: cheeks drawn to the station ran through those sheets ("WM-R cannot get to
    its place: NC-R is in the way"). They end at the foremost sheet, and the lap is measured to it."""
    from types import SimpleNamespace
    frame = SimpleNamespace(stations=(0.060, 0.262, 0.300), settings=S, crutch_x=(0.216, 0.56), components=(),
                            mount=SimpleNamespace(x_min_m=0.259), bulkhead_t_m=0.003,
                            layout=SimpleNamespace(wing_station=0.30, pod=SimpleNamespace(length_m=0.75)),
                            inner_section=lambda _x: SimpleNamespace(half_width_m=0.05))
    assert nose_mount.nose_places(frame).former_m == 0.259


def test_the_cheeks_are_two_sheets_and_are_checked_as_one_plate_of_both(monkeypatch: pytest.MonkeyPatch) -> None:
    """Task 13p: g1's 3 mm cheeks buckled beside the camera 1.02 times their limit when the nose runs in. A sheet more:
    each cheek is two sheets glued face to face (`NC-R` outside, `NC-Rb` inside), the hangers on the inner one, and the
    checks take the cheek as 6 mm thick (eight times the buckling load of one sheet)."""
    from types import SimpleNamespace
    sheet = S.sheet_for(nose_mount.FAMILY).thickness_m
    assert nose_mount.CHEEK_SHEETS == 2
    frame = SimpleNamespace(stations=(0.060, 0.272), settings=S, crutch_x=(0.216, 0.56), components=(),
                            mount=SimpleNamespace(x_min_m=0.300), bulkhead_t_m=0.003,
                            layout=SimpleNamespace(wing_station=0.30, pod=SimpleNamespace(length_m=0.75)),
                            inner_section=lambda _x: SimpleNamespace(half_width_m=0.052), crutch_t_m=0.003)
    at = nose_mount.nose_places(frame)
    assert at.y_m == pytest.approx((0.052 - 2.0 * sheet, 0.052), abs=1e-12)
    outer, inner = (nose_mount._cheek(frame, at, 1, k) for k in range(2))
    assert (outer.label, inner.label) == ("NC-R", "NC-Rb")
    assert outer.location.position.Y == pytest.approx(0.052) and inner.location.position.Y == pytest.approx(0.052 - sheet)
    parts = {p.label: p for p in [outer, inner, nose_mount._cheek(frame, at, -1, 0), nose_mount._cheek(frame, at, -1, 1)]}
    t = nose_checks.cheek_thickness_m(parts, S)
    assert t == pytest.approx(2.0 * sheet)


def test_the_motor_s_box_has_sides_of_two_sheets() -> None:
    """Task 13p: g1 at 3.98 kg crushed the firewall under the edges of its motor box's 3 mm sides 1.002 times the limit
    when the nose runs in. A sheet more: each side is two sheets glued face to face (`MB-R` inside, `MB-Rb` outside),
    their tabs through the front plate and the firewall, and the checks take a side as 6 mm thick."""
    from types import SimpleNamespace
    sheet = S.sheet_for(nose_mount.FAMILY).thickness_m
    assert nose_mount.BOX_SIDE_SHEETS == 2 and nose_mount.BOX_DOUBLER_LABELS == ("MB-Rb", "MB-Lb")
    motor = PlacedComponent("cruise_motor", "cylinder", 0.15, (0.03, 0.035, 0.035), (0.02, 0.0, 0.0), False)
    frame = SimpleNamespace(settings=S, stations=(0.060,), bulkhead_t_m=0.003)
    parts = {p.label: p for p in nose_mount._motor_box(frame, motor)}
    assert set(parts) == {"MB-F", "MB-R", "MB-L", "MB-Rb", "MB-Lb"}
    # what stands beside the box moved out by the sheet: the shelf's inner edge and the speed controller
    from src.tools.aero_cad import nose_gear
    outer = nose_mount.BOX_INNER_Y_M + 2.0 * sheet
    assert nose_mount.SHELF_TABS_Y_M[0][0] - outer == pytest.approx(0.0005) and nose_gear.ESC_Y_M >= outer
    assert parts["MB-R"].location.position.Y == pytest.approx(nose_mount.BOX_INNER_Y_M + sheet)
    assert parts["MB-Rb"].location.position.Y == pytest.approx(nose_mount.BOX_INNER_Y_M + 2.0 * sheet)
    assert nose_checks.box_side_m(parts, S) == pytest.approx(2.0 * sheet)


def test_a_camera_too_wide_for_its_hangers_says_the_pod_width_it_needs() -> None:
    """Task 13p: told only "wider", the search bisected to a pod 0.25 mm wider, where the nose's lap refused first; the
    two refusals took turns until the search gave up. The hangers stand on the cheeks' inner faces, which move out with
    the pod's sides, so the width they need is the pod's own plus twice what they lack."""
    from types import SimpleNamespace
    sheet = S.sheet_for(nose_mount.FAMILY).thickness_m
    camera = PlacedComponent("payload", "box", 0.3, (0.085, 0.084, 0.05), (0.17, 0.0, 0.0), False)
    at = nose_mount.NosePlaces((0.06, 0.066), 0.272, 0.216, (0.045, 0.045 + sheet), camera)
    frame = SimpleNamespace(settings=S, layout=SimpleNamespace(pod=SimpleNamespace(width_m=0.1024)))
    with pytest.raises(StationRefusal, match="no room between the hangers") as refused:
        nose_mount._camera_mount(frame, at, camera)
    short = 0.042 + nose_mount.MIN_WEB_M - (0.045 - sheet)
    assert refused.value.grows == "width"
    assert refused.value.needed_m == pytest.approx(0.1024 + 2.0 * short, abs=1e-12)


def _g1_nose(box_front_m: float, has_cover_sheet: bool = False) -> tuple[object, nose_mount.NosePlaces]:
    """g1's nose at 3.79 kg as the kit cut it (Task 13p): a 104 mm pod, the cheeks' inner faces 47.5 mm out, the
    steering servo's shelf at z -13.5 mm, the first former, the wing box's, at 256 mm."""
    from types import SimpleNamespace
    servo = PlacedComponent(SERVO_NAME, "box", 0.009, (0.0122, 0.023, 0.027), (0.054, 0.038, -0.016), False)
    # rb-faults M5: the cheeks keep clear of the shelf's tab as cut (`shelf_tabs_y_m`), which reads the firewall's edge
    # (53.5 mm out, g1's) and whether a motor's box stands beside it (none here: no motor among the components)
    frame = SimpleNamespace(crutch_t_m=0.003, settings=S, components=(servo,), stations=(0.060,),
                            layout=SimpleNamespace(propeller=SimpleNamespace(is_pusher=False)),
                            inner_section=lambda _x: SimpleNamespace(half_width_m=0.0535),
                            mount=SimpleNamespace(x_min_m=box_front_m, has_cover_sheet=has_cover_sheet))
    return frame, nose_mount.NosePlaces((0.060, 0.066), 0.256, 0.216, (0.0475, 0.0505), None)


def test_the_cheeks_tabs_keep_clear_of_the_servo_shelf_s_tab() -> None:
    """Task 13p: on g1's 104 mm pod the shelf NV-1's outer tab (y 47 to 49.5 mm, z -13.5 to -10.5) went through the
    firewall into the right cheek's lower tab (z -27 to -13) by 0.5 mm: "NV-1 cannot get to its place: NC-R is in the
    way". The cheeks' tab beside it ends a web below the shelf's tab; on a pod wide enough the tabs stay as drawn."""
    from types import SimpleNamespace
    frame, at = _g1_nose(0.256)
    foot = -0.0135
    assert nose_mount._shelf_foot_m(frame.components[0]) == pytest.approx(foot, abs=1e-12)
    (low, high) = nose_mount.cheek_tabs_z_m(frame, at)
    assert low == pytest.approx((-0.027, foot - nose_mount.MIN_WEB_M), abs=1e-12) and high == (0.013, 0.027)
    wide = dataclasses.replace(at, y_m=(0.0545, 0.0575))  # the shelf's outer tab is cut to end at 51.5 mm (rb-faults)
    assert nose_mount.cheek_tabs_z_m(frame, wide) == nose_mount.CHEEK_TABS_Z_M
    no_servo = SimpleNamespace(**{**vars(frame), "components": ()})
    assert nose_mount.cheek_tabs_z_m(no_servo, at) == nose_mount.CHEEK_TABS_Z_M
    cheek = nose_mount._cheek(frame, at, 1)
    # the checks of the tabs read them off the cheek as cut
    spans = [z for span in nose_checks.tab_spans_m(cheek, at.firewall_m) for z in span]
    assert spans == pytest.approx([-0.027, foot - nose_mount.MIN_WEB_M, 0.013, 0.027], abs=1e-9)


def test_a_blunt_nose_has_a_firewall_of_three_sheets_checked_as_a_9_mm_board() -> None:
    """Task 13p: g1's firewall of two sheets bent 1.01 times its limit in the nose slapping down (the leg's block on its
    back face). A third sheet: the firewall is 9 mm of birch plywood of 9 plies, checked with table 3-2's figure for
    the 9 mm board of 7 plies, 45.6 MPa along the face grain (BIRCH_PLY_BENDING_9MM_PA_BASIS), against 50.9 for two
    sheets. The cheeks', the box's and the shelf's tabs go through all three."""
    from types import SimpleNamespace
    from src.tools.fabrication import formers, wood_basis
    assert nose_mount.FIREWALL_LABELS == ("FW-1a", "FW-1b", "FW-1c") == nose_mount.FIREWALL_LABELS[:formers.BLUNT_FIREWALL_SHEETS]
    assert wood_basis.BIRCH_PLY_BENDING_9MM_PA == 45.6e6 and "9 mm and 7 plies" in wood_basis.BIRCH_PLY_BENDING_9MM_PA_BASIS
    assert nose_checks.firewall_bending_pa(2) == wood_basis.BIRCH_PLY_BENDING_PA
    assert nose_checks.firewall_bending_pa(3) == wood_basis.BIRCH_PLY_BENDING_9MM_PA
    frame = SimpleNamespace(stations=(0.060, 0.272), settings=S, crutch_x=(0.216, 0.56), components=(),
                            mount=SimpleNamespace(x_min_m=0.300),
                            layout=SimpleNamespace(wing_station=0.30, pod=SimpleNamespace(length_m=0.74)),
                            inner_section=lambda _x: SimpleNamespace(half_width_m=0.05), bulkhead_t_m=0.003)
    assert nose_mount.nose_places(frame).firewall_m == pytest.approx((0.060, 0.069), abs=1e-12)


def test_the_laminates_say_what_they_assume() -> None:
    """Review of Task 13p, item 5: a pair of glued sheets checked as one plate, and three as the 9 mm board."""
    from src.tools.fabrication import wood_basis
    assert "full bonding" in nose_checks.GLUED_PLATES_BASIS and "t^3" in nose_checks.GLUED_PLATES_BASIS
    basis = wood_basis.BIRCH_PLY_BENDING_9MM_PA_BASIS
    assert "page 19" in basis and "gross section" in basis and "9 plies" in basis
