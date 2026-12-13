import OvertimeScreen from "@/modules/field-operations/components/OvertimeScreen";
import { coverageGrid, forecastCover, overtimeHistory, OVERTIME_HOURLY_RAND, todaySast } from "@/modules/field-operations/model";
import { guard } from "@/lib/platform/guard";
import { PERMISSIONS } from "@/lib/platform/roles";

export const metadata = { title: "Overtime and cost | Field operations | Welo" };
export const dynamic = "force-dynamic";

export default async function FieldOvertimePage() {
  await guard(PERMISSIONS.VIEW_COHORTS);
  const start = todaySast();
  return (
    <OvertimeScreen
      history={overtimeHistory(start)}
      cover={forecastCover(coverageGrid(start))}
      rate={OVERTIME_HOURLY_RAND}
    />
  );
}
