import HealthScreen from "@/modules/field-operations/components/HealthScreen";
import { EXPOSURES, REGIONS, healthByDepot, healthByRegion } from "@/modules/field-operations/model";
import { guard } from "@/lib/platform/guard";
import { PERMISSIONS } from "@/lib/platform/roles";
import { getTenantManifest } from "@/lib/platform/tenantContext";

export const metadata = { title: "Occupational health | Field operations | Welo" };
export const dynamic = "force-dynamic";

/*
  Occupational health's screen: causes at ICD-10 chapter level, by region,
  and one region split by depot. Guarded by the conditions permission, so an
  operations or admin session is refused here even with the address typed in.
*/
export default async function FieldHealthPage({ searchParams }) {
  await guard(PERMISSIONS.VIEW_CONDITIONS);
  const manifest = await getTenantManifest();
  const threshold = manifest.suppressionThreshold;
  const params = (await searchParams) || {};
  const regionKey = REGIONS.some((r) => r.key === params.region) ? params.region : REGIONS[0].key;
  return (
    <HealthScreen
      regions={healthByRegion(threshold)}
      depots={healthByDepot(regionKey, threshold)}
      regionKey={regionKey}
      regionOptions={REGIONS.map((r) => ({ key: r.key, name: r.name }))}
      exposures={EXPOSURES}
      threshold={threshold}
    />
  );
}
