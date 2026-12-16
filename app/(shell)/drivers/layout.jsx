import { notFound } from "next/navigation";
import { getCapacity, getTenantManifest } from "@/lib/platform/tenantContext";

// The driver pages read the capacity feed, so they are gated with it.
export default async function DriversLayout({ children }) {
  const manifest = await getTenantManifest();
  if (!manifest.modules.capacity || !(await getCapacity())) notFound();
  return <div className="page cap">{children}</div>;
}
