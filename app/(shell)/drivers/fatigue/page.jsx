import FatigueDriver from "@/modules/capacity-drivers/screens/FatigueDriver";
import { guard } from "@/lib/platform/guard";
import { PERMISSIONS } from "@/lib/platform/roles";
import { getCapacity, getTenantManifest } from "@/lib/platform/tenantContext";

export const metadata = { title: "Fatigue | Welo" };
export const dynamic = "force-dynamic";

export default async function Page() {
  await guard(PERMISSIONS.VIEW_COHORTS);
  const [feed, manifest] = await Promise.all([getCapacity(), getTenantManifest()]);
  return <FatigueDriver feed={feed} tenant={manifest.tenant} modules={manifest.modules} />;
}
