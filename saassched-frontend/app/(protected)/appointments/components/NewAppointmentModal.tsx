// app/appointments/components/NewAppointmentModal.tsx
"use client";

import { useEffect, useState } from "react";
import type { Staff, Service, Client, AvailabilitySlot } from "../types";
import { appointmentsApi } from "../api";
import { ApiError } from "@/lib/api";

interface NewAppointmentModalProps {
  open: boolean;
  onClose: () => void;
  onCreated: () => void;
  staff: Staff[];
  services: Service[];
  clients: Client[];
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
}: Omit<NewAppointmentModalProps, "open">) {
  const [clientId, setClientId] = useState<number | "">("");
  const [staffId, setStaffId] = useState<number | "">("");
  const [serviceId, setServiceId] = useState<number | "">("");
  const [date, setDate] = useState(() => new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Manila" }).format(new Date()));
  const [notes, setNotes] = useState("");

  const [availability, setAvailability] = useState<{ key: string; slots: AvailabilitySlot[]; error?: string } | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [selectedSlot, setSelectedSlot] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const availabilityKey = staffId && serviceId && date ? `${staffId}/${serviceId}/${date}/${refresh}` : null;
  const current = availability?.key === availabilityKey ? availability : null;
  const loadingSlots = availabilityKey !== null && current === null;
  const slots = current?.slots ?? [];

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

  const canSubmit = clientId && staffId && serviceId && !submitting && selectedSlot !== null && slots.some((slot) => slot.start === selectedSlot);

  function resetTimeSelection() {
    setSelectedSlot(null);
    setError(null);
    setRefresh((value) => value + 1);
  }

  async function handleSubmit() {
    if (!canSubmit) return;
    setSubmitting(true);
    setError(null);
    try {
      await appointmentsApi.createAppointment({
        client_id: Number(clientId),
        staff_id: Number(staffId),
        service_ids: [Number(serviceId)],
        // The API gives back bare times ("09:00:00"), not dated timestamps —
        // combine with the picked date ourselves before submitting. Field
        // name confirmed from app/schemas/appointment.py: `appointment_date`.
        appointment_date: `${date}T${selectedSlot}+08:00`,
      });
      onCreated();
      onClose();
    } catch (problem) {
      if (problem instanceof ApiError && problem.status === 409) {
        resetTimeSelection();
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
      onClick={onClose}
    >
      <div
        className="bg-white rounded-t-xl shadow-xl w-full max-w-md max-h-[94dvh] overflow-y-auto sm:rounded-xl sm:max-h-[90vh]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-6 py-4 border-b border-neutral-200 flex items-center justify-between">
          <h2 id="new-appt-title" className="text-base font-semibold text-neutral-800">
            New appointment
          </h2>
          <button
            onClick={onClose}
            aria-label="Close"
            className="flex size-11 items-center justify-center rounded-lg text-neutral-500 hover:bg-neutral-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#1D5F55]"
          >
            ×
          </button>
        </div>

        <div className="px-4 py-4 space-y-4 sm:px-6">
          <fieldset disabled={submitting} className="space-y-4">
            <Field label="Client">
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
            </Field>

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
                        onClick={() => setSelectedSlot(slot.start)}
                        className={`min-h-11 rounded-lg border px-2 py-2 text-sm transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#1D5F55] ${
                          active
                            ? "bg-[#1D5F55] border-[#1D5F55] text-white"
                            : "border-neutral-300 text-neutral-700 hover:border-[#1D5F55]"
                        }`}
                      >
                        {formatTimeLabel(slot.start)}
                      </button>
                    );
                  })}
                </div>
              )}
            </Field>

            <Field label="Notes (optional)">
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
            </Field>
          </fieldset>

          {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        </div>

        <div className="px-6 py-4 border-t border-neutral-200 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="px-4 py-2 text-sm font-medium text-neutral-600 hover:text-neutral-800"
          >
            Cancel
          </button>
          <button
            onClick={handleSubmit}
            disabled={!canSubmit}
            className="px-4 py-2 rounded-lg text-sm font-medium text-white bg-[#1D5F55] hover:bg-[#164A42] disabled:opacity-40 disabled:cursor-not-allowed transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1D5F55]"
          >
            {submitting ? "Booking…" : "Book appointment"}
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
