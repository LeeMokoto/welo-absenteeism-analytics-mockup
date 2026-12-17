import FatigueDriver from "@/modules/capacity-drivers/screens/FatigueDriver";
import DutyHoursDriver from "@/modules/capacity-drivers/screens/DutyHoursDriver";
import StrainDriver from "@/modules/capacity-drivers/screens/StrainDriver";
import { notFound } from "next/navigation";
import { guard } from "@/lib/platform/guard";
import { PERMISSIONS } from "@/lib/platform/roles";
import { getCapacity, getTenantManifest } from "@/lib/platform/tenantContext";

export const metadata = { title: "Fatigue | Welo" };
export const dynamic = "force-dynamic";

export default async function Page() {
  await guard(PERMISSIONS.VIEW_COHORTS);
  const [feed, manifest] = await Promise.all([getCapacity(), getTenantManifest()]);
  // A heat tenant has the heat page instead.
  if (!feed.drivers?.fatigue) notFound();
  // A driving tenant's fatigue is hours of service: duty length, rest and night duty.
  if (feed.drivers.fatigue.variant === "duty-hours") {
    return <DutyHoursDriver feed={feed} tenant={manifest.tenant} />;
  }
  // An office's is workload strain: overtime, backlog weeks and night runs.
  if (feed.drivers.fatigue.variant === "strain") {
    return <StrainDriver feed={feed} tenant={manifest.tenant} />;
  }
  return <FatigueDriver feed={feed} tenant={manifest.tenant} modules={manifest.modules} />;
}
