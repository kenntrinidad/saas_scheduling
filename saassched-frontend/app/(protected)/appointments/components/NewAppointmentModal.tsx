// app/appointments/components/NewAppointmentModal.tsx
"use client";

import { useEffect, useState } from "react";
import type { Staff, Service, Client, AvailabilitySlot } from "../types";
import { appointmentsApi } from "../api";
import { ApiError, apiFetch } from "@/lib/api";

const bookingDate = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Manila" });
const requestedTime = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Manila", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
});

interface NewAppointmentModalProps {
  open: boolean;
  onClose: () => void;
  onCreated: () => void;
  staff: Staff[];
  services: Service[];
  clients: Client[];
  bookingRequest?: { id: number; full_name: string; preferred_time: string; notes?: string | null };
}

function formatTimeLabel(hhmmss: string): string {
  // "09:00:00" -> "9:00 AM" — done manually since a bare "HH:MM:SS" string
  // isn't reliably parsed by `new Date(...)` across browsers.
  const [hStr, mStr] = hhmmss.split(":");
  const h = Number(hStr);
  const period = h >= 12 ? "PM" : "AM";
  const hour12 = h % 12 === 0 ? 12 : h % 12;
  return `${hour12}:${mStr} ${period}`;
}

export function NewAppointmentModal({ open, ...props }: NewAppointmentModalProps) {
  return open ? <AppointmentForm {...props} /> : null;
}

