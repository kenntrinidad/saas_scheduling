# Development prompt — Subscription lifecycle and tenant access

## Objective

Extend the existing SaaS subscription flow so an overdue tenant passes through a seven-day grace period, a recoverable suspension, an archive period, and termination. Apply the same lifecycle to authenticated operations, public bookings, and background work. Give owners a clear way to pay, retrieve their data while eligible, or request support.

## Repository context

The application uses FastAPI, SQLAlchemy, PostgreSQL with a dedicated schema per tenant, and Next.js. Build on the existing billing models, manual payment review, and platform admin permissions.

- Backend policy and payment review live in `app/services/subscriptions.py`, with models in `app/models/subscription.py` and endpoints in `app/api/v1/subscriptions.py`.
- Tenant membership and workspace access are enforced through `app/api/deps.py`. Inspect public booking, authentication, and workspace provisioning in `app/api/v1/public_booking.py`, `app/api/v1/auth.py`, and `app/core/workspaces.py`.
- Update the existing billing page, admin page, protected workspace layout, and public booking UI under `saassched-frontend/app`. Reuse the billing client in `saassched-frontend/lib/subscriptions.ts`.
- Extend the migration path used by `app/core/platform_migrations.py` and the existing coverage in `tests/test_saas_subscriptions.py`. Inspect the current deployment and notification mechanisms before choosing a worker or delivery integration.

## Lifecycle and timing

Use UTC timestamps and elapsed 24-hour days. The paid period end is the instant the payment becomes overdue. Suspension starts exactly seven days later. Archive and termination deadlines are measured from that scheduled suspension instant, even if a worker runs late. Treat lower bounds as inclusive and upper bounds as exclusive. These timing conventions make an exact deadline deterministic across time zones.

| Owner-facing state | Effective window | Access and owner action |
| --- | --- | --- |
| **Active** | Valid paid access period | Full access to subscribed features under existing role permissions. The tenant can manage appointments, customers, staff, services, and business records. |
| **Past due** | Paid period ends through the first seven elapsed days | Keep the workspace and public bookings operational. Show the owner the payment deadline and send payment reminders. |
| **Suspended · Recoverable** | Starting on overdue Day 8, for the first 30 elapsed days of suspension | Block new bookings and operational modifications. Block staff access to business records. Allow the owner limited read-only access, a tenant data export, and subscription renewal. A confirmed renewal restores the existing workspace and booking link. |
| **Archived** | Suspension Day 31 through Day 60 | Disable normal workspace access, public bookings, self-service exports, and self-service recovery. Retain tenant data securely. Direct the owner to support for recovery or export. |
| **Terminated** | Starting on suspension Day 61 | Keep the workspace and public bookings unavailable. Close ordinary renewal and recovery. Schedule permanent deletion under the approved retention policy and any applicable hold. |

For example, a paid period ending July 1 at 12:00 UTC becomes past due immediately, suspended July 8 at 12:00 UTC, archived August 7 at 12:00 UTC, and terminated September 6 at 12:00 UTC.

Derive one effective access decision from the current paid period, lifecycle milestones, and existing account and administrative restrictions. Treat recoverability as a property of payment suspension. Keep manual administrative holds independent so payment cannot lift one. Preserve existing pending signup and legacy access behavior. Apply this lifecycle to failed renewals of paid periods. Preserve current trial expiry behavior unless trial eligibility is explicitly configured.

## Backend and payments

1. Centralize the lifecycle calculation and return the effective state, reason, relevant deadlines, and capabilities for the caller. Evaluate access on the server using current data on every relevant request, including requests with a previously issued token. Use explicit capabilities for operations, restricted reads, export and renewal. Reuse the existing workspace access contract where compatible and update affected callers together.
2. Apply operation-level checks to appointment, booking request, availability, customer, staff, service, schedule, reporting, and payment routes. Audit the route inventory and any background processes that write tenant data. Gate public booking discovery, availability, and submission with the same effective policy and present a neutral unavailable response. Recheck access when committing queued or concurrent business mutations so stale authorization cannot create a booking after suspension.
3. Allow a recoverable owner to read existing appointments, customers, staff, services, and business records through explicitly allowed views. Enforce tenant membership and ownership. A restricted view must have no side effects. Disable editing, import, rescheduling, booking approval, and other operational writes. Keep account access and the status, billing, or support instructions appropriate to the current state.
4. Reuse manual payment submission and confirmation. Keep statuses operationally unchanged while a payment reference is pending or rejected. Confirm payment and restore eligible access atomically. Preserve remaining paid time on early renewal and use the existing period calculation for late confirmation. Re-evaluate eligibility inside the transaction at confirmation time. If a payment reaches review after archival or termination, route it to explicit support handling without reactivating the tenant or silently discarding the payment record. Keep appointment payments separate from SaaS renewal payments.
5. Serialize lifecycle, renewal, and administrative changes using the existing tenant locking convention. Make payment confirmation, transition audit records, and scheduled work safe under duplicate delivery and concurrent execution. Record tenant, actor or job, prior and resulting state, effective timestamp, and the reason or payment reference. Keep sufficient lifecycle history to distinguish successive delinquency periods.

