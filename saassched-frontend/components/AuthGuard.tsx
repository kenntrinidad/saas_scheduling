"use client";

import Link from "next/link";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { ApiError, apiFetch } from "@/lib/api";
import { displayDate, type Account } from "@/lib/subscriptions";

const AccountContext = createContext<Account | null>(null);
export const useAccount = () => useContext(AccountContext);

export function SignOut({ className }: { className?: string }) {
  const router = useRouter();
  return <button className={className} onClick={() => {
    localStorage.removeItem("token");
    router.replace("/login");
  }}>Sign out</button>;
}

export default function AuthGuard({
  children,
  mode = "workspace",
}: {
  children: ReactNode;
  mode?: "workspace" | "billing" | "admin" | "profile";
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [account, setAccount] = useState<Account | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!localStorage.getItem("token")) {
      router.replace("/login");
      return;
    }

    const controller = new AbortController();
    let checking = false;
    async function check() {
      if (checking) return;
      checking = true;
      try {
        const user = await apiFetch<Account>("/auth/me", { signal: controller.signal, cache: "no-store" });
        if (controller.signal.aborted) return;
        setAccount(user);
        setError("");
        if (mode === "workspace" && !user.workspace && user.is_platform_admin) {
          router.replace("/admin");
        } else if (mode === "workspace" && user.is_owner && !user.workspace_access?.allowed) {
          router.replace("/billing");
        }
      } catch (problem) {
        if (controller.signal.aborted) return;
        if (problem instanceof ApiError && problem.status === 401) {
          localStorage.removeItem("token");
          router.replace("/login");
        } else {
          setError("Could not check your account. Reload to try again.");
        }
        setAccount(null);
      } finally {
        checking = false;
      }
    }

    void check();
    window.addEventListener("focus", check);
    const timer = window.setInterval(check, 30_000);
    return () => {
      controller.abort();
      window.removeEventListener("focus", check);
      window.clearInterval(timer);
    };
  }, [mode, pathname, router]);

  if (!account) {
    return <main className="mx-auto max-w-xl p-8 text-slate-700" aria-live="polite">
      {error || "Checking your account…"}
    </main>;
  }

  const allowed = mode === "admin" ? account.is_platform_admin
    : mode === "profile" ? account.is_owner || account.is_platform_admin
    : mode === "billing" ? account.is_owner && account.workspace !== null
    : account.workspace_access?.allowed;
  if (!allowed) {
    const message = mode === "admin" ? "Platform administrator access is required."
      : mode === "profile" ? "Owner or platform administrator access is required."
      : mode === "billing" ? "Only the business owner can manage billing."
      : account.is_owner || (!account.workspace && account.is_platform_admin) ? "Opening your account…"
      : "Scheduling is unavailable. Contact your business owner.";
    return <main className="mx-auto max-w-xl space-y-4 p-8 text-slate-800">
      <p>{message}</p>
      {mode === "admin" && account.workspace && <Link href="/" className="underline">Workspace</Link>}
      {mode === "billing" && account.is_platform_admin && <Link href="/admin" className="underline">Platform Admin</Link>}
      <SignOut className="block text-sm underline" />
    </main>;
  }
  return <AccountContext.Provider value={account}>
    {mode === "workspace" && account.is_owner && account.workspace_access?.state === "past_due" &&
      <div role="status" className="bg-amber-100 px-4 py-3 text-center text-sm text-amber-950">
        Payment is overdue. Pay before {displayDate(account.workspace_access.suspension_at)} to avoid suspension.{" "}
        <Link href="/billing" className="font-semibold underline">Open billing</Link>
      </div>}
    {children}
  </AccountContext.Provider>;
}
