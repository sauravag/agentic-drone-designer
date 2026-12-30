"""The 9 g servo the kit uses, one record for all of them: the nose wheel's steering servo (`nose_gear`) and the control
surfaces' servos of the same class (`fabrication.servo_fit`) (SI; task 17d, 2026-12-30).

From its maker's table (Tower Pro SG92R, towerpro.com.tw/product/sg92r-7, read 2026-12-30: A 34.5, B 22.8, C 26.7,
D 12.6, E 32.5 and F 16 mm; its drawing is the file 小馬達尺寸標示圖B.jpg at torqpro.com/wp-content/uploads/2014/07/):
the body B long and C high to the top of its case, the ears E over both and F above the foot, the ears' plate D wide,
the shaft's top A above the foot. Its thickness, 12.2 mm, is the maker's "Dimension: 23x12.2x27mm". The drawing does
not dimension the shaft's place or the ears' holes and is not to scale (its C draws about 22 mm of 26.7): STAND_INS."""

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class ServoRecord:
    """A servo upright on its foot: `long_m` the body's length (the ears at its ends), `thick_m` across it, `high_m` the
    case's height; `over_ears_m` the ears' length over both; `ears_up_m` the ears' underside above the foot,
    `ear_thick_m` their thickness, `ear_width_m` their plate's width; `shaft_top_m` the shaft's top above the foot,
    `shaft_from_end_m` its middle from one end of the body (on the body's middle across it), `holes_apart_m` the ears'
    holes, `screw_m` the screw through each; `torque_nm` the lowest sourced stall torque, what it can be counted on to
    do, `stall_high_nm` the highest, at `stall_high_v`, the load it can put on the structure; `mass_kg`."""

    name: str
    long_m: float
    thick_m: float
    high_m: float
    over_ears_m: float
    ears_up_m: float
    ear_thick_m: float
    ear_width_m: float
    shaft_top_m: float
    shaft_from_end_m: float
    holes_apart_m: float
    screw_m: float
    torque_nm: float
    mass_kg: float
    basis: str
    lead_m: float  # its own lead, from the servo to its plug
    stall_high_nm: float  # the highest sourced stall torque: the load it can put on what holds it (review-17d C1)
    stall_high_v: float  # at this voltage

    @property
    def ear_m(self) -> float:
        """How far each ear reaches beyond its end of the body."""
        return 0.5 * (self.over_ears_m - self.long_m)


STAND_INS: Final[str] = (
    "stand-ins, 2026-12-30: the shaft's middle 5.9 mm from one end of the body and the ears' holes 28.6 mm apart, "
    "scaled from the maker's drawing on its body (B = 22.8 mm), which is not to scale, so +/- 1 mm; the ears 2.5 mm "
    "thick, by the usual drawing of this size; the screw through each ear 2 mm across, the smallest a 9 g servo's ears "
    "are commonly screwed with (the maker's page says only that screws come with it). The maker's F (16 mm) is read as "
    "the ears' underside above the foot, an interpretation of the drawing (review-17d M8): were it their top face, "
    "the ears and NV-1 would sit 2.5 mm lower, the horn's level with them")
SG92R: Final[ServoRecord] = ServoRecord(
    name="Tower Pro SG92R", long_m=0.0228, thick_m=0.0122, high_m=0.0267, over_ears_m=0.0325, ears_up_m=0.016,
    ear_thick_m=0.0025, ear_width_m=0.0126, shaft_top_m=0.0345, shaft_from_end_m=0.0059, holes_apart_m=0.0286,
    screw_m=0.002, torque_nm=0.157, mass_kg=0.009, lead_m=0.25, stall_high_nm=2.5 * 0.0980665, stall_high_v=4.8,
    basis=("Tower Pro SG92R: its maker's table (module docstring), 9 g, its lead 25 cm (\"servo wire length: 25 cm\" "
           "on the maker's page as a dealer copies it, \"25cm wire\" in Adafruit's data sheet, both read 2026-12-30). "
           "Its torque: 2.5 kg cm at 4.8 V by its maker's table and its dealers, 1.6 by one article. What it can do "
           "(`torque_nm`, whether it turns the wheel) takes the lower; the load it puts on what holds it "
           "(`stall_high_nm`, review-17d C1) the higher. " + STAND_INS))
