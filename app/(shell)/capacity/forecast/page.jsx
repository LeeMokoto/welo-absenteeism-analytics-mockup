import ForecastScreen from "@/modules/capacity/screens/ForecastScreen";
import { guard } from "@/lib/platform/guard";
import { PERMISSIONS } from "@/lib/platform/roles";
import { getCapacity, getTenantManifest } from "@/lib/platform/tenantContext";

export const metadata = { title: "Capacity forecast | Welo" };
export const dynamic = "force-dynamic";

export default async function CapacityForecastPage() {
  await guard(PERMISSIONS.VIEW_COHORTS);
  const [feed, manifest] = await Promise.all([getCapacity(), getTenantManifest()]);
  return <ForecastScreen feed={feed} tenant={manifest.tenant} />;
}
