/*
  Module registry.

  The one place that knows which modules exist. The shell asks this for the
  modules a tenant has enabled and builds navigation from what comes back, so
  adding a module is: write a module.js, add it here, add its manifest flag.
  Nothing in the shell changes.
*/

import { moduleEnabled } from "@/lib/platform/navigation";
import absenceModule from "./absence/module";
import sickLeaveModule from "./sick-leave/module";
import controlCentreModule from "./control-centre/module";
import fieldOperationsModule from "./field-operations/module";
import capacityModule from "./capacity/module";
import capacityDriversModule from "./capacity-drivers/module";
import capacityActionsModule from "./capacity-actions/module";

export const ALL_MODULES = [
  capacityModule,
  capacityDriversModule,
  fieldOperationsModule,
  absenceModule,
  sickLeaveModule,
  capacityActionsModule,
  controlCentreModule,
];

// A module may also require others (`requires`): capacity actions need the
// control centre as well as productive capacity. The rule is in navigation.js.
export function enabledModules(manifest) {
  return ALL_MODULES.filter((m) => moduleEnabled(m, manifest));
}

export function moduleById(id) {
  return ALL_MODULES.find((m) => m.id === id) || null;
}
