import { notFound } from "next/navigation";
import { getCapacity, getTenantManifest } from "@/lib/platform/tenantContext";

/*
  Capacity actions need the capacity feed and the control centre: the control
  centre is off for a real tenant until its actions store has passed review,
  and an action screen without it would offer decisions nobody can record.
*/
export default async function ActionsLayout({ children }) {
  const manifest = await getTenantManifest();
  if (!manifest.modules.capacity || !manifest.modules.controlCentre || !(await getCapacity())) notFound();
  return <div className="page cap">{children}</div>;
}
