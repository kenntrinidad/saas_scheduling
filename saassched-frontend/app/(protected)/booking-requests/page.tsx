"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ApiError, apiFetch } from "@/lib/api";
import { useAccount } from "@/components/AuthGuard";
import BookingContactDetails from "@/components/BookingContactDetails";
import { appointmentsApi } from "../appointments/api";
import { NewAppointmentModal } from "../appointments/components/NewAppointmentModal";
import type { Staff, Service } from "../appointments/types";

type RequestStatus = "pending" | "approved" | "rejected";

interface BookingRequest {
  id: number;
  full_name: string;
  phone?: string | null;
  email?: string | null;
  preferred_time: string;
  notes?: string | null;
  status: RequestStatus;
  created_at?: string | null;
}

export default function BookingRequestsPage() {
  const router = useRouter();
  const [items, setItems] = useState<BookingRequest[]>([]);
  const [status, setStatus] = useState<RequestStatus | "">("pending");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [actingId, setActingId] = useState<number | null>(null);
  const [revision, setRevision] = useState(0);
  const [approval, setApproval] = useState<{ request: BookingRequest; staff: Staff[]; services: Service[] } | null>(null);
  const workspace = useAccount()?.workspace;

  const reportError = useCallback((problem: unknown, fallback: string) => {
    if (problem instanceof ApiError && problem.status === 401) {
      localStorage.removeItem("token");
      router.replace("/login");
    }
    setError(problem instanceof Error ? problem.message : fallback);
  }, [router]);

  useEffect(() => {
    const controller = new AbortController();
    const qs = status ? `?status=${status}` : "";
    apiFetch<BookingRequest[]>(`/booking-requests${qs}`, { signal: controller.signal, cache: "no-store" })
      .then((data) => { if (!controller.signal.aborted) setItems(data); })
      .catch((problem) => { if (!controller.signal.aborted) reportError(problem, "Failed to load requests"); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [status, revision, reportError]);

  async function openApproval(request: BookingRequest) {
    setActingId(request.id);
    setError(null);
    setNotice("");
    try {
      const [staff, services] = await Promise.all([appointmentsApi.listStaff(), appointmentsApi.listServices()]);
      const activeStaff = staff.filter((member) => member.is_active !== false);
      const activeServices = services.filter((service) => service.is_active);
      if (!activeStaff.length || !activeServices.length) {
        setError("Add an active staff member and service before approving a request.");
        return;
      }
      setApproval({ request, staff: activeStaff, services: activeServices });
    } catch (problem) {
      reportError(problem, "Could not load staff and services.");
    } finally {
      setActingId(null);
    }
  }

  async function rejectRequest(id: number) {
    setActingId(id);
    setError(null);
    setNotice("");
    try {
      await apiFetch(`/booking-requests/${id}/reject`, { method: "POST" });
      setLoading(true);
      setRevision((current) => current + 1);
    } catch (problem) {
      reportError(problem, "Failed to review the booking request");
    } finally {
      setActingId(null);
    }
  }

  return (
    <div className="bg-[#FAFAF8] min-h-full">
      <div className="mx-auto max-w-3xl px-4 py-6 sm:px-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-2xl font-bold text-neutral-900">Booking Requests</h1>
            <p className="mt-1 text-sm text-neutral-500">
              Review customer appointment requests from the public form.
            </p>
            {workspace && (
              <Link href={`/book/${workspace.slug}`} className="mt-2 inline-block text-sm font-medium text-teal-700 underline">
                Open your public booking page
              </Link>
            )}
          </div>
          <select
            value={status}
            onChange={(e) => {
              setLoading(true);
              setError(null);
              setStatus(e.target.value as RequestStatus | "");
            }}
            className="rounded-lg border border-neutral-300 bg-white px-3 py-2 text-sm"
          >
            <option value="pending">Pending</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
            <option value="">All</option>
          </select>
        </div>
        {workspace && (
          <section className="mt-4 space-y-1 rounded-lg border border-neutral-200 bg-white p-4">
            <h2 className="text-sm font-semibold text-neutral-900">Public booking contact</h2>
            <BookingContactDetails {...workspace} />
            <Link href="/profile#booking-contact" className="text-sm font-medium text-teal-700 underline">
              {workspace.booking_contact_phone || workspace.booking_contact_email ? "Edit inquiry details" : "Add inquiry details"}
            </Link>
          </section>
        )}

        {error && (
          <div className="mt-4 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
        )}
        {notice && <div role="status" className="mt-4 rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {notice} <Link href="/appointments" className="font-medium underline">Open appointments</Link>
        </div>}

        <div className="mt-6 space-y-3">
          {loading ? (
            <p className="text-sm text-neutral-500">Loading…</p>
          ) : items.length === 0 ? (
            <div className="rounded-xl border border-neutral-200 bg-white px-6 py-12 text-center text-sm text-neutral-500">
              No requests in this filter.
            </div>
          ) : (
            items.map((r) => (
              <div
                key={r.id}
                className="rounded-xl border border-neutral-200 bg-white p-4 sm:p-5"
              >
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-base font-semibold text-neutral-900">{r.full_name}</h2>
                      <StatusBadge status={r.status} />
                    </div>
                    <p className="mt-1 text-sm text-neutral-600">
                      {formatDateTime(r.preferred_time)}
                    </p>
                    <div className="mt-2 space-y-0.5 text-sm text-neutral-500">
                      {r.phone && <p>Phone: {r.phone}</p>}
                      {r.email && <p>Email: {r.email}</p>}
                      {r.notes && <p className="text-neutral-700">Notes: {r.notes}</p>}
                    </div>
                  </div>

                  {r.status === "pending" && (
                    <div className="flex shrink-0 gap-2">
                      <button
                        onClick={() => openApproval(r)}
                        disabled={actingId !== null}
                        className="rounded-lg bg-[#1D5F55] px-3 py-1.5 text-sm font-medium text-white hover:bg-[#164A42] disabled:opacity-50"
                      >
                        Approve
                      </button>
                      <button
                        onClick={() => rejectRequest(r.id)}
                        disabled={actingId !== null}
                        className="rounded-lg border border-neutral-300 px-3 py-1.5 text-sm font-medium text-neutral-700 hover:bg-neutral-50 disabled:opacity-50"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </div>
      {approval && <NewAppointmentModal
        open staff={approval.staff} services={approval.services} clients={[]} bookingRequest={approval.request}
        onClose={() => setApproval(null)}
        onCreated={() => {
          setNotice(`Appointment created for ${approval.request.full_name}.`);
          setLoading(true);
          setRevision((current) => current + 1);
        }}
      />}
    </div>
  );
}

function StatusBadge({ status }: { status: RequestStatus }) {
  const styles =
    status === "pending"
      ? "bg-amber-50 text-amber-800"
      : status === "approved"
        ? "bg-emerald-50 text-emerald-800"
        : "bg-neutral-100 text-neutral-600";
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium capitalize ${styles}`}>
      {status}
    </span>
  );
}

function formatDateTime(iso: string) {
  try {
    return new Date(iso).toLocaleString("en-PH", {
      timeZone: "Asia/Manila",
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return iso;
  }
}
