import StaffingCostScreen from "@/modules/absence/screens/StaffingCostScreen";
import { guard } from "@/lib/platform/guard";
import { PERMISSIONS } from "@/lib/platform/roles";
import { hasStaffingCost } from "@/modules/absence/staffingCost";
import { notFound } from "next/navigation";
import { getPortfolio, getTenantManifest } from "@/lib/platform/tenantContext";
import { screenOffered } from "@/lib/platform/manifest";

export const metadata = { title: "Cost of short staffing | Absence analytics | Welo" };
export const dynamic = "force-dynamic";

/*
  Same permission as the other cohort screens: the block is counted by month,
  department and service, built from shifts with no person in them. A tenant
  without departments that earn revenue by service gets the screen's empty
  state.
*/
export default async function AbsenceStaffingCostPage() {
  // A tenant that does not offer this screen gets a 404, not an empty state.
  if (!screenOffered(await getTenantManifest(), "/absence/cost")) notFound();
  const portfolio = await getPortfolio();
  await guard(PERMISSIONS.VIEW_COHORTS);
  return <StaffingCostScreen block={hasStaffingCost(portfolio) ? portfolio.staffing_cost : null} />;
}
