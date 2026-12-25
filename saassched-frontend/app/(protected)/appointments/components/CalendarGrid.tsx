// app/appointments/components/CalendarGrid.tsx
"use client";

import type { Appointment, Staff, AppointmentStatus } from "../types";

const OPEN_HOUR = 9;
const CLOSE_HOUR = 19;
const ROW_HEIGHT = 48; // px per 30-minute slot
const SLOT_MINUTES = 30;

const STATUS_STYLES: Record<AppointmentStatus, { bg: string; border: string; text: string }> = {
  confirmed: { bg: "#E9F2EF", border: "#1D5F55", text: "#14453C" },
  pending: { bg: "#FBF0DE", border: "#B45309", text: "#7C3D06" },
  completed: { bg: "#F1F1EF", border: "#6B7280", text: "#4B5157" },
  cancelled: { bg: "#FBE9E9", border: "#DC2626", text: "#8F1D1D" },
  no_show: { bg: "#F1EAF6", border: "#7C5CBF", text: "#4A2E77" },
};

function timeRows(openHour = OPEN_HOUR, closeHour = CLOSE_HOUR): string[] {
  const rows: string[] = [];
  for (let h = openHour; h < closeHour; h++) {
    rows.push(`${h.toString().padStart(2, "0")}:00`);
    rows.push(`${h.toString().padStart(2, "0")}:30`);
  }
  return rows;
}

function minutesFromOpen(iso: string, openHour = OPEN_HOUR): number {
  const d = new Date(iso);
  return (d.getHours() - openHour) * 60 + d.getMinutes();
}

function formatHourLabel(row: string): string {
  const [h, m] = row.split(":").map(Number);
  const period = h >= 12 ? "PM" : "AM";
  const hour12 = h % 12 === 0 ? 12 : h % 12;
  return m === 0 ? `${hour12} ${period}` : "";
}

interface AppointmentBlockProps {
  appt: Appointment;
  onSelect?: (appt: Appointment) => void;
  staffName?: string;
  lane?: number;
  laneCount?: number;
  dayStartHour?: number;
}

function blockHeight(appt: Appointment) {
  return Math.max((appt.duration_minutes / SLOT_MINUTES) * ROW_HEIGHT - 4, 28);
}

function AppointmentBlock({ appt, onSelect, staffName, lane = 0, laneCount = 1, dayStartHour }: AppointmentBlockProps) {
  const style = STATUS_STYLES[appt.status];
  const top = (minutesFromOpen(appt.start_time, dayStartHour) / SLOT_MINUTES) * ROW_HEIGHT;
  const time = new Date(appt.start_time).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  const title = [time, appt.client_name, staffName, appt.service_name].filter(Boolean).join(" — ");
  return (
    <button
      onClick={() => onSelect?.(appt)}
      className="absolute overflow-hidden rounded-md border-l-4 px-2 py-0.5 text-left text-xs leading-tight shadow-sm hover:shadow-md transition-shadow focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#1D5F55]"
      style={{
        top,
        height: blockHeight(appt),
        left: `calc(${lane * 100 / laneCount}% + 4px)`,
        width: `calc(${100 / laneCount}% - 8px)`,
        backgroundColor: style.bg,
        borderColor: style.border,
        color: style.text,
      }}
      title={title}
      aria-label={title}
    >
      <span className="block font-semibold truncate">{appt.client_name}</span>
      <span className="block truncate opacity-80">
        {dayStartHour !== undefined ? `${time} · ${appt.service_name}` : staffName ?? appt.service_name}
      </span>
    </button>
  );
}

interface DayGridProps {
  date: Date;
  staff: Staff[];
  appointments: Appointment[];
  onSelectAppointment?: (appt: Appointment) => void;
}

