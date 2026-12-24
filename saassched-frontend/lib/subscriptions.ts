export type WorkspaceAccess = {
  allowed: boolean;
  state: string;
  status_mode: "automatic" | "manual";
  reason: string | null;
  period_end: string | null;
  suspension_at: string | null;
  archive_at: string | null;
  termination_at: string | null;
  can_read: boolean;
  can_export: boolean;
  can_renew: boolean;
  can_request_support: boolean;
};

export type BookingContact = {
  booking_contact_phone?: string | null;
  booking_contact_email?: string | null;
};

export type BookingWorkspace = BookingContact & { id: number; name: string; slug: string };

export type Account = {
  is_owner: boolean;
  is_platform_admin: boolean;
  workspace: BookingWorkspace | null;
  workspace_access: WorkspaceAccess | null;
};

export type SubscriptionPayment = {
  id: number;
  reference: string;
  amount: string;
  currency: string;
  state: "pending" | "confirmed" | "rejected";
  submitted_at: string;
  paid_on: string | null;
  period_start: string | null;
  period_end: string | null;
  review_reason: string | null;
};

export const accessLabels: Record<string, string> = {
  legacy: "Active",
  pending: "Awaiting subscription",
  trial: "Active",
  paid: "Active",
  expired: "Expired",
  past_due: "Past due",
  suspended: "Suspended · Recoverable",
  archived: "Archived",
  terminated: "Terminated",
};

export function statusModeLabel(access: WorkspaceAccess) {
  return access.status_mode === "manual" ? "Set by Platform Admin" : "Follow billing dates";
}

export function periodEndLabel(access: WorkspaceAccess) {
  return access.state === "trial" ? "Trial ends" : "Billing period ends";
}

export type SupportRequest = {
  id: number;
  kind: "recovery" | "export";
  status: "open" | "approved" | "completed" | "rejected";
  created_at: string;
};

export type DeletionStatus = {
  eligible_at: string;
  completed_at: string | null;
  hold_reason: string | null;
  outcome: string;
};

export const paymentLabels: Record<SubscriptionPayment["state"], string> = {
  pending: "Awaiting review",
  confirmed: "Confirmed",
  rejected: "Rejected",
};

export function displayDate(value: string | null) {
  return value ? new Date(value).toLocaleString() : "—";
}

export function displayMoney(amount: string, currency: string) {
  return new Intl.NumberFormat(undefined, { style: "currency", currency }).format(Number(amount));
}
