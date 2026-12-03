"""What a laser-cut kit needs to be bought (`kit/quantities.json`): the nested bed-sheets per stock, tube and strip
lengths, covering and cloth areas, balsa sheet areas and foam volumes. Written by the kit export, priced by the cost
estimate (spec §5.2 rule 3). No dependencies beyond pydantic: must not import from `src.tools`.
"""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

StripKind = Literal["stringer", "le", "te"]
FoamUseKind = Literal["panel", "control_surface", "nose_block", "belly_pad"]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SheetUse(_Frozen):
    stock: str = Field(min_length=1)
    thickness_m: float = Field(gt=0.0)
    nested_sheets: int = Field(ge=1, description="Laser-bed sheets the nesting filled.")
    part_long_m: Optional[float] = Field(default=None, gt=0.0, description="Longest side of any part on this stock.")
    part_short_m: Optional[float] = Field(default=None, gt=0.0, description="Largest shorter side of any part.")


class TubeUse(_Frozen):
    od_m: float = Field(gt=0.0)
    id_m: float = Field(ge=0.0, description="0 is a solid rod.")
    length_m: float = Field(gt=0.0, description="Summed over every piece of this OD and ID.")


class StripUse(_Frozen):
    kind: StripKind
    width_m: float = Field(gt=0.0)
    height_m: float = Field(gt=0.0)
    length_m: float = Field(gt=0.0)


class AreaUse(_Frozen):
    thickness_m: float = Field(gt=0.0)
    area_m2: float = Field(gt=0.0)


class FoamUse(_Frozen):
    kind: FoamUseKind
    volume_m3: float = Field(gt=0.0)


class KitQuantities(_Frozen):
    format_version: Literal[1] = 1
    bed_width_m: float = Field(gt=0.0)
    bed_height_m: float = Field(gt=0.0)
    sheets: tuple[SheetUse, ...] = ()
    tubes: tuple[TubeUse, ...] = ()
    strips: tuple[StripUse, ...] = ()
    film_m2: float = Field(default=0.0, ge=0.0)
    balsa_sheets: tuple[AreaUse, ...] = Field(default=(), description="Fuselage cover and D-box, by thickness.")
    overwrap_m2: float = Field(default=0.0, ge=0.0)
    overwrap_g_m2: float = Field(gt=0.0, description="Areal weight of the overwrap cloth.")
    foam: tuple[FoamUse, ...] = ()
