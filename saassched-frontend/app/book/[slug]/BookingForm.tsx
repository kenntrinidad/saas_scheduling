"use client";

import { useEffect, useState } from "react";

import { API_BASE } from "@/lib/api-base";
import BookingContactDetails from "@/components/BookingContactDetails";
import type { BookingWorkspace } from "@/lib/subscriptions";

const preferredTimes = Array.from({ length: 48 }, (_, index) => {
  const hour = Math.floor(index / 2);
  const minute = index % 2 === 0 ? "00" : "30";
  return {
    value: `${String(hour).padStart(2, "0")}:${minute}`,
    label: `${hour % 12 || 12}:${minute} ${hour < 12 ? "AM" : "PM"}`,
  };
});

export default function BookingForm({ slug }: { slug: string }) {
  const bookingPath = `${API_BASE}/public/${encodeURIComponent(slug)}`;
  const [workspace, setWorkspace] = useState<BookingWorkspace | null>(null);
  const businessName = workspace?.name;
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [date, setDate] = useState("");
  const [time, setTime] = useState("");
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [success, setSuccess] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    async function loadWorkspace() {
      try {
        const response = await fetch(`${bookingPath}/booking`, { signal: controller.signal });
        if (!response.ok) throw new Error();
        setWorkspace(await response.json());
      } catch {
        if (!controller.signal.aborted) setError("This booking page is unavailable.");
      }
    }
    loadWorkspace();
    return () => controller.abort();
  }, [bookingPath]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setSuccess(false);

    const preferred_time = `${date}T${time}:00+08:00`;

    try {
      const res = await fetch(`${bookingPath}/booking-requests`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          full_name: fullName,
          phone: phone || null,
          email: email || null,
          preferred_time,
          notes: notes || null,
        }),
      });

      if (!res.ok) {
        const body = await res.json().catch(() => null);
        const detail = body?.detail;
        const message = typeof detail === "string" ? detail : detail?.[0]?.msg;
        throw new Error(message || "We couldn't send your booking request. Please try again.");
      }

      setSuccess(true);
      setFullName("");
      setPhone("");
      setEmail("");
      setDate("");
      setTime("");
      setNotes("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "We couldn't send your booking request. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen bg-[#FAFAF8] px-4 py-10">
      <div className="mx-auto w-full max-w-lg rounded-2xl border border-neutral-200 bg-white p-6 shadow-sm sm:p-8">
        <h1 className="text-2xl font-bold text-neutral-900">
          {businessName ? `Request an appointment at ${businessName}` : "Request an appointment"}
        </h1>
        {businessName && !success && (
          <p className="mt-2 text-sm leading-relaxed text-neutral-600">
            Share your preferred date, time, and service. {businessName} will review your request before confirming your visit.
          </p>
        )}
        {(workspace?.booking_contact_phone || workspace?.booking_contact_email) && (
          <div className="mt-4 rounded-lg bg-teal-50 px-4 py-3">
            <BookingContactDetails {...workspace} />
          </div>
        )}

        {success && (
          <div role="status" className="mt-4 rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
            Your request has been sent to {businessName}. Please wait for confirmation before your visit.
          </div>
        )}

        {error && (
          <div role="alert" className="mt-4 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">
            {error}
          </div>
        )}

        {businessName && <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          <Field label="Full name *">
            <input
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full rounded-lg border border-neutral-300 px-3 py-2.5 text-sm text-gray-500 focus:outline-none focus:ring-2 focus:ring-[#1D5F55]"
              placeholder="Your name"
            />
          </Field>

          <p className="text-sm text-neutral-600">Enter a phone number or email so the business can contact you.</p>
          <Field label="Phone">
            <input
              type="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              className="w-full rounded-lg border border-neutral-300 px-3 py-2.5 text-sm text-gray-500 focus:outline-none focus:ring-2 focus:ring-[#1D5F55]"
              placeholder="09XXXXXXXXX"
            />
          </Field>

          <Field label="Email">
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-lg border border-neutral-300 px-3 py-2.5 text-sm text-gray-500 focus:outline-none focus:ring-2 focus:ring-[#1D5F55]"
              placeholder="you@email.com"
            />
          </Field>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label="Preferred date *">
              <input
                type="date"
                required
                value={date}
                onChange={(e) => setDate(e.target.value)}
                className="w-full rounded-lg border border-neutral-300 px-3 py-2.5 text-sm text-gray-300 focus:outline-none focus:ring-2 focus:ring-[#1D5F55]"
              />
            </Field>
            <Field label="Preferred time *">
              <select
                required
                value={time}
                onChange={(e) => setTime(e.target.value)}
                className="w-full rounded-lg border border-neutral-300 bg-white px-3 py-2.5 text-sm text-neutral-800 focus:outline-none focus:ring-2 focus:ring-[#1D5F55]"
              >
                <option value="" disabled>Select a time</option>
                {preferredTimes.map(({ value, label }) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
            </Field>
          </div>

          <Field label="Notes">
            <textarea
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              rows={4}
              className="w-full rounded-lg border border-neutral-300 px-3 py-2.5 text-sm text-gray-500 focus:outline-none focus:ring-2 focus:ring-[#1D5F55]"
              placeholder="Service wanted, preferred staff, or other details"
            />
          </Field>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-[#1D5F55] px-4 py-2.5 text-sm font-medium text-white hover:bg-[#164A42] disabled:opacity-50"
          >
            {submitting ? "Submitting…" : "Submit request"}
          </button>
        </form>}
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-neutral-500">{label}</span>
      {children}
    </label>
  );
}
