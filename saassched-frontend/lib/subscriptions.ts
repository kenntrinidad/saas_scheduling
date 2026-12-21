export type WorkspaceAccess = {
  allowed: boolean;
  state: string;
  reason: string | null;
  period_end: string | null;
};

export type Account = {
  is_owner: boolean;
  is_platform_admin: boolean;
  workspace: { id: number; name: string; slug: string } | null;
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
  legacy: "Rollout access",
  pending: "Awaiting subscription",
  trial: "Trial",
  paid: "Paid",
  expired: "Expired",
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
