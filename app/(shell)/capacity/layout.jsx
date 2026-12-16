import { notFound } from "next/navigation";
import { getCapacity, getTenantManifest } from "@/lib/platform/tenantContext";

// Gated here for a tenant without the module, or without a capacity feed in
// this build: the screens would have nothing to show.
export default async function CapacityLayout({ children }) {
  const manifest = await getTenantManifest();
  if (!manifest.modules.capacity || !(await getCapacity())) notFound();
  return <div className="page cap">{children}</div>;
}
