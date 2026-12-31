"""Plan Task 15 (words, without its old-runs part; done in Task 17a): the pod's shape and size in the words a reader
sees, from `pod_record.pod_size_text`."""

from src.tools.sizing.pod_record import pod_size_text
from src.tools.sizing.pod_shape import PodShape


def test_a_flat_pod_is_given_as_width_height_and_length() -> None:
    # Arrange: g1's pod as built (Task 13q)
    pod = PodShape.flat(0.110, 0.112, 0.759)
    # Act / Assert
    assert pod_size_text(pod) == "110 × 112 × 759 mm (W × H × L)"


def test_a_round_pod_is_given_as_its_diameter_and_length() -> None:
    assert pod_size_text(PodShape.round_pod(0.162, 0.809)) == "162 mm round × 809 mm"


def test_sizes_round_to_the_millimetre() -> None:
    assert pod_size_text(PodShape.flat(0.1104, 0.11249, 0.75851)) == "110 × 112 × 759 mm (W × H × L)"


def test_the_wiring_and_pod_rows_give_each_pod_with_its_shape() -> None:
    from src.tools.sizing.pod_record import record_of
    from src.ui.electrical_presenters import pod_rows
    from tests.as_built_fixtures import cad, kit_sizing
    # Arrange: a flat pod sized 110 x 108 x 740 mm, packed 110 x 112 x 759 mm
    sizing = kit_sizing(4.0).model_copy(update={"pod": record_of(PodShape.flat(0.110, 0.108, 0.740))})
    packed = cad(4.0, pod=record_of(PodShape.flat(0.110, 0.112, 0.759)), fuselage_diameter_m=0.111,
                 fuselage_length_m=0.759)
    # Act
    rows = dict(pod_rows(sizing, packed))
    # Assert
    assert rows["Pod, sized"] == "110 × 108 × 740 mm (W × H × L)"
    assert rows["Pod, as built"].startswith("110 × 112 × 759 mm (W × H × L) (+0 mm width, +4 mm height, +19 mm length)")
