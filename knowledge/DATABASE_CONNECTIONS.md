# Database connection troubleshooting

When `python manage.py runserver` prints `System check identified no issues`
without reaching `Starting development server`, Django may be waiting for its
database migration check. Passing system checks does not establish that the
configured PostgreSQL server is reachable.

The backend sets PostgreSQL's `connect_timeout` to five seconds by default.
Override it with `DB_CONNECT_TIMEOUT` in the backend environment. The limit
applies separately to each resolved server address: three unreachable addresses
can take about fifteen seconds, plus DNS resolution and other startup work.
It bounds connection attempts; it does not repair connectivity or limit queries.

## Email worker and Supabase transaction pooling

On 14 December 2026 the Railway email worker logged `InvalidCursorName`
while fetching assessment IDs and again while closing the cursor. The owner
confirmed `DB_PORT=6543`. [Supabase transaction pooling](https://supabase.com/docs/guides/database/connecting-to-postgres#transaction-mode-limitations)
can switch database sessions between queries. A named cursor belongs to the
session that created it. The original scan kept that cursor across transactions.

- [Django settings](../skillbridge-backend/core/settings.py) disable server-side
  cursors on port 6543 for all backend processes using these settings. Port
  5432 retains Django's default behavior. See [Django's pooling guidance](https://docs.djangoproject.com/en/6.0/ref/databases/#transaction-pooling-and-server-side-cursors).
- The [deadline scan](../skillbridge-backend/api/management/commands/notify_assessment_deadlines.py)
  reads up to 200 IDs per query and advances past the last ID. It still locks
  and rechecks each assessment and skips recipients already notified.
- The [worker](../skillbridge-backend/api/management/commands/process_email_outbox.py)
  logs the exception type and closes the failed connection on a Django database
  error or a raw psycopg2 missing-cursor error during the scan. Email polling
  can reconnect immediately. The continuous worker retries the scan on its
  next one-minute interval. A sustained database outage can still interrupt mail.

### Release checks

1. Review [pending and uncertain mail](ENROLLMENT_EMAIL_DELIVERY.md) before
   starting the worker. A start can send due messages. Reconcile uncertain
   deliveries with provider records before any resend.
2. Deploy the corrected revision to the email worker when approved. Keep
   `DB_PORT=6543` and `python manage.py process_email_outbox`. This fix
   needs no migration. Restarting the previous revision leaves the defect in place.
3. Check the deployed revision, worker heartbeat and pending queue through
   multiple one-minute scans. Investigate any repeated scan warnings or
   restarts. Check a due reminder for one delivery per eligible recipient
   and window when available. Avoid triggering real mail just to test startup.

## Supabase checks

1. Confirm the project is healthy and a `SELECT 1` query succeeds in its SQL
   editor. The dashboard uses a different connection path from local Django.
2. Open **Connect** and compare the session pooler's host, port, database and
   username with the backend's `DB_HOST`, `DB_PORT`, `DB_NAME` and `DB_USER`.
   Copy the supplied host rather than constructing one from the project region.
   Session pooling supports IPv4; the usual direct endpoint requires IPv6 unless
   the project has the IPv4 add-on. Keep passwords out of screenshots and logs.
3. In **Database Settings**, review **Network Restrictions** and banned IPs.
   If an allowlist is configured, ensure the current development network is
   included without removing existing access rules. Review any ban before
   unbanning the relevant address. These changes require an authorized owner.
4. If TCP connects but PostgreSQL's initial SSL request receives no response,
   a successful port test alone has not established a usable database connection.
   Check VPN routing, security software and network filtering. Try another
   network; request a targeted application/endpoint exception if filtering is
   confirmed. The same symptom on multiple networks does not identify the cause.
5. Retry the server after resolving connectivity. Do not skip migration checks
   or run migrations as a workaround for an unreachable database.

An SQL editor query succeeding does not validate the password in the local
environment. A connection that stalls before authentication does not establish
that the password is incorrect either.

References: [Supabase connections](https://supabase.com/docs/guides/database/connecting-to-postgres),
[network restrictions](https://supabase.com/docs/guides/platform/network-restrictions),
[IP bans](https://supabase.com/docs/guides/troubleshooting/error-connection-refused-when-trying-to-connect-to-supabase-database-hwG0Dr),
and [libpq connection parameters](https://www.postgresql.org/docs/current/libpq-connect.html).
