# Subscription lifecycle operations

## Rollout

1. Back up PostgreSQL and start the new API against an isolated copy before deploying. Startup applies the subscription lifecycle and manual status revisions through the existing platform migration runner. Existing IDs, booking URLs, business schemas, trials, and manual holds are preserved.
2. Review paid subscriptions that expired before the migration. The migration sets `lifecycle_enabled=false` for those rows, retaining their expired access and renewal path. A confirmed renewal enables the lifecycle for the next paid period. Keep that exclusion in place until the owners have renewed or a separately approved rollout has been agreed for those workspaces.
3. Deploy the API and frontend together. Subscribe the operator to scheduler failures. Run the command below once after migration, then schedule it on an existing scheduler at least hourly, using the same release, database and billing configuration as the API.

```powershell
python -m app.subscription_lifecycle reconcile
```

Re-running reconciliation is safe. Access deadlines are enforced by the API even if the scheduler is delayed. A delayed job records the elapsed transitions using the original timestamps and sends at most the latest due reminder while the grace period remains open.

## Owner reminders

Configure `SAAS_BILLING_URL` with the full owner billing URL and set `SAAS_SMTP_HOST`, `SAAS_SMTP_PORT` (default 587), and `SAAS_SMTP_FROM`. Use `SAAS_SMTP_USERNAME` and `SAAS_SMTP_PASSWORD` when the SMTP relay requires authentication. The relay must support STARTTLS. Provide credentials through the deployment secret store. The default reminder days are `SAAS_REMINDER_DAYS=1,4,7`. An empty value disables reminders.

Confirm delivery with a test mailbox before using production recipients. The admin subscription activity view shows the reminder outcome. Transient, definite SMTP failures retry with backoff on later reconciliation runs, up to five attempts. An ambiguous SMTP handoff is recorded as uncertain to avoid duplicate messages. Check the relay logs and message ID before sending a replacement manually.

## Manual workspace status

In Platform Admin, select a business, choose **Change workspace status**, select a status, and enter the reason. **Active** requires valid paid, trial, or rollout access. **Follow billing dates** clears the manual selection and evaluates the underlying subscription. **Past due**, **Suspended**, and **Archived** start their respective lifecycle windows from the moment they are selected. Termination is final, blocks access immediately, and schedules deletion under the configured retention policy.

An existing administrative suspension still allows the owner to view and export records while the workspace is recoverable. These older holds stay in place until a platform admin changes the status. A manually selected recoverable suspension or an approved archive recovery clears on confirmed payment.

## Archived workspace support

Owners open a recovery or export request from Billing. In Platform Admin, match the request to the workspace and verify the requester through the existing owner verification process before approving it. Record the verification method in the review reason without including sensitive material.

- Recovery approval enables the owner to submit a payment reference. Confirm verified payment through the existing payment review action. An already pending payment can be used for the approved recovery. The tenant keeps the same schema and public URL, subject to any manual administrative hold.
- Export approval gives the verified owner one download of the workspace records before termination. Downloads are UTF-8 JSON with a format version and rows grouped by record type. Money values are strings where stored as decimals. A failed transfer requires another export request. The server does not issue reusable download URLs.
- At termination, the ordinary recovery and export workflows close. Refer outstanding payments to the configured support contact. Use the normal payment review history to document resolution.

## Deletion and backup restore

Deletion is scheduled at termination. Configure `SAAS_DELETION_RETENTION_DAYS` only after the operator has approved the retention period, the inventory, and the records that must be retained. An unset value prevents execution. Place or release holds from Platform Admin with a recorded reason. Reconciliation never executes a purge.

```powershell
python -m app.subscription_lifecycle deletion 123
python -m app.subscription_lifecycle deletion 123 --execute
```

The first command is a dry run. Replace `123` with the verified tenant ID, match the tenant schema and inventory against the approved request, and confirm that the plan is ready before executing. The purge rechecks eligibility and holds under the tenant lock. It removes the tenant's managed workspace schema and non-owner memberships in one PostgreSQL transaction. Foreign dependencies and unexpected objects prevent the purge. Inspect failed inventories offline and retry after resolving the cause. The account and tenant tombstone, payment records, and audit history remain available for billing support and restore checks. Confirm that the approved retention policy covers those shared records. Confirm the deployment has no additional tenant attachments or external storage before enabling purges.

Maintain a protected copy of the deletion manifest outside the database and refresh it immediately after a completed deletion. Keep it through backup expiration. Before exposing a restored database, use the latest manifest to check it while the API and scheduler are offline.

```powershell
python -m app.subscription_lifecycle deletion-manifest | Set-Content -Encoding utf8 deletion-manifest.json
python -m app.subscription_lifecycle verify-restore deletion-manifest.json
```

A failed restore check blocks cutover. Reconcile the listed tenants against the authoritative deletion ledger and reapply the approved deletions offline before retrying the check. Follow the approved backup expiration schedule. A successful restore check does not replace the backup access and retention controls.

## Verification and rollback

Run the subscription integration regression against a disposable PostgreSQL database with an empty `public` schema. Set both `DATABASE_URL` and `SAAS_TEST_DATABASE_URL` to that same database, then run the following.

```powershell
python -B -m pytest -q tests/test_subscription_access.py tests/test_saas_subscriptions.py
```

Pause reconciliation during rollback. The migration adds a column, indexes, and tables. Keep those records for audit and redeploy an earlier app build only while business access is contained. Earlier builds do not enforce the lifecycle and must not serve a tenant with purged records. Do not restore a pre-deletion backup to reverse a permanent deletion.
