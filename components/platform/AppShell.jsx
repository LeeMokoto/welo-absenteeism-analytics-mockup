"use client";

import { Fragment } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { CurrencyProvider, CurrencyToggle } from "./Currency";
import TenantSwitch from "./TenantSwitch";
import { setTenantScope } from "@/lib/platform/tenantScope";

/*
  The platform shell: a persistent frame around every module.

  This is the structural change from dashboard to platform. Previously each
  product was a page that scrolled, with capabilities bolted into it. Here the
  frame is constant (who you are, which tenant, what the platform can do) and
  modules occupy the content region. Adding a capability becomes adding a
  destination, not another panel on an already long page.

  Navigation comes from the tenant manifest, so a tenant that has not enabled a
  module never sees a door to it.
*/

/*
  Who is signed in, and on what basis. The "mocked" marker is not decoration:
  the identity is a picked account rather than a federated one, and the frame
  is where somebody looks to find out.
*/
function SessionChip({ session }) {
  return (
    <span className="shell-session">
      <span className="shell-session-role">{session.roleLabel}</span>
      <span className="shell-session-email">{session.email}</span>
      {!session.authenticated ? (
        <span className="nav-badge" title="No identity provider: the role comes from a picked account">
          mocked
        </span>
      ) : null}
      <a className="shell-session-switch" href="/signin">switch</a>
    </span>
  );
}

function NavLink({ item, active }) {
  // A screen still served by the standalone build leaves the shell, so it is a
  // plain anchor and says so. The flag disappears as each screen is ported.
  const Tag = item.external ? "a" : Link;
  return (
    <Tag
      href={item.href}
      className={"nav-item" + (active ? " active" : "")}
      aria-current={active ? "page" : undefined}
    >
      <span>{item.label}</span>
      {item.clinical ? (
        <span className="nav-badge" title="Clinically held, access controlled">
          clinical
        </span>
      ) : null}
      {item.external ? (
        <span className="nav-badge" title="Opens the standalone build, not yet ported">
          ext
        </span>
      ) : null}
    </Tag>
  );
}

export default function AppShell({ manifest, navigation, session, rate, tenants = [], modulePaths = {}, children }) {
  const pathname = usePathname();

  // Every screen is a real route, so active state is a path comparison and the
  // shell needs no search params. That matters beyond tidiness: reading search
  // params would force a Suspense boundary here, and the resulting streamed
  // response commits a 200 before a disabled module's route can return its 404.
  const isActive = (href) => pathname === href;

  const t = manifest.tenant;
  // Before any screen renders, so browser-held drafts are read per tenant.
  setTenantScope(t.key);

  return (
    <CurrencyProvider rate={rate} initial={t.currency} scope={t.key}>
    <div className={"shell" + (t.quietNotes ? " quiet-notes" : "")}>
      <header className="shell-header">
        <div className="shell-brand">
          <Link href="/" className="shell-mark">welo.</Link>
          <span className="shell-product">Workforce Capacity Platform</span>
        </div>
        <div className="shell-tenant">
          <span className="shell-tenant-name">{t.name}</span>
          <span className={"shell-env " + (t.synthetic ? "is-synthetic" : "is-live")}>
            {t.environment}
          </span>
          {t.synthetic && !t.quietNotes ? (
            <span className="shell-synthetic">Synthetic data</span>
          ) : null}
          {t.switchable ? <TenantSwitch current={t.key} tenants={tenants} modulePaths={modulePaths} /> : null}
          {/* Display currency. In the frame rather than on a screen, because
              it applies to every figure on every screen and a per-screen
              control would imply otherwise. */}
          <CurrencyToggle />
          {session ? <SessionChip session={session} /> : null}
        </div>
      </header>

      <div className="shell-body">
        <nav className="shell-nav" aria-label="Platform navigation">
          {navigation.map((group) => {
            // Head each module's screens only where the group holds more
            // than one module; a lone module needs no second heading.
            const modules = new Set(group.items.map((item) => item.module).filter(Boolean));
            return (
              <div key={group.section} className="nav-group">
                <div className="nav-section">{group.section}</div>
                {group.items.map((item, i) => (
                  <Fragment key={item.href}>
                    {modules.size > 1 && item.module && item.module !== group.items[i - 1]?.module ? (
                      <div className="nav-module">{item.module}</div>
                    ) : null}
                    <NavLink item={item} active={isActive(item.href)} />
                  </Fragment>
                ))}
              </div>
            );
          })}
          <div className="nav-foot">
            Groups under {manifest.suppressionThreshold} people are suppressed across every view.
            {t.privacyNote ? <> {t.privacyNote}</> : null}
          </div>
        </nav>

        <main className="shell-content">{children}</main>
      </div>
    </div>
    </CurrencyProvider>
  );
}
