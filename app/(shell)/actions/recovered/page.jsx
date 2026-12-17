import RecoveredScreen from "@/modules/capacity-actions/screens/RecoveredScreen";
import { guard } from "@/lib/platform/guard";
import { PERMISSIONS } from "@/lib/platform/roles";
import { getCapacity, getTenantManifest } from "@/lib/platform/tenantContext";

export const metadata = { title: "Capacity recovered | Welo" };
export const dynamic = "force-dynamic";

export default async function Page() {
  await guard(PERMISSIONS.CONTROL_VIEW);
  const [feed, manifest] = await Promise.all([getCapacity(), getTenantManifest()]);
  return <RecoveredScreen feed={feed} tenant={manifest.tenant} />;
}
