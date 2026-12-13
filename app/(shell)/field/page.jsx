import CoverScreen from "@/modules/field-operations/components/CoverScreen";
import { coverageGrid, forecastCover, addDays, HORIZON_DAYS, OVERTIME_HOURLY_RAND, todaySast } from "@/modules/field-operations/model";
import { guard } from "@/lib/platform/guard";
import { PERMISSIONS } from "@/lib/platform/roles";

export const metadata = { title: "Crew and standby cover | Field operations | Welo" };
export const dynamic = "force-dynamic";

/*
  Operations' screen. The forecast starts today, South African time, and is
  computed on the server; the client gets roles, depots and states, nothing
  about a person.
*/
export default async function FieldCoverPage() {
  await guard(PERMISSIONS.VIEW_COHORTS);
  const start = todaySast();
  const grid = coverageGrid(start);
  const dates = Array.from({ length: HORIZON_DAYS }, (_, i) => addDays(start, i));
  return <CoverScreen grid={grid} dates={dates} cover={forecastCover(grid)} rate={OVERTIME_HOURLY_RAND} />;
}
