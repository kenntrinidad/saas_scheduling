"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import AuthGuard, { SignOut, useAccount } from "@/components/AuthGuard";
import SubscriptionPayments from "@/components/SubscriptionPayments";
import RestrictedRecords from "@/components/RestrictedRecords";
import { apiDownload, apiFetch } from "@/lib/api";
import { accessLabels, displayDate, displayMoney, periodEndLabel, statusModeLabel, type SubscriptionPayment, type SupportRequest, type WorkspaceAccess } from "@/lib/subscriptions";

type Billing = {
  access: WorkspaceAccess;
  plan: { name: string; monthly_amount: string | null; currency: string; payment_instructions: string };
  support_email: string | null;
  payments: SubscriptionPayment[];
};

function reasonMessage(access: WorkspaceAccess) {
  if (access.state === "past_due") return `Pay before ${displayDate(access.suspension_at)} to avoid suspension.`;
  if (access.state === "suspended") return access.reason === "workspace_suspended"
    ? "You can view and export existing records. Contact support to ask about restoring workspace access."
    : `Renew before ${displayDate(access.archive_at)} to reopen your workspace. Until then, you can view and export existing records.`;
  if (access.state === "archived") return `Request support for recovery or export before ${displayDate(access.termination_at)}.`;
  if (access.state === "terminated") return "This workspace has terminated. Contact support with questions about your account or payment.";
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
  const [support, setSupport] = useState<SupportRequest[]>([]);
  const accountState = account?.workspace_access?.state;
  const accountReason = account?.workspace_access?.reason;
  const accountStatusMode = account?.workspace_access?.status_mode;
  const accountPeriodEnd = account?.workspace_access?.period_end;
  const accountSuspensionAt = account?.workspace_access?.suspension_at;

  const load = useCallback((signal?: AbortSignal) => (
    apiFetch<Billing>("/billing", { signal, cache: "no-store" }).then(async (data) => {
      const requests = data.access.can_request_support
        ? await apiFetch<SupportRequest[]>("/billing/support", { signal, cache: "no-store" }) : [];
      if (signal?.aborted) return;
      setBilling(data);
      setSupport(requests);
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
  }, [load, accountState, accountReason, accountStatusMode, accountPeriodEnd, accountSuspensionAt]);

  const recovery = support.find((request) => request.kind === "recovery" && request.status === "approved");
  const approvedExport = support.find((request) => request.kind === "export" && request.status === "approved");

  async function handleRecords(action: "download" | "recovery" | "export") {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      if (action === "download") {
        const query = approvedExport ? `?request_id=${approvedExport.id}` : "";
        const file = await apiDownload(`/billing/export${query}`, { method: "POST", cache: "no-store" });
        const url = URL.createObjectURL(file);
        const link = document.createElement("a");
        link.href = url;
        link.download = "workspace-records.xlsx";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        setNotice("The workspace export is ready in your downloads.");
      } else {
        await apiFetch("/billing/support", { method: "POST", body: JSON.stringify({ kind: action }) });
        setNotice("Support request submitted.");
      }
      await load();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "The request could not be completed.");
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await apiFetch<SubscriptionPayment>("/billing/payments", {
        method: "POST", body: JSON.stringify({ reference, support_request_id: recovery?.id }),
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
  const canPay = billing?.access.can_renew || recovery;
  const canSubmit = canPay && billing?.plan.monthly_amount && billing.plan.payment_instructions.trim() && !pending;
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
            <Link href="/profile" className="underline">Account settings</Link>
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
                <p className="text-sm font-semibold text-teal-800" aria-live="polite">Current status · {pending && billing.access.state === "pending"
                  ? "Payment awaiting review" : accessLabels[billing.access.state]}</p>
                <p className="mt-1 text-sm text-slate-600">{statusModeLabel(billing.access)}</p>
                {billing.access.period_end && <p className="mt-1 text-sm text-slate-600">{periodEndLabel(billing.access)} {displayDate(billing.access.period_end)}</p>}
              </div>
            </div>
            {reasonMessage(billing.access) && <p className="mt-4 text-sm text-slate-700">{reasonMessage(billing.access)}</p>}
            {billing.support_email && <a href={`mailto:${billing.support_email}`} className="mt-3 inline-block text-sm font-medium text-teal-800 underline">
              Contact support
            </a>}
          </section>

          {billing.access.can_read && <RestrictedRecords />}
          {(billing.access.can_export || billing.access.can_request_support) && (
            <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
              <h2 className="text-lg font-semibold">{billing.access.can_request_support ? "Support requests" : "Data export"}</h2>
              {billing.access.can_request_support && <>
                {support.map((request) => <p className="text-sm capitalize" key={request.id}>{request.kind} request · {request.status}</p>)}
                <div className="flex flex-wrap gap-4">
                  {(["recovery", "export"] as const).map((kind) =>
                    !support.some((request) => request.kind === kind && ["open", "approved"].includes(request.status)) &&
                    <button type="button" className="text-sm font-medium text-teal-800 underline" key={kind}
                      disabled={busy} onClick={() => void handleRecords(kind)}>Request {kind}</button>)}
                </div>
              </>}
              {(billing.access.can_export || approvedExport) && <button type="button"
                className="rounded-lg bg-teal-800 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
                disabled={busy} onClick={() => void handleRecords("download")}>Download Excel workbook</button>}
            </section>
          )}

          {canPay && <section className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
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
          </section>}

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
