"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import AuthGuard, { SignOut, useAccount } from "@/components/AuthGuard";
import SubscriptionPayments from "@/components/SubscriptionPayments";
import { apiFetch } from "@/lib/api";
import { accessLabels, displayDate, displayMoney, periodEndLabel, statusModeLabel, type DeletionStatus, type SubscriptionPayment, type SupportRequest, type WorkspaceAccess } from "@/lib/subscriptions";

type Workspace = {
  id: number;
  name: string;
  owner_email: string;
  status: string;
  access: WorkspaceAccess;
  pending_payments: number;
};

type AuditEntry = {
  actor_id: number | string;
  action: string;
  reason: string;
  created_at: string;
};

type Action =
  | { kind: "confirm" | "reject"; payment: SubscriptionPayment }
  | { kind: "trial" | "status" }
  | { kind: "approveSupport" | "rejectSupport"; request: SupportRequest }
  | { kind: "setHold" | "clearHold" };

const actionLabels: Record<Action["kind"], string> = {
  confirm: "Confirm payment",
  reject: "Reject payment",
  trial: "Grant trial",
  status: "Change workspace status",
  approveSupport: "Approve support request",
  rejectSupport: "Reject support request",
  setHold: "Place deletion hold",
  clearHold: "Release deletion hold",
};

const manualStatuses = {
  automatic: "Follow billing dates",
  active: "Active",
  past_due: "Past due",
  suspended: "Suspended · Recoverable",
  archived: "Archived",
  terminated: "Terminated",
};

type ManualStatus = keyof typeof manualStatuses;

const auditLabels: Record<string, string> = {
  payment_confirmed: "Payment confirmed",
  payment_rejected: "Payment rejected",
  trial_granted: "Trial granted",
  workspace_suspended: "Workspace suspended",
  workspace_active: "Workspace restored",
};

const linkStyle = "text-sm font-medium text-teal-800 underline underline-offset-2";
const inputStyle = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm";
const buttonStyle = "rounded-lg bg-teal-800 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50";

function message(problem: unknown) {
  return problem instanceof Error ? problem.message : "Something went wrong. Try again.";
}

export default function AdminPage() {
  return <AuthGuard mode="admin"><AdminContent /></AuthGuard>;
}

function AdminContent() {
  const account = useAccount();
  const [searchDraft, setSearchDraft] = useState("");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [items, setItems] = useState<Workspace[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [selected, setSelected] = useState<Workspace | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback((signal?: AbortSignal) => (
      apiFetch<{ items: Workspace[]; has_more: boolean }>(
        `/admin/workspaces?q=${encodeURIComponent(query)}&offset=${offset}`, { signal, cache: "no-store" },
      ).then((result) => {
        if (signal?.aborted) return;
        setItems(result.items);
        setHasMore(result.has_more);
        setError("");
        setSelected((current) => result.items.find((item) => item.id === current?.id) ?? null);
      }).catch((problem) => {
        if (!signal?.aborted) setError(message(problem));
      }).finally(() => {
        if (!signal?.aborted) setLoading(false);
      })
  ), [offset, query]);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const nextQuery = searchDraft.trim();
    setLoading(true);
    if (nextQuery === query && offset === 0) {
      void load();
    } else {
      setQuery(nextQuery);
      setOffset(0);
    }
  }

  function changePage(nextOffset: number) {
    setLoading(true);
    setOffset(nextOffset);
  }

  return (
    <main className="min-h-screen bg-[#FAFAF8] px-4 py-8 text-slate-900 sm:py-12">
      <div className="mx-auto max-w-6xl space-y-6">
        <header className="flex flex-wrap items-center justify-between gap-4">
          <h1 className="text-3xl font-semibold tracking-tight">Platform Admin</h1>
          <nav className="flex flex-wrap gap-4">
            {account?.workspace_access?.allowed && <Link href="/" className={linkStyle}>Workspace</Link>}
            {account?.is_owner && <Link href="/billing" className={linkStyle}>My billing</Link>}
            <SignOut className={linkStyle} />
            <Link href="/profile" className={linkStyle}>Account settings</Link>
          </nav>
        </header>

        <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <h2 className="text-lg font-semibold">Businesses</h2>
            <form onSubmit={search} className="mt-3 flex gap-2">
              <input aria-label="Business name or owner email" placeholder="Business name or owner email"
                className={inputStyle} value={searchDraft} maxLength={200}
                onChange={(event) => setSearchDraft(event.target.value)} />
              <button className={buttonStyle} disabled={loading}>Search</button>
            </form>
            {error && <p role="alert" className="mt-3 text-sm text-rose-800">{error}</p>}
            {loading && <p role="status" className="mt-3 text-sm text-slate-600">Loading businesses…</p>}
            {!loading && !items.length && !error && <p className="mt-3 text-sm text-slate-600">No businesses match your search.</p>}
            <ul className="mt-4 space-y-2">
              {items.map((workspace) => (
                <li key={workspace.id}>
                  <button type="button" aria-pressed={selected?.id === workspace.id}
                    className="w-full rounded-lg border border-slate-200 p-3 text-left hover:bg-slate-50 aria-pressed:border-teal-700 aria-pressed:bg-teal-50"
                    onClick={() => setSelected(workspace)}>
                    <span className="block break-words font-semibold">{workspace.name}</span>
                    <span className="block break-all text-sm text-slate-600">{workspace.owner_email}</span>
                    <span className="mt-1 block text-sm text-teal-900">
                      {accessLabels[workspace.access.state] ?? workspace.access.state}
                      {" · "}{statusModeLabel(workspace.access)}
                      {workspace.pending_payments > 0 && ` · ${workspace.pending_payments} awaiting review`}
                    </span>
                    {workspace.access.period_end && <span className="mt-1 block text-xs text-slate-600">{periodEndLabel(workspace.access)} {displayDate(workspace.access.period_end)}</span>}
                  </button>
                </li>
              ))}
            </ul>
            {(offset > 0 || hasMore) && <div className="mt-4 flex justify-between">
              <button className={linkStyle} disabled={loading || offset === 0} onClick={() => changePage(offset - 20)}>Previous</button>
              <button className={linkStyle} disabled={loading || !hasMore} onClick={() => changePage(offset + 20)}>Next</button>
            </div>}
          </section>

          {selected
            ? <WorkspaceDetails key={selected.id} workspace={selected} onChange={load} />
            : <p className="rounded-xl border border-dashed border-slate-300 p-6 text-sm text-slate-600">
              Select a business to review payments or manage access.
            </p>}
        </div>
      </div>
    </main>
  );
}

