import type { Dispatch } from "react";

import type { MissionAction, MissionState } from "../mission/missionState";
import type { AssumptionGroupModel } from "./assumptionModel";
import { AssumptionsSection } from "./AssumptionsSection";

export interface MissionAssumptionsProps {
  groups: AssumptionGroupModel[];
  state: MissionState;
  dispatch: Dispatch<MissionAction>;
  /** The design gate's `assumptionErrors`: one source for what the section shows and what blocks Design. */
  errors: ReadonlyMap<string, string>;
}

/**
 * The assumptions wired to the mission store: an edit sets one assumption, and "Reset to defaults" puts back the
 * schema's own defaults (`schema.assumptions`, held by the store as `assumptionDefaults`).
 */
export function MissionAssumptions({ groups, state, dispatch, errors }: MissionAssumptionsProps) {
  return (
    <AssumptionsSection groups={groups} values={state.assumptions} defaults={state.assumptionDefaults}
      errors={errors} onChange={(key, value) => dispatch({ type: "setAssumption", key, value })}
      onReset={() => dispatch({ type: "resetAssumptions" })} />
  );
}
