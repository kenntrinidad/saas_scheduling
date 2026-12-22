"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

const categories = {
  appointments: "Appointments",
  appointment_services: "Appointment services",
  clients: "Customers",
  staff: "Staff",
  services: "Services",
  booking_requests: "Booking requests",
  staff_schedules: "Staff schedules",
  staff_time_off: "Staff time off",
  payments: "Appointment payments",
};

type RecordPage = { items: Record<string, string | number | boolean | null>[]; has_more: boolean };

const preferredFields: Record<string, string[]> = {
  appointments: ["client_name", "staff_name", "appointment_date", "status"],
  appointment_services: ["service_name", "client_name", "staff_name", "appointment_date"],
};

export default function RestrictedRecords() {
  const [category, setCategory] = useState("appointments");

  return <section className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
    <h2 className="text-lg font-semibold">Read-only business records</h2>
    <label className="my-3 flex flex-wrap items-center gap-2 text-sm">
      Record type
      <select className="rounded-lg border border-slate-300 px-2 py-1" value={category}
        onChange={(event) => setCategory(event.target.value)}>
        {Object.entries(categories).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
      </select>
    </label>
    <RecordsPage key={category} category={category} />
  </section>;
}

function RecordsPage({ category }: { category: string }) {
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<RecordPage | null>(null);
  const [error, setError] = useState("");
  const limit = 25;
  useEffect(() => {
    const controller = new AbortController();
    apiFetch<RecordPage>(`/billing/records/${category}?offset=${offset}&limit=${limit}`, {
      signal: controller.signal, cache: "no-store",
    }).then((result) => {
      if (!controller.signal.aborted) setPage(result);
    }).catch((problem) => {
      if (!controller.signal.aborted) setError(problem instanceof Error ? problem.message : "Could not load records.");
    });
    return () => controller.abort();
  }, [category, offset]);

  function move(next: number) {
    setPage(null);
    setError("");
    setOffset(next);
  }

  if (error) return <p role="alert" className="text-sm text-rose-800">{error}</p>;
  if (!page) return <p role="status" className="text-sm">Loading records…</p>;
  const fields = Object.keys(page.items[0] ?? {});
  const preferred = (preferredFields[category] ?? []).filter((field) => fields.includes(field));
  const visibleFields = [...preferred, ...fields.filter((field) => !preferred.includes(field))];
  return <>
    {!fields.length ? <p className="text-sm">No records to display.</p> :
      <div className="overflow-x-auto" tabIndex={0} aria-label="Read-only records">
        <table className="w-full text-left text-sm">
          <thead><tr>{visibleFields.map((field) =>
            <th key={field} scope="col" className="whitespace-nowrap bg-slate-100 p-2 capitalize">{field.replaceAll("_", " ")}</th>
          )}</tr></thead>
          <tbody>{page.items.map((row, index) =>
            <tr key={index} className="border-b border-slate-100">{visibleFields.map((field) =>
              <td key={field} className="max-w-72 break-words p-2 align-top">{row[field] == null ? "—" : String(row[field])}</td>
            )}</tr>
          )}</tbody>
        </table>
      </div>}
    <div className="mt-3 flex gap-4 text-sm text-teal-800">
      {offset > 0 && <button className="underline" onClick={() => move(offset - limit)}>Previous records</button>}
      {page.has_more && <button className="underline" onClick={() => move(offset + limit)}>Next records</button>}
    </div>
  </>;
}
