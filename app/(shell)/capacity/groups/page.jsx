import GroupsScreen from "@/modules/capacity/screens/GroupsScreen";
import { guard } from "@/lib/platform/guard";
import { PERMISSIONS } from "@/lib/platform/roles";
import { getCapacity, getTenantManifest } from "@/lib/platform/tenantContext";

export const metadata = { title: "Productive capacity by group | Welo" };
export const dynamic = "force-dynamic";

export default async function CapacityGroupsPage({ searchParams }) {
  await guard(PERMISSIONS.VIEW_COHORTS);
  const [feed, manifest, params] = await Promise.all([getCapacity(), getTenantManifest(), searchParams]);
  return <GroupsScreen feed={feed} tenant={manifest.tenant} initialSite={params?.site || null} />;
}
