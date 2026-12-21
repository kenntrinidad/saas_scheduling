"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import AuthGuard, { SignOut, useAccount } from "@/components/AuthGuard";
import SubscriptionPayments from "@/components/SubscriptionPayments";
import { apiFetch } from "@/lib/api";
import { accessLabels, displayDate, displayMoney, type SubscriptionPayment, type WorkspaceAccess } from "@/lib/subscriptions";

type Billing = {
  access: WorkspaceAccess;
  plan: { name: string; monthly_amount: string | null; currency: string; payment_instructions: string };
  support_email: string | null;
  payments: SubscriptionPayment[];
};

function reasonMessage(access: WorkspaceAccess) {
  if (access.reason === "workspace_suspended") return "Your workspace is suspended. Contact platform support to ask about restoring access.";
  if (access.reason === "expired") return "Your access has ended. Submit a renewal payment to reopen scheduling.";
  if (!access.allowed && access.reason !== "pending") return "Scheduling is unavailable. Contact platform support.";
  if (access.state === "legacy") return "Scheduling remains available during the billing rollout.";
  return null;
}

export default function BillingPage() {
  return <AuthGuard mode="billing"><BillingContent /></AuthGuard>;
}

function BillingContent() {
  const account = useAccount();
  const [billing, setBilling] = useState<Billing | null>(null);
  const [reference, setReference] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [hasMore, setHasMore] = useState(false);

  const load = useCallback((signal?: AbortSignal) => (
    apiFetch<Billing>("/billing", { signal, cache: "no-store" }).then((data) => {
      if (signal?.aborted) return;
      setBilling(data);
      setHasMore(data.payments.length === 20);
      setError("");
    }).catch((problem) => {
      if (!signal?.aborted) setError(problem instanceof Error ? problem.message : "Could not load billing.");
    })
  ), []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await apiFetch<SubscriptionPayment>("/billing/payments", {
        method: "POST", body: JSON.stringify({ reference }),
      });
      setReference("");
      setNotice("Payment reference submitted for review.");
      await load();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Payment could not be submitted.");
    } finally {
      setBusy(false);
    }
  }

  async function loadMore() {
    if (!billing) return;
    setBusy(true);
    setError("");
    try {
      const page = await apiFetch<Billing>(`/billing?offset=${billing.payments.length}`);
      setBilling({ ...page, payments: [...billing.payments, ...page.payments] });
      setHasMore(page.payments.length === 20);
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Could not load more payments.");
    } finally {
      setBusy(false);
    }
  }

  const pending = billing?.payments.some((payment) => payment.state === "pending");
  const canSubmit = billing?.plan.monthly_amount && billing.plan.payment_instructions.trim() && !pending;
  return (
    <main className="min-h-screen bg-[#FAFAF8] px-4 py-8 text-slate-900 sm:py-12">
      <div className="mx-auto max-w-3xl space-y-5">
        <header className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-sm text-slate-600">{account?.workspace?.name}</p>
            <h1 className="text-3xl font-semibold tracking-tight">Subscription billing</h1>
          </div>
          <nav className="flex flex-wrap gap-4 text-sm font-medium text-teal-800">
            {billing?.access.allowed && <Link href="/">Workspace</Link>}
            {account?.is_platform_admin && <Link href="/admin">Platform Admin</Link>}
            <SignOut className="underline" />
          </nav>
        </header>
        {notice && <p role="status" className="rounded-lg bg-emerald-50 p-3 text-emerald-900">{notice}</p>}
        {error && <p role="alert" className="rounded-lg bg-rose-50 p-3 text-rose-800">{error}</p>}
        {!billing && !error && <p role="status">Loading subscription…</p>}
        {billing && <>
          <section className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h2 className="text-lg font-semibold">{billing.plan.name}</h2>
                <p className="mt-1 text-sm text-slate-600">
                  {billing.plan.monthly_amount
                    ? `${displayMoney(billing.plan.monthly_amount, billing.plan.currency)} per month`
                    : "Pricing is being set up."}
                </p>
              </div>
              <div>
                <p className="text-sm font-semibold text-teal-800">{billing.access.reason === "workspace_suspended"
                  ? "Workspace suspended" : pending && !billing.access.allowed && billing.access.state === "pending"
                    ? "Payment awaiting review" : accessLabels[billing.access.state]}</p>
                {billing.access.period_end && <p className="mt-1 text-sm text-slate-600">Access ends {displayDate(billing.access.period_end)}</p>}
              </div>
            </div>
            {reasonMessage(billing.access) && <p className="mt-4 text-sm text-slate-700">{reasonMessage(billing.access)}</p>}
            {billing.support_email && <a href={`mailto:${billing.support_email}`} className="mt-3 inline-block text-sm font-medium text-teal-800 underline">
              Contact support
            </a>}
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
            <h2 className="text-lg font-semibold">Pay for your subscription</h2>
            <p className="mt-2 whitespace-pre-wrap break-words text-sm text-slate-700">
              {billing.plan.payment_instructions || "Payment instructions are not available yet."}
            </p>
            {pending && <p className="mt-3 text-sm font-medium text-teal-800">Your latest payment is awaiting review.</p>}
            {canSubmit && <form onSubmit={submit} className="mt-4 flex flex-wrap items-end gap-3">
              <label className="flex min-w-52 flex-1 flex-col gap-1 text-sm font-medium">
                Payment reference
                <input className="rounded-lg border border-slate-300 px-3 py-2" required maxLength={100}
                  value={reference} onChange={(event) => setReference(event.target.value)} />
              </label>
              <button className="rounded-lg bg-teal-800 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
                disabled={busy || !reference.trim()}>
                {busy ? "Working…" : "Submit for review"}
              </button>
            </form>}
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-lg font-semibold">Payment history</h2>
              <button className="text-sm font-medium text-teal-800 underline" type="button" onClick={() => void load()}>Refresh</button>
            </div>
            <div className="mt-3"><SubscriptionPayments payments={billing.payments} /></div>
            {hasMore && <button type="button" className="mt-2 text-sm text-teal-800 underline" disabled={busy} onClick={loadMore}>Load older payments</button>}
          </section>
        </>}
      </div>
    </main>
  );
}
