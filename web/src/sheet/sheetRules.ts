/**
 * The server's rules between fields of the sheet. It puts each on one field, but any of the fields the rule reads can
 * put it right, so its mark goes once one of them changes. The words and the fields are pinned to the server's by
 * tests/test_web_sheet_rules.py.
 */
interface SheetRule {
  /** The field the server puts it on. */
  field: string;
  /** A piece of its words, which tells it from the field's own errors. */
  says: string;
  reads: readonly string[];
}

const LAUNCH_READS = ["airframe_topology", "launch_method", "runway_available"];

export const SHEET_RULES: readonly SheetRule[] = [
  { field: "design_wind_ms", says: "must be below the cruise speed", reads: ["cruise_speed_ms", "design_wind_ms"] },
  { field: "takeoff_altitude_m", says: "must be below the service ceiling",
    reads: ["service_ceiling_m", "takeoff_altitude_m"] },
  { field: "launch_method", says: "takes off vertically", reads: LAUNCH_READS },
  { field: "launch_method", says: "without a runway", reads: LAUNCH_READS },
  { field: "launch_method", says: "cannot take off from a runway",
    reads: ["airframe_layout", "airframe_topology", "launch_method"] },
  { field: "launch_method", says: "Group 1 aircraft are hand-launched",
    reads: ["group_constraint", "airframe_layout", "airframe_topology", "launch_method", "runway_available"] },
  { field: "airframe_layout", says: "is not available yet for",
    reads: ["airframe_layout", "airframe_topology", "launch_method"] },
  { field: "wing_material", says: "is for hand-launched", reads: ["launch_method", "wing_material"] },
  { field: "wing_material", says: "is not available yet for", reads: ["airframe_layout", "wing_material"] },
];

/** The fields an error the server put on `field` is about: the rule's, or the field alone. */
export function fieldsRead(field: string, message: string): readonly string[] {
  return SHEET_RULES.find((rule) => rule.field === field && message.includes(rule.says))?.reads ?? [field];
}
