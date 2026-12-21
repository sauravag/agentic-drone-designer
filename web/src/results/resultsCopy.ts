import { formatElapsed } from "../format/time";

/** Words the Overview and the design tabs share. The exact strings are the spec's. */
export const SIZING_NOT_RUN_TEXT = "Sizing did not produce a design for this run.";
export const PARTS_NOT_RUN_TEXT = "No parts list: the catalog step did not complete for the final iteration.";
export const BOM_CAPTION = "Catalog parts are representative; verify against manufacturer datasheets.";
export const COST_DETAIL_SUMMARY = "Cost detail: sources and flags per line";
export const AERO_NOT_RUN_TEXT = "OpenVSP aerodynamics and CAD were not run for this design.";
export const NO_VIEWER_TEXT =
  "No 3D model for this run. The model is built by the aero/CAD stage, which runs at full depth in the Docker image; "
  + "runs made before the 3D viewer existed do not have one.";
export const VIEWER_CAPTION =
  "viewer.html is the same aircraft as a self-contained page: open it offline in any browser or share it as is.";
export const VIEWER_DOWNLOAD_LABEL = "Download viewer.html";
export const FLIGHT_NOT_RUN_TEXT = "The ArduPilot SITL flight test was not run for this design.";
export const FLIGHT_CAPTION =
  "ardupilot.param was flown in arduplane + JSBSim: take-off (VTOL climb and transition for a quadplane), then "
  + "+15° roll and +10° pitch steps in FBWA. Details in sitl_report.json.";
export const MORE_RESULTS = "More results";
export const TECHNICAL_DETAIL = "Technical detail";
export const CLOSEST_FIXES = "Closest fixes";
export const WARNINGS_HEADING = "Warnings";

/** The table keys placed on the Overview or on a design tab; any other key is listed under "More results". */
export const KNOWN_TABLE_KEYS: ReadonlySet<string> = new Set([
  "sizing", "phases", "propulsion", "bom", "aero", "cad", "gates", "fcs",
  "cost_summary", "cost_detail", "critic_iterations",
  "link_budget", "power_budget", "wiring_pod",
  "structure", "gust_flight",
]);

export const NO_MASS_TEXT = "No mass budget was recorded for this run.";
export const NO_COST_TEXT = "No parts were priced for this run.";
export const NO_GATES_TEXT = "No design-check detail was recorded for this run.";
export const PARTS_NOT_PRICED_TEXT = "No cost estimate: the parts were not priced for this run.";
export const NO_AVIONICS_TEXT = "No avionics or electrical results were recorded for this run.";
export const NO_CRITIC_GATES_TEXT = "No critic gates were recorded for this run.";
export const NO_CRITIC_ITERATIONS_TEXT = "No critic iterations were recorded for this run.";
export function partsCostLine(partsCost: string): string {
  return `Parts cost: ${partsCost}`;
}
export const NO_AERO_TEXT = "No aerodynamics was recorded for this run.";
export const NO_CAD_TEXT = "No CAD, mass properties or packaging was recorded for this run.";
export const NO_PHASES_TEXT = "No mission phases were recorded for this run.";
export const NO_PROPULSION_TEXT = "No propulsion match was recorded for this run.";
export const NO_FCS_TEXT = "No flight control settings were recorded for this run.";
export const NO_TRACES_TEXT = "No flight traces were recorded for this run.";
export const CHARACTERISATION_TEXT = "Characterisation, not limits (AEP-83 UL47.4).";

/** The results screen's load states and the dock's line. */
export const RESULTS_LOADING_TEXT = "Loading the results…";
export const RESULTS_FAILED_PREFIX = "The results could not be loaded:";
export const RESULTS_STILL_WRITING_TEXT = "The run's files are still being written. Try again in a moment.";
export const TRY_AGAIN = "Try again";
export const STEPS_AND_CARDS = "Steps and stage cards";
export function designedInText(seconds: number): string {
  return `Designed in ${formatElapsed(seconds)}`;
}
