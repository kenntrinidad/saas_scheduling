import type { ReactNode } from "react";
import { displayDate, displayMoney, paymentLabels, type SubscriptionPayment } from "@/lib/subscriptions";

export default function SubscriptionPayments({
  payments, actions,
}: {
  payments: SubscriptionPayment[];
  actions?: (payment: SubscriptionPayment) => ReactNode;
}) {
  if (!payments.length) return <p className="text-sm text-slate-600">No payments recorded.</p>;
  return (
    <ul className="divide-y divide-slate-200">
      {payments.map((payment) => (
        <li key={payment.id} className="space-y-2 py-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="break-all font-medium text-slate-900">{payment.reference}</p>
              <p className="text-sm text-slate-600">{displayMoney(payment.amount, payment.currency)} · {paymentLabels[payment.state]}</p>
            </div>
            <p className="text-sm text-slate-600">{displayDate(payment.submitted_at)}</p>
          </div>
          {payment.paid_on && (
            <p className="text-sm text-slate-600">
              Paid on {payment.paid_on}. Covers {displayDate(payment.period_start)} through {displayDate(payment.period_end)}.
            </p>
          )}
          {payment.review_reason && <p className="text-sm text-rose-800">{payment.review_reason}</p>}
          {actions?.(payment)}
        </li>
      ))}
    </ul>
  );
}