function AppointmentForm({
  onClose,
  onCreated,
  staff,
  services,
  clients,
  bookingRequest,
}: Omit<NewAppointmentModalProps, "open">) {
  const [clientId, setClientId] = useState<number | "">("");
  const [staffId, setStaffId] = useState<number | "">("");
  const [serviceId, setServiceId] = useState<number | "">("");
  const preferred = bookingRequest ? new Date(bookingRequest.preferred_time) : null;
  const preferredDate = preferred ? bookingDate.format(preferred) : null;
  const preferredSlot = preferred ? requestedTime.format(preferred) : null;
  const [date, setDate] = useState(() => preferredDate ?? bookingDate.format(new Date()));
  const [notes, setNotes] = useState("");

  const [availability, setAvailability] = useState<{ key: string; slots: AvailabilitySlot[]; error?: string } | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [chosenSlot, setChosenSlot] = useState<string | null>(null);
  const [usePreferredSlot, setUsePreferredSlot] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const availabilityKey = staffId && serviceId && date ? `${staffId}/${serviceId}/${date}/${refresh}` : null;
  const current = availability?.key === availabilityKey ? availability : null;
  const loadingSlots = availabilityKey !== null && current === null;
  const slots = current?.slots ?? [];
  const selectedSlot = chosenSlot ?? (
    usePreferredSlot && date === preferredDate && slots.some((slot) => slot.start === preferredSlot)
      ? preferredSlot : null
  );

  useEffect(() => {
    if (!availabilityKey || !staffId || !serviceId) return;
    const controller = new AbortController();
    appointmentsApi
      .getAvailability({ staff_id: staffId, service_id: serviceId, target_date: date }, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) {
          const unique = new Map(result.map((slot) => [slot.start, slot]));
          setAvailability({ key: availabilityKey, slots: [...unique.values()] });
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setAvailability({ key: availabilityKey, slots: [], error: "Couldn't load available times." });
        }
      });
    return () => controller.abort();
  }, [staffId, serviceId, date, availabilityKey]);

  const canSubmit = (bookingRequest || clientId) && staffId && serviceId && !submitting &&
    selectedSlot !== null && slots.some((slot) => slot.start === selectedSlot);

  function resetTimeSelection() {
    setChosenSlot(null);
    setError(null);
    setRefresh((value) => value + 1);
  }

  async function handleSubmit() {
    if (!canSubmit) return;
    setSubmitting(true);
    setError(null);
    try {
      const appointment_date = `${date}T${selectedSlot}+08:00`;
      if (bookingRequest) {
        await apiFetch(`/booking-requests/${bookingRequest.id}/approve`, {
          method: "POST",
          body: JSON.stringify({ staff_id: staffId, service_id: serviceId, appointment_date }),
        });
      } else {
        await appointmentsApi.createAppointment({
          client_id: Number(clientId), staff_id: Number(staffId),
          service_ids: [Number(serviceId)], appointment_date,
        });
      }
      onCreated();
      onClose();
    } catch (problem) {
      if (problem instanceof ApiError && problem.status === 409) {
        resetTimeSelection();
        setUsePreferredSlot(false);
        setError(problem.message);
      } else {
        setError("Couldn't save the appointment. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="fixed inset-0 bg-black/30 flex items-end justify-center p-0 z-50 sm:items-center sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="new-appt-title"
      onClick={() => { if (!submitting) onClose(); }}
    >
      <div
        className="bg-white rounded-t-xl shadow-xl w-full max-w-md max-h-[94dvh] overflow-y-auto sm:rounded-xl sm:max-h-[90vh]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-6 py-4 border-b border-neutral-200 flex items-center justify-between">
          <h2 id="new-appt-title" className="text-base font-semibold text-neutral-800">
            {bookingRequest ? "Approve booking and create appointment" : "New appointment"}
          </h2>
          <button
            onClick={onClose}
            disabled={submitting}
            aria-label="Close"
            className="flex size-11 items-center justify-center rounded-lg text-neutral-500 hover:bg-neutral-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#1D5F55]"
          >
            ×
          </button>
        </div>

        <div className="px-4 py-4 space-y-4 sm:px-6">
          <fieldset disabled={submitting} className="space-y-4">
            {bookingRequest ? (
              <div className="rounded-lg bg-neutral-50 p-3 text-sm text-neutral-700">
                <p className="font-semibold text-neutral-900">Client · {bookingRequest.full_name}</p>
                {preferredSlot && <p className="mt-1">Requested time · {preferredDate} at {formatTimeLabel(preferredSlot)}</p>}
                {bookingRequest.notes && <p className="mt-1 whitespace-pre-wrap break-words">{bookingRequest.notes}</p>}
              </div>
            ) : <Field label="Client">
              <select
                value={clientId}
                onChange={(e) => setClientId(e.target.value ? Number(e.target.value) : "")}
                className="w-full rounded-lg border border-neutral-300 bg-white text-neutral-900 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1D5F55]"
              >
                <option value="">Select a client</option>
                {clients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.full_name}
                  </option>
                ))}
              </select>
            </Field>}

            <Field label="Service">
              <select
                value={serviceId}
                onChange={(e) => {
                  setServiceId(e.target.value ? Number(e.target.value) : "");
                  resetTimeSelection();
                }}
                className="w-full rounded-lg border border-neutral-300 bg-white text-neutral-900 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1D5F55]"
              >
                <option value="">Select a service</option>
                {services
                  .filter((s) => s.is_active)
                  .map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} · {s.duration_minutes} min · ₱{s.price}
                    </option>
                  ))}
              </select>
            </Field>

            <Field label="Staff">
              <select
                value={staffId}
                onChange={(e) => {
                  setStaffId(e.target.value ? Number(e.target.value) : "");
                  resetTimeSelection();
                }}
                className="w-full rounded-lg border border-neutral-300 bg-white text-neutral-900 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1D5F55]"
              >
                <option value="">Select staff</option>
                {staff.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.full_name}
                  </option>
                ))}
              </select>
            </Field>

            <Field label="Date">
              <input
                type="date"
                value={date}
                onChange={(e) => {
                  setDate(e.target.value);
                  resetTimeSelection();
                }}
                className="w-full rounded-lg border border-neutral-300 bg-white text-neutral-900 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1D5F55]"
              />
            </Field>

            <Field label="Available times">
              {loadingSlots ? (
                <p className="text-sm text-neutral-500">Loading times…</p>
              ) : !staffId || !serviceId ? (
                <p className="text-sm text-neutral-400">Pick a service and staff member first.</p>
              ) : current?.error ? (
                <button type="button" onClick={resetTimeSelection} className="text-sm text-red-700 underline">
                  {current.error} Retry
                </button>
              ) : !date ? (
                <p className="text-sm text-neutral-500">Select a date to see available times.</p>
              ) : slots.length === 0 ? (
                <p className="text-sm text-neutral-500">No open slots on this date.</p>
              ) : (
                <div className="grid grid-cols-3 gap-2">
                  {slots.map((slot) => {
                    const active = selectedSlot === slot.start;
                    return (
                      <button
                        key={slot.start}
                        onClick={() => setChosenSlot(slot.start)}
                        className={`min-h-11 rounded-lg border px-2 py-2 text-sm transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#1D5F55] ${
                          active
                            ? "bg-[#1D5F55] border-[#1D5F55] text-white"
                            : "border-neutral-300 text-neutral-700 hover:border-[#1D5F55]"
                        }`}
                      >
                        {formatTimeLabel(slot.start)}
                        {date === preferredDate && slot.start === preferredSlot && <span className="block text-[10px]">Requested</span>}
                      </button>
                    );
                  })}
                </div>
              )}
            </Field>

            {!bookingRequest && <Field label="Notes (optional)">
              <textarea
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                rows={2}
                className="w-full rounded-lg border border-neutral-300 bg-white text-neutral-900 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1D5F55]"
                placeholder="Anything staff should know before the appointment"
              />
              <span className="block text-xs text-amber-700 mt-1">
                Notes aren&apos;t saved yet.
              </span>
            </Field>}
          </fieldset>

          {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        </div>

        <div className="px-6 py-4 border-t border-neutral-200 flex justify-end gap-2">
          <button
            onClick={onClose}
            disabled={submitting}
            className="px-4 py-2 text-sm font-medium text-neutral-600 hover:text-neutral-800"
          >
            Cancel
          </button>
          <button
            onClick={handleSubmit}
            disabled={!canSubmit}
            className="px-4 py-2 rounded-lg text-sm font-medium text-white bg-[#1D5F55] hover:bg-[#164A42] disabled:opacity-40 disabled:cursor-not-allowed transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1D5F55]"
          >
            {submitting ? "Booking…" : bookingRequest ? "Approve and book" : "Book appointment"}
          </button>
        </div>
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="block text-xs font-medium text-neutral-500 mb-1">{label}</span>
      {children}
    </label>
  );
}
