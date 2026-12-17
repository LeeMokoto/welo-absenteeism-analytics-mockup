import ActionsScreen from "@/modules/capacity-actions/screens/ActionsScreen";
import { guard } from "@/lib/platform/guard";
import { PERMISSIONS, can } from "@/lib/platform/roles";
import { getSession } from "@/lib/platform/session";
import { getCapacity, getTenantManifest } from "@/lib/platform/tenantContext";

export const metadata = { title: "Capacity actions | Welo" };
export const dynamic = "force-dynamic";

export default async function Page({ searchParams }) {
  await guard(PERMISSIONS.CONTROL_VIEW);
  const [feed, manifest, session, params] = await Promise.all([
    getCapacity(), getTenantManifest(), getSession(), searchParams,
  ]);
  return (
    <ActionsScreen
      feed={feed}
      tenant={manifest.tenant}
      canApprove={can(session, PERMISSIONS.CONTROL_APPROVE)}
      initial={params?.action || null}
    />
  );
}
