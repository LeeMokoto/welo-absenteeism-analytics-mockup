import { notFound } from "next/navigation";
import HeatDriver from "@/modules/capacity-drivers/screens/HeatDriver";
import { guard } from "@/lib/platform/guard";
import { PERMISSIONS } from "@/lib/platform/roles";
import { getCapacity, getTenantManifest } from "@/lib/platform/tenantContext";

export const metadata = { title: "Heat and acclimatization | Welo" };
export const dynamic = "force-dynamic";

export default async function Page() {
  await guard(PERMISSIONS.VIEW_COHORTS);
  const [feed, manifest] = await Promise.all([getCapacity(), getTenantManifest()]);
  // Only a tenant whose driver is heat.
  if (!feed.drivers?.heat) notFound();
  return <HeatDriver feed={feed} tenant={manifest.tenant} />;
}