## Reminders, export, and support

- Send payment reminders only to the business owner. Use a configurable cadence within Days 1–7. Use Days 1, 4, and 7 as the default. Include the payment deadline and billing link. Suppress stale sends after renewal or suspension and deduplicate by tenant, delinquency period, and reminder slot. Record delivery outcomes and retry transient failures through the application's delivery mechanism.
- Provide one owner-only export action during recoverable suspension. Export the tenant's business records in documented portable formats, using the existing reporting or export code where suitable. Exclude credentials, secrets, and platform-only records. Audit export requests and downloads, enforce tenant authorization again at download, and expire generated files and links. End tenant access to previously generated exports when the workspace is archived or terminated.
- Provide a support request path for archived owners. Reuse the existing support workflow where available, or add a record accessible to authorized platform staff in the admin dashboard. Include the tenant, requester, request type, and status. Require owner identity verification before platform staff approve a scoped export or restore. Record the operator and decision, and require valid paid access before reopening operations. Recheck lifecycle and holds when completing a support action.

## Background processing and deletion

- Schedule an idempotent worker or operator job to reconcile lifecycle milestones, send reminders, and enqueue deletion records. Use the original deadlines when catching up after downtime. Derive access at request time so a delayed worker cannot extend the grace period or reopen restricted access.
- Record termination separately from deletion execution. Store the eligible deletion time and job outcome. Require an approved retention policy and a dry-run inventory before enabling irreversible deletion. If policy configuration is missing or a hold applies, keep access terminated and record why deletion is deferred.
- Recheck the tenant identity, termination status, policy, and holds immediately before deletion. Scope cleanup to the tenant's schema, shared tenant-scoped data, generated exports, files, and other tenant-specific application storage identified in the inventory. Keep only the records required by the approved policy. Follow the configured backup expiration schedule and prevent a backup restore from silently reactivating or repopulating a deleted tenant. Make partial cleanup resumable and audit its outcome without copying business data into logs.

## UI and rollout

- Show owners the current status, relevant deadline, and permitted action. Keep a non-blocking reminder during grace. During recoverable suspension, offer read-only views, export, and renewal. For archived tenants, offer the support request path. For terminated tenants, show the status and support contact. Give restricted staff a message to contact their business owner.
- Show effective lifecycle state and deadlines in the existing platform admin dashboard. Give authorized staff access to payment review, support requests, audit history, and deletion status. Keep public booking pages neutral about the reason a workspace is unavailable.
- Add a versioned, repeatable migration. Preserve current workspace IDs, schemas, booking links, valid subscriptions, and manual holds. Inventory already expired tenants and record a rollout rule for their deadlines with the operator before enabling automated archival or deletion. Verify migration and rollback behavior on isolated PostgreSQL with representative existing data.

## Acceptance checks

- At the paid period end, the tenant becomes past due and retains existing permissions. Just before the seven-day deadline, booking still works. At the deadline, public booking and tenant writes fail, including requests using existing sessions.
- During recoverable suspension, only the owner can use the restricted read views and export. Staff, unauthenticated callers, and owners of other tenants cannot retrieve those records or download exports. Disallowed writes fail when called directly.
- Confirmed renewal during grace or recovery restores active access exactly once, preserves data and the public booking URL, and stops future reminders for that overdue period. Early renewal preserves unused paid time. Pending and rejected payments leave the lifecycle in effect, and payment never clears a manual hold.
- At exactly 30 elapsed days of suspension, self-service access and exports end and the support workflow is available. At exactly 60 elapsed days, the tenant is terminated and deletion eligibility is recorded. Late approvals and stale exports cannot bypass those transitions.
- Delayed jobs, restarts, duplicate notifications and payment confirmations, and races between payment review and lifecycle processing preserve the expected state. Dry-run deletion enumerates only the intended tenant. A hold blocks deletion and a retry after partial cleanup leaves other tenants intact.
- Pending signup, trial expiry, legacy access, existing role restrictions, platform admin authorization, and appointment payment totals pass regression checks.

## Expected implementation deliverables

Provide the migration, centralized backend policy and API changes, lifecycle job and reminder delivery, owner and admin UI updates, export and support workflows, retention-aware deletion workflow, and targeted automated coverage. Include operator commands and configuration for rollout, dry runs, and retrying failed jobs. Report verification results and any retention or support decisions that still need operator input before production enablement.
