# Dashboard details load slowly: findings and fix plan

## Finding

The dashboard waits for one authenticated summary request before rendering any of its metric cards. The request is doing substantially more database work than the response needs, especially for staff availability. This is the strongest code-level explanation for the delay.

This review is based on the current code, not production timing data. The deployed API is configured on Render's free plan (`render.yaml`), so service wake-up time may also add delay when the service has been idle. Measure that separately from query time before deciding whether to change hosting.

## Evidence in the code

- `saassched-frontend/app/(protected)/page.tsx` calls `loadSummary()` when the dashboard mounts and keeps the whole dashboard in a loading state until that request completes (`summaryLoading`). A slow API therefore delays every detail at once.
- `app/api/v1/dashboard.py` builds the summary by calling the CRUD functions one after another. It issues separate counts for each today/week/month appointment and client metric, plus separate earnings queries.
- `app/crud/dashboard.py` has a query-per-staff-per-day pattern for availability. `get_staff_available_daily()` calls `get_staff_available_count()` for every day; each count loads staff, then checks schedules and time off separately for each staff member. `get_unique_staff_available_range()` repeats per-staff checks across the period. Weekly and monthly values cause these functions to repeat overlapping work.
- `get_earnings()` loads every matching payment row into Python with `.all()` and sums the amounts there. The database can calculate this total with `SUM`.
- `render.yaml` sets both the API and database plans to `free`. An idle API may need to wake before responding, which can make the first request feel slower even after query work is improved.

## Recommended fix

## Implementation status

- Done: replaced the per-staff/per-day availability queries with three batched reads (active staff, active schedules, and time off) and reused those results for today, week, and month.
- Done: appointment counts and distinct-client counts are now calculated with conditional SQL aggregates in one query.
- Done: dashboard and custom-range earnings now use database `SUM` aggregates instead of loading payment rows into Python.
- Done: the frontend renders dashboard skeleton cards while the summary request is pending.
- Done: the API logs the time spent calculating each dashboard summary for production timing comparisons.
- Deferred: database indexes. This repository has no Alembic configuration or migration scripts, and `Base.metadata.create_all()` does not add indexes to existing tables. Add indexes through a real migration after checking production query plans.
- Pending: capture before/after production request timings and evaluate the free-plan cold start separately.

### 1. Measure before and after

Record browser timings for the summary request and the health request separately. Add temporary server-side timing around `/dashboard/summary` and its major query groups. When possible, inspect SQL query counts and run `EXPLAIN ANALYZE` against a representative database. This will show how much time comes from service startup, authentication, database connection, SQL execution, and response rendering.

### 2. Replace repeated availability lookups with batched queries

Refactor the dashboard availability calculation to fetch active staff, active schedules for the relevant weekdays, and time-off rows for the date range in a small fixed number of queries. Calculate the daily counts and unique available staff in memory from those result sets. Reuse the same fetched data for today, week, and month instead of re-querying it for each metric.

Preserve current semantics: an available staff member has an active schedule on that weekday and no time-off record on that date. Keep the inclusive week and month ranges and the existing response shape unless product requirements say otherwise.

### 3. Aggregate appointment and earnings metrics in SQL

Use grouped conditional counts (or a small set of aggregate queries) to compute confirmed appointment totals and distinct clients for today, this week, and this month. Use SQL `SUM(Payment.amount)` for earnings instead of materializing payment rows in Python. Keep the existing confirmed/paid status filters and date boundaries.

### 4. Check database indexes

Review production indexes and add only those missing after checking query plans. Candidate composite indexes are:

- `staff_schedules(staff_id, day_of_week, is_active)`
- `staff_time_off(staff_id, date)`
- `appointments(status, appointment_date)`; consider whether `client_id` needs to be included based on the distinct-client query plan and database support
- `payments(status, paid_at)`

Implement index changes through Alembic migrations and verify them against the actual database dialect before deployment.

### 5. Improve the perceived loading state

Render the dashboard shell and metric-card skeletons immediately rather than replacing the entire page with one centered loading message. Keep an error and retry state. This does not reduce API time, but makes the dashboard feel responsive while data loads.

### 6. Evaluate cold starts

After the query path is optimized, compare first-request and warm-request timings. If the API's idle wake-up time remains a material part of the delay, choose an always-on hosting plan or another deployment option based on the acceptable latency and cost. The frontend health check is separate from the summary request; it currently does not gate summary rendering.

## Suggested implementation order

1. Capture baseline request duration and query count.
2. Batch availability reads and remove repeated staff/day queries.
3. Aggregate appointment counts and earnings in SQL.
4. Add only indexes supported by query plans.
5. Add loading skeletons and compare first-load versus warm-load timings.
6. Decide whether the free-plan cold start warrants a hosting change.

## Acceptance criteria

- Dashboard summary response preserves the current schema and metric values.
- Availability database query count stays approximately constant as staff count and displayed date-range length grow; it no longer grows once per staff member per day.
- Earnings totals are calculated in SQL, without loading all matching payments into application memory.
- First-load and warm-load API timings are measured separately and recorded before/after the change.
- Dashboard metric layout appears immediately with a clear loading state and remains usable on both success and error.
- Test fixtures cover staff schedule/time-off combinations and date boundaries, as well as appointment/payment status filtering.
