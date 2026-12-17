import CapacityOverview from "@/modules/capacity/screens/OverviewScreen";
import { guard } from "@/lib/platform/guard";
import { PERMISSIONS } from "@/lib/platform/roles";
import { getCapacity, getTenantManifest } from "@/lib/platform/tenantContext";

export const metadata = { title: "Productive capacity | Welo" };
export const dynamic = "force-dynamic";

export default async function CapacityPage() {
  await guard(PERMISSIONS.VIEW_COHORTS);
  const [feed, manifest] = await Promise.all([getCapacity(), getTenantManifest()]);
  return <CapacityOverview feed={feed} tenant={manifest.tenant} />;
}
