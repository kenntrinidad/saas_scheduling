"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { API_BASE } from "@/lib/api-base";
import { useAccount } from "@/components/AuthGuard";
import { accessLabels } from "@/lib/subscriptions";

const links = [
  ["/", "Dashboard"],
  ["/appointments", "Appointments"],
  ["/booking-requests", "Booking Requests"],
  ["/clients", "Clients"],
  ["/staff", "Staff"],
  ["/services", "Services"],
  ["/payments", "Payments"],
] as const;

export default function Sidebar() {
  const router = useRouter();
  const pathname = usePathname();
  const account = useAccount();
  const businessName = account?.workspace?.name;
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [pendingCount, setPendingCount] = useState(0);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLElement>(null);
  const pageTitle =
    links.find(([href]) => href === pathname)?.[1] ?? "Scheduling";

  // Only owners can review incoming booking requests.
  const isOwner = account?.is_owner;
  useEffect(() => {
    if (!isOwner) return;
    const token = localStorage.getItem("token");
    if (!token) return;

    let cancelled = false;
    fetch(`${API_BASE}/booking-requests/pending-count`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (cancelled || data == null) return;
        if (typeof data === "number") setPendingCount(data);
        else if (typeof data.count === "number") setPendingCount(data.count);
        else if (typeof data.pending_count === "number")
          setPendingCount(data.pending_count);
      })
      .catch(() => {
        /* ignore badge errors */
      });

    return () => {
      cancelled = true;
    };
  }, [pathname, isOwner]);

  useEffect(() => {
    if (!drawerOpen) return;
    const menuButton = menuButtonRef.current;
    closeButtonRef.current?.focus();
    const desktop = window.matchMedia("(min-width: 48rem)");
    const closeOnDesktop = (event: MediaQueryListEvent) => {
      if (event.matches) setDrawerOpen(false);
    };
    const handleDrawerKeys = (event: KeyboardEvent) => {
      if (event.key === "Escape") setDrawerOpen(false);
      if (event.key !== "Tab") return;
      const focusable = drawerRef.current?.querySelectorAll<HTMLElement>(
        "a[href], button:not([disabled])"
      );
      if (!focusable?.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", handleDrawerKeys);
    desktop.addEventListener("change", closeOnDesktop);
    return () => {
      window.removeEventListener("keydown", handleDrawerKeys);
      desktop.removeEventListener("change", closeOnDesktop);
      if (!desktop.matches) menuButton?.focus();
    };
  }, [drawerOpen]);

  const handleLogout = () => {
    localStorage.removeItem("token");
    router.push("/login");
  };

  return (
    <>
      <header className="fixed inset-x-0 top-0 z-30 grid h-14 grid-cols-[44px_1fr_44px] items-center border-b border-gray-200 bg-white px-2 md:hidden">
        <button
          ref={menuButtonRef}
          type="button"
          aria-label="Open navigation menu"
          aria-expanded={drawerOpen}
          aria-controls="mobile-navigation"
          onClick={() => setDrawerOpen(true)}
          className="flex size-11 items-center justify-center rounded-lg text-gray-700 hover:bg-gray-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#1D5F55]"
        >
          <svg
            aria-hidden="true"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            className="size-6"
          >
            <path d="M4 6h16M4 12h16M4 18h16" />
          </svg>
        </button>
        <div className="min-w-0 text-center">
          <p className="truncate font-semibold leading-tight text-gray-900">{businessName || pageTitle}</p>
          {businessName && <p className="truncate text-xs leading-tight text-gray-600">{pageTitle}</p>}
        </div>
        <span aria-hidden="true" />
      </header>

      <div
        inert={!drawerOpen}
        className={`fixed inset-0 z-50 md:hidden ${drawerOpen ? "" : "pointer-events-none"}`}
      >
        <button
          type="button"
          aria-label="Close navigation menu"
          aria-hidden="true"
          tabIndex={-1}
          onClick={() => setDrawerOpen(false)}
          className={`absolute inset-0 size-full bg-black/30 transition-opacity duration-200 motion-reduce:transition-none ${drawerOpen ? "opacity-100" : "opacity-0"}`}
        />
        <aside
          ref={drawerRef}
          id="mobile-navigation"
          role="dialog"
          aria-modal={drawerOpen}
          aria-label="Main navigation"
          className={`relative flex h-full w-[min(20rem,85vw)] flex-col overflow-y-auto overscroll-contain border-r border-gray-200 bg-white p-5 shadow-xl transition-transform duration-200 ease-out motion-reduce:transition-none ${drawerOpen ? "translate-x-0" : "-translate-x-full"}`}
        >
          <div className="mb-8 flex items-start justify-between gap-3">
            <div className="min-w-0">
              <h2 className="break-words text-lg font-bold text-gray-800">
                {businessName || "Appointment and Scheduling"}
              </h2>
            </div>
            <button
              ref={closeButtonRef}
              type="button"
              aria-label="Close navigation menu"
              onClick={() => setDrawerOpen(false)}
              className="flex size-11 shrink-0 items-center justify-center rounded-lg text-gray-500 hover:bg-gray-100"
            >
              <span aria-hidden="true" className="text-2xl leading-none">
                ×
              </span>
            </button>
          </div>
          <NavigationLinks
            pathname={pathname}
            pendingCount={pendingCount}
            onNavigate={() => setDrawerOpen(false)}
          />
          <LogoutButton onLogout={handleLogout} />
        </aside>
      </div>

      <aside className="hidden w-64 shrink-0 flex-col border-r border-gray-200 bg-white p-6 md:flex">
        <div className="mb-10">
          <p className="break-words text-xl font-bold text-gray-800">
            {businessName || "Appointment and Scheduling"}
          </p>
        </div>

        <NavigationLinks pathname={pathname} pendingCount={pendingCount} />
        <LogoutButton onLogout={handleLogout} />
      </aside>
    </>
  );
}

function NavigationLinks({
  pathname,
  pendingCount,
  onNavigate,
}: {
  pathname: string;
  pendingCount: number;
  onNavigate?: () => void;
}) {
  const account = useAccount();
  const availableLinks: (readonly [string, string])[] = links.filter(([href]) => href !== "/booking-requests" || account?.is_owner);
  const subscriptionStatus = account?.workspace_access?.state;
  if (account?.is_owner) availableLinks.push(["/profile", "Account settings"], ["/billing", "Subscription billing"]);
  if (account?.is_platform_admin) availableLinks.push(["/admin", "Platform Admin"]);
  return (
    <nav aria-label="Main navigation" className="flex-1 space-y-1">
      {availableLinks.map(([href, label]) => {
        const isActive = href === pathname;
        const showBadge = href === "/booking-requests" && pendingCount > 0;
        return (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            aria-current={isActive ? "page" : undefined}
            className={`flex min-h-11 items-center justify-between rounded-lg px-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#1D5F55] ${
              isActive
                ? "bg-gray-100 font-medium text-gray-900"
                : "text-gray-700 hover:bg-gray-100"
            }`}
          >
            <span>
              {label}
              {href === "/billing" && subscriptionStatus && (
                <span className="block text-xs text-teal-800">{accessLabels[subscriptionStatus] ?? subscriptionStatus}</span>
              )}
            </span>
            {showBadge && (
              <span className="ml-2 rounded-full bg-amber-500 px-2 py-0.5 text-xs font-semibold text-white">
                {pendingCount}
              </span>
            )}
          </Link>
        );
      })}
    </nav>
  );
}

function LogoutButton({ onLogout }: { onLogout: () => void }) {
  return (
    <button
      onClick={onLogout}
      className="mt-6 min-h-11 w-full rounded-lg px-4 text-left text-red-600 hover:bg-red-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#1D5F55]"
    >
      Logout
    </button>
  );
}