/** Day view: staff members as columns, 30-minute rows. */
export function DayGrid({ date, staff, appointments, onSelectAppointment }: DayGridProps) {
  const dayKey = date.toDateString();
  const dayAppointments = appointments.filter((a) => new Date(a.start_time).toDateString() === dayKey);
  const firstHour = Math.min(OPEN_HOUR, ...dayAppointments.map((a) => new Date(a.start_time).getHours()));
  const lastHour = Math.min(24, Math.max(CLOSE_HOUR, ...dayAppointments.map((a) =>
    Math.ceil((minutesFromOpen(a.start_time, 0) + Math.max(a.duration_minutes, 30)) / 60),
  )));
  const rows = timeRows(firstHour, lastHour);

  if (staff.length === 0) {
    return <EmptyGridState message="No staff to show. Select at least one staff member." />;
  }

  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Day appointment calendar">
      <div
        className="grid [--time-column:56px] sm:[--time-column:72px]"
        style={{ gridTemplateColumns: `var(--time-column) repeat(${staff.length}, minmax(144px, 1fr))` }}
      >
        {/* header row */}
        <div className="sticky left-0 z-20 border-b border-neutral-200 bg-white px-2 py-2 text-xs font-medium text-neutral-700">Time</div>
        {staff.map((member) => (
          <div
            key={member.id}
            className="sticky top-0 bg-white border-b border-l border-neutral-200 px-3 py-2 text-sm font-semibold text-neutral-800"
          >
            {member.full_name}
          </div>
        ))}

        {/* time column */}
        <div className="sticky left-0 z-10 border-r border-neutral-200 bg-white">
          {rows.map((row) => (
            <div
              key={row}
              className="border-b border-neutral-100 pr-2 pt-0.5 text-right text-[11px] font-medium text-neutral-600"
              style={{ height: ROW_HEIGHT }}
            >
              {formatHourLabel(row)}
            </div>
          ))}
        </div>

        {/* staff columns */}
        {staff.map((member) => (
          <div key={member.id} className="relative border-l border-neutral-200">
            {rows.map((row) => (
              <div key={row} className="border-b border-neutral-100" style={{ height: ROW_HEIGHT }} />
            ))}
            {dayAppointments
              .filter((a) => a.staff_id === member.id)
              .map((appt) => (
                <AppointmentBlock key={appt.id} appt={appt} onSelect={onSelectAppointment} dayStartHour={firstHour} />
              ))}
          </div>
        ))}
      </div>
    </div>
  );
}

interface WeekGridProps {
  weekStart: Date;
  staff: Staff[];
  appointments: Appointment[];
  onSelectAppointment?: (appt: Appointment) => void;
}

function layoutDay(appointments: Appointment[]) {
  const sorted = appointments.map((appt) => ({
    appt,
    top: minutesFromOpen(appt.start_time) * ROW_HEIGHT / SLOT_MINUTES,
  })).sort((a, b) => a.top - b.top);
  const groups = [];
  let index = 0;
  while (index < sorted.length) {
    const group = [];
    const laneEnds: number[] = [];
    let groupEnd = sorted[index].top;
    do {
      const { appt, top } = sorted[index++];
      const available = laneEnds.findIndex((end) => end <= top);
      const lane = available === -1 ? laneEnds.length : available;
      laneEnds[lane] = top + blockHeight(appt);
      groupEnd = Math.max(groupEnd, laneEnds[lane]);
      group.push({ appt, lane });
    } while (index < sorted.length && sorted[index].top < groupEnd);
    groups.push({ items: group, laneCount: laneEnds.length });
  }
  return groups;
}

/** Week view: 7 days as columns (all filtered staff combined per day). */
export function WeekGrid({ weekStart, staff, appointments, onSelectAppointment }: WeekGridProps) {
  const rows = timeRows();
  const staffNames = new Map(staff.map((member) => [member.id, member.full_name]));
  const days = Array.from({ length: 7 }, (_, i) => {
    const d = new Date(weekStart);
    d.setDate(d.getDate() + i);
    const groups = layoutDay(appointments.filter((a) => new Date(a.start_time).toDateString() === d.toDateString()));
    const lanes = Math.max(1, ...groups.map((group) => group.laneCount));
    return { date: d, groups, minWidth: 120 * lanes };
  });
  const columns = days.map(({ minWidth }) => `minmax(${minWidth}px, 1fr)`).join(" ");

  return (
    <div className="overflow-x-auto">
      <div className="grid" style={{ gridTemplateColumns: `72px ${columns}` }}>
        <div className="sticky top-0 bg-white border-b border-neutral-200" />
        {days.map(({ date }) => (
          <div
            key={date.toISOString()}
            className="sticky top-0 bg-white border-b border-l border-neutral-200 px-2 py-2 text-sm font-semibold text-neutral-800"
          >
            {date.toLocaleDateString(undefined, { weekday: "short", day: "numeric" })}
          </div>
        ))}

        <div className="relative border-r border-neutral-200">
          {rows.map((row) => (
            <div
              key={row}
              className="border-b border-neutral-100 text-[11px] text-neutral-400 pr-2 text-right pt-0.5"
              style={{ height: ROW_HEIGHT }}
            >
              {formatHourLabel(row)}
            </div>
          ))}
        </div>

        {days.map(({ date, groups }) => (
            <div key={date.toISOString()} className="relative border-l border-neutral-200">
              {rows.map((row) => (
                <div key={row} className="border-b border-neutral-100" style={{ height: ROW_HEIGHT }} />
              ))}
              {groups.flatMap(({ items, laneCount }) => items.map(({ appt, lane }) => (
                <AppointmentBlock key={appt.id} appt={appt} onSelect={onSelectAppointment}
                  staffName={staffNames.get(appt.staff_id)} lane={lane} laneCount={laneCount} />
              )))}
            </div>
        ))}
      </div>
    </div>
  );
}

function EmptyGridState({ message }: { message: string }) {
  return (
    <div className="flex items-center justify-center h-64 text-sm text-neutral-500">{message}</div>
  );
}