function WorkspaceDetails({ workspace, onChange }: { workspace: Workspace; onChange: () => Promise<void> }) {
  const path = `/admin/workspaces/${workspace.id}`;
  const [payments, setPayments] = useState<SubscriptionPayment[]>([]);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [paymentMore, setPaymentMore] = useState(false);
  const [auditMore, setAuditMore] = useState(false);
  const [action, setAction] = useState<Action | null>(null);
  const [reason, setReason] = useState("");
  const [date, setDate] = useState("");
  const [manualStatus, setManualStatus] = useState<ManualStatus>("automatic");
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [support, setSupport] = useState<SupportRequest[]>([]);
  const [deletion, setDeletion] = useState<DeletionStatus | null>(null);
  const [lifecycle, setLifecycle] = useState<{
    id: number; kind: string; effective_at: string; detail: { outcome?: string };
  }[]>([]);
  const recovery = support.find((request) => request.kind === "recovery" && request.status === "approved");

  const load = useCallback((signal?: AbortSignal) => (
    Promise.all([
      apiFetch<SubscriptionPayment[]>(`${path}/payments`, { signal, cache: "no-store" }),
      apiFetch<AuditEntry[]>(`${path}/audit`, { signal, cache: "no-store" }),
      apiFetch<SupportRequest[]>(`${path}/support`, { signal, cache: "no-store" }),
      apiFetch<DeletionStatus | null>(`${path}/deletion`, { signal, cache: "no-store" }),
      apiFetch<typeof lifecycle>(`${path}/lifecycle`, { signal, cache: "no-store" }),
    ]).then(([nextPayments, nextAudit, nextSupport, nextDeletion, nextLifecycle]) => {
      if (signal?.aborted) return;
      setPayments(nextPayments);
      setAudit(nextAudit);
      setSupport(nextSupport);
      setDeletion(nextDeletion);
      setLifecycle(nextLifecycle);
      setPaymentMore(nextPayments.length === 20);
      setAuditMore(nextAudit.length === 20);
      setReady(true);
    })
  ), [path]);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal).catch((problem) => {
      if (!controller.signal.aborted) setError(message(problem));
    });
    return () => controller.abort();
  }, [load]);

  function begin(next: Action) {
    setAction(next);
    setReason("");
    setManualStatus("automatic");
    setDate(next.kind === "confirm" ? new Date().toISOString().slice(0, 10) : "");
    setNotice("");
    setError("");
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!action) return;
    setBusy(true);
    setError("");
    try {
      if (action.kind === "confirm" || action.kind === "reject") {
        await apiFetch(`${path}/payments/${action.payment.id}/${action.kind}`, {
          method: "POST", body: JSON.stringify(action.kind === "confirm"
            ? { paid_on: date, support_request_id: recovery?.id } : { reason }),
        });
      } else if (action.kind === "trial") {
        await apiFetch(`${path}/trial`, {
          method: "POST", body: JSON.stringify({ period_end: new Date(date).toISOString(), reason }),
        });
      } else if (action.kind === "approveSupport" || action.kind === "rejectSupport") {
        await apiFetch(`${path}/support/${action.request.id}`, {
          method: "PATCH", body: JSON.stringify({ approve: action.kind === "approveSupport", reason }),
        });
      } else if (action.kind === "setHold" || action.kind === "clearHold") {
        await apiFetch(`${path}/deletion`, {
          method: "PATCH", body: JSON.stringify({ held: action.kind === "setHold", reason }),
        });
      } else {
        await apiFetch(`${path}/status`, {
          method: "PATCH", body: JSON.stringify({ status: manualStatus, reason }),
        });
      }
      setAction(null);
      setNotice("Change recorded.");
      await Promise.all([load(), onChange()]);
    } catch (problem) {
      setError(message(problem));
    } finally {
      setBusy(false);
    }
  }

  async function loadOlder(section: "payments" | "audit") {
    setBusy(true);
    setError("");
    try {
      if (section === "payments") {
        const page = await apiFetch<SubscriptionPayment[]>(`${path}/payments?offset=${payments.length}`);
        setPayments([...payments, ...page]);
        setPaymentMore(page.length === 20);
      } else {
        const page = await apiFetch<AuditEntry[]>(`${path}/audit?offset=${audit.length}`);
        setAudit([...audit, ...page]);
        setAuditMore(page.length === 20);
      }
    } catch (problem) {
      setError(message(problem));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="space-y-5 rounded-xl border border-slate-200 bg-white p-5">
      <header>
        <h2 className="break-words text-lg font-semibold">{workspace.name}</h2>
        <p className="break-all text-sm text-slate-600">{workspace.owner_email}</p>
        <p className="mt-2 text-sm">{accessLabels[workspace.access.state] ?? workspace.access.state} · {statusModeLabel(workspace.access)}</p>
        {workspace.access.suspension_at && <p className="mt-1 text-sm text-slate-600">
          Suspension {displayDate(workspace.access.suspension_at)} · Archive {displayDate(workspace.access.archive_at)} · Termination {displayDate(workspace.access.termination_at)}
        </p>}
      </header>

      <div className="flex flex-wrap gap-4">
        {["pending", "legacy", "trial", "expired"].includes(workspace.access.state) && <button type="button"
          className={linkStyle} disabled={busy} onClick={() => begin({ kind: "trial" })}>Grant trial</button>}
        {workspace.access.state !== "terminated" && <button type="button" className={linkStyle}
          disabled={busy} onClick={() => begin({ kind: "status" })}>Change workspace status</button>}
      </div>
      {notice && <p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">{notice}</p>}
      {error && <p role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-800">{error}</p>}

      {action && <form onSubmit={save} className="space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-4">
        <h3 className="font-semibold">{actionLabels[action.kind]}</h3>
        {action.kind === "status" && <>
          <label className="block space-y-1 text-sm font-medium">
            <span>Status</span>
            <select className={inputStyle} value={manualStatus}
              onChange={(event) => setManualStatus(event.target.value as ManualStatus)}>
              {Object.entries(manualStatuses).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          {manualStatus === "active" && <p className="text-sm">Requires valid paid, trial, or rollout access.</p>}
          {manualStatus === "past_due" && <p className="text-sm">Starts a seven-day payment grace period with normal access.</p>}
          {manualStatus === "suspended" && <p className="text-sm">Blocks bookings and edits. The owner can view and export records during the 30-day recovery window.</p>}
          {manualStatus === "archived" && <p className="text-sm">Recovery and exports require support approval during the 30-day archive window.</p>}
          {manualStatus === "terminated" && <p className="text-sm text-rose-800">Ends access and schedules data deletion under the retention policy. This status cannot be reversed.</p>}
        </>}
        {action.kind === "confirm" && <p className="break-words text-sm text-slate-700">
          Verify that {displayMoney(action.payment.amount, action.payment.currency)} was received for {action.payment.reference}.
        </p>}
        {action.kind === "approveSupport" && <p className="text-sm text-slate-700">
          Verify the business owner’s identity and document the verification before approving this request.
        </p>}
        {(action.kind === "confirm" || action.kind === "trial") && (
          <label className="block space-y-1 text-sm font-medium">
            <span>{action.kind === "confirm" ? "Payment date" : "Trial ends (your local time)"}</span>
            <input type={action.kind === "confirm" ? "date" : "datetime-local"} className={inputStyle} required
              value={date} onChange={(event) => setDate(event.target.value)} />
          </label>
        )}
        {action.kind !== "confirm" && <label className="block space-y-1 text-sm font-medium">
          <span>Reason</span>
          <textarea className={inputStyle} required maxLength={500} rows={2}
            value={reason} onChange={(event) => setReason(event.target.value)} />
        </label>}
        <div className="flex items-center gap-3">
          <button className={buttonStyle} disabled={busy}>{busy ? "Saving…" : actionLabels[action.kind]}</button>
          <button type="button" className={linkStyle} disabled={busy} onClick={() => setAction(null)}>Cancel</button>
        </div>
      </form>}

      {!ready && !error && <p role="status" className="text-sm text-slate-600">Loading workspace history…</p>}
      {ready && <>
        {(deletion || workspace.access.state === "terminated") && <section className="space-y-2 border-t border-slate-200 pt-4">
          <h3 className="font-semibold">Data deletion</h3>
          {deletion ? <>
            <p className="text-sm capitalize">{deletion.outcome.replaceAll("_", " ")} · {displayDate(deletion.completed_at ?? deletion.eligible_at)}</p>
            {deletion.hold_reason && <p className="text-sm">{deletion.hold_reason}</p>}
            {!deletion.completed_at && <button type="button" className={linkStyle} disabled={busy}
              onClick={() => begin({ kind: deletion.hold_reason ? "clearHold" : "setHold" })}>
              {deletion.hold_reason ? "Release hold" : "Place hold"}
            </button>}
          </> : <p className="text-sm">Waiting for deletion scheduling.</p>}
        </section>}
        {support.length > 0 && <section className="space-y-3 border-t border-slate-200 pt-4">
          <h3 className="font-semibold">Support requests</h3>
          {support.map((request) => <div className="flex flex-wrap items-center gap-3" key={request.id}>
            <p className="text-sm capitalize">{request.kind} · {request.status} · {displayDate(request.created_at)}</p>
            {request.status === "open" && workspace.access.state === "archived" && <>
              <button type="button" className={linkStyle} disabled={busy} onClick={() => begin({ kind: "approveSupport", request })}>Approve</button>
              <button type="button" className={linkStyle} disabled={busy} onClick={() => begin({ kind: "rejectSupport", request })}>Reject</button>
            </>}
          </div>)}
        </section>}
        {lifecycle.length > 0 && <section className="space-y-2 border-t border-slate-200 pt-4">
          <h3 className="font-semibold">Subscription activity</h3>
          <ul className="space-y-2 text-sm">
            {lifecycle.map((event) => <li key={event.id}>{accessLabels[event.kind] ?? event.kind.replaceAll("_", " ")}
              {event.detail.outcome && ` · ${event.detail.outcome}`} · {displayDate(event.effective_at)}</li>)}
          </ul>
        </section>}
        <section className="border-t border-slate-200 pt-4">
          <h3 className="font-semibold">Payment history</h3>
          <SubscriptionPayments payments={payments} actions={(payment) => payment.state === "pending" && (
            <div className="flex flex-wrap gap-4">
              {(workspace.access.can_renew || (workspace.access.state === "archived" && recovery)) &&
                <button type="button" className={linkStyle} disabled={busy} onClick={() => begin({ kind: "confirm", payment })}>Review and confirm</button>}
              <button type="button" className={linkStyle} disabled={busy} onClick={() => begin({ kind: "reject", payment })}>Reject</button>
            </div>
          )} />
          {paymentMore && <button type="button" className={linkStyle} disabled={busy} onClick={() => void loadOlder("payments")}>Load older payments</button>}
        </section>
        <section className="border-t border-slate-200 pt-4">
          <h3 className="font-semibold">Admin activity</h3>
          {!audit.length && <p className="mt-2 text-sm text-slate-600">No changes recorded.</p>}
          <ul className="divide-y divide-slate-200">
            {audit.map((entry, index) => (
              <li key={`${entry.created_at}-${index}`} className="space-y-1 py-3 text-sm">
                <p className="font-medium">{auditLabels[entry.action] ?? entry.action}</p>
                <p className="break-words text-slate-700">{entry.reason}</p>
                <p className="text-xs text-slate-600">{displayDate(entry.created_at)} · Admin #{entry.actor_id}</p>
              </li>
            ))}
          </ul>
          {auditMore && <button type="button" className={linkStyle} disabled={busy} onClick={() => void loadOlder("audit")}>Load older activity</button>}
        </section>
      </>}
    </section>
  );
}
