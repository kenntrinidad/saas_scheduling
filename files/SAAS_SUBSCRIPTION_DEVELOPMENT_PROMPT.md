# Development Prompt — SaaS Subscriptions and Platform Admin

## Goal

Extend the existing scheduling SaaS so business owners can register, pay for one monthly plan per business, and use their workspace while they have valid access. Give the platform owner a private dashboard to verify payments, activate and renew subscriptions, and suspend or restore workspaces.

Build the first release with manual payment confirmation. Design the billing model so automated checkout and renewals can be added later.

## Existing application

The application uses FastAPI, SQLAlchemy, PostgreSQL, and Next.js. Registration already creates an owner, a workspace membership, and a dedicated PostgreSQL schema for the business. Business data includes clients, staff, schedules, appointments, booking requests, and appointment payments. Each workspace has a public booking link under `/book/{slug}`.

Before editing, inspect `app/api/v1/auth.py`, `app/api/deps.py`, `app/core/workspaces.py`, `app/models/tenant.py`, the public booking routes, and the frontend auth flow. Identify where to enforce subscription access and how to migrate existing workspaces. Reuse the current stack, tenant schemas, and API URL configuration.

## 1. Platform roles and admin dashboard

- Add an explicit platform admin role in the shared database. Bootstrap the first admin through a documented operator command that grants the role to a specified existing account. Public registration and tenant owner APIs must never grant platform privileges.
- Add a private `/admin` dashboard and a separate group of admin API routes. Enforce the platform role in FastAPI on every admin request. Platform admins must be able to sign in without a tenant membership.
- Let the platform admin list and search businesses by name or owner email. Show workspace status, subscription state, access end date, and payment history.
- Provide actions to confirm a payment and activate or renew a subscription, grant a trial with an end date, and suspend or restore a workspace with a reason. Show a confirmation before suspension. Restoring a workspace must still require a valid paid period or trial for operational access.
- Audit every administrative change. Record the actor, workspace, action, timestamp, reason or payment reference, and what changed. Admin screens should display subscription and account information without exposing the tenant's customer or appointment records.

## 2. Signup and business billing

1. Keep owner registration and schema provisioning transactional. A new workspace starts with a pending subscription.
2. After registration, send the owner to a protected `/billing` page. Show the plan name, configured monthly price and currency, payment instructions, subscription status, and access end date if present.
3. Let the owner submit a payment reference for review. Show it as awaiting confirmation. Only the platform admin can confirm that payment was received.
4. On confirmation, record the amount, currency, payment date, reference, and the start and end dates of the paid period. Apply the subscription change and audit entry in the same transaction. A renewal confirmed early must preserve the remaining paid time.
5. Keep billing and account access available if the workspace is pending, expired, or suspended. Show the reason access is limited and the action the owner can take. Staff without operational access should see a message to contact their business owner.

Store plan and subscription information in shared platform tables keyed by tenant. Track submitted and confirmed SaaS payments independently from appointment payments. Store money with a fixed precision type and access dates as timezone aware timestamps. Prevent duplicate confirmation or overlapping updates from granting extra access.

## 3. Access policy

Keep workspace lifecycle status separate from billing state. Evaluate the current subscription and access end date on the server for each operational request, including requests made with a token issued before access changed.

| Workspace and billing state | Owner billing page | Scheduling and public booking |
|---|---|---|
| Pending subscription or payment review | Available | Blocked |
| Active workspace with a valid paid period or trial | Available | Available |
| Access period expired | Available for renewal | Blocked |
| Workspace suspended | Available with status and contact details | Blocked even during a paid period |

- Separate authentication and tenant membership from operational access. Reuse a single policy in protected scheduling routes and public booking routes. A known public booking link for a restricted business should show a neutral unavailable message.
- Preserve existing bookings, records, and tenant schemas when access expires or is suspended. A renewal should restore access to the same workspace and booking link.
- Resolve the business from the authenticated account for billing and workspace APIs. Keep all owner operations limited to the caller's workspace, and use explicit response codes the frontend can use to send a restricted owner to billing.
- Base expiry on the stored access end date so it takes effect even if no scheduled job runs.

## 4. Migration and rollout

- Add a versioned migration for the shared platform tables. Keep existing workspace IDs, owners, schemas, and booking links.
- Before enabling the gate for existing customers, provide a documented way to review current workspaces and assign each one an explicit access period. Preserve their access during rollout. New signups enter the pending flow.
- Seed the single plan with documented configuration. Keep price, currency, and payment instructions configurable.
- Document how to bootstrap the admin, approve a payment, renew a business, and suspend or restore access. Verify the migration against an isolated PostgreSQL database before deployment.

## Acceptance checks

- A newly registered owner can sign in and submit a payment reference, while scheduling routes and public booking remain unavailable.
- An ordinary business owner and staff member cannot open the admin dashboard or use admin APIs. An authorized platform admin can sign in without belonging to a business.
- Approving one business's first payment activates only that business. Repeating the approval does not create another payment or extend access twice.
- An early renewal preserves remaining paid time. Expiry and suspension block scheduling and public booking even for an existing session.
- A restricted owner can still access billing. Restoring a suspended workspace with an expired plan leaves scheduling blocked. Renewing a workspace with no suspension restores access to its existing data and booking link.
- Two businesses remain isolated across subscription records, booking requests, and other tenant data. SaaS payment confirmation does not affect a business's appointment payment totals.
- An existing workspace keeps its business records and URL through the migration.

## Later phase

Once manual billing is working, add hosted checkout, a customer billing portal, and automatic renewals. Use verified payment provider events to update the same subscription records and handle repeat delivery without extending access twice. Keep provider-specific settings and credentials outside business logic. Leave chatbot plans, quotas, and other products for a separate release.

## Deliverables

Provide the migration, backend access rules and endpoints, Platform Admin dashboard, business billing page, and automated verification of the acceptance checks. Summarize setup, the commands used to verify the build, and the rollout steps for existing workspaces.
