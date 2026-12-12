# IT 415 Section I Implementation Checklist

[Full Sections I–VI checklist](IT_415_FINAL_SUBMISSION_CHECKLIST.md#i-required-system-features)

Implementation is in progress. This file records decisions, work in progress,
and the evidence needed to check off Section I. The full checklist tracks the existing review status.
Keep each work item open until its acceptance check passes on the release being
submitted. Record approved exceptions with their reason and evaluator response.

For each IT 415 update, append an entry to the [update log](#update-log) with the
date, what was decided or implemented, verification actually run, and what is
still pending. Update the [full checklist](IT_415_FINAL_SUBMISSION_CHECKLIST.md)
for affected requirements and evidence. Keep review results, proposed behavior,
and completed implementation identifiable in both files.

## Confirmed requirements

- **Student enrollment.** Prefill **Google login** for new students. Before
  confirming enrollment, staff can switch all eligible new students in the
  review to **Manual login** or **Google login** in one action. Individual
  overrides are available. Existing accounts keep their saved method during
  ordinary enrollment, re-enrollment, and transfer.
- **Changes after enrollment.** Instructors can change a student's registered
  email or sign-in method directly within a batch they currently manage. Admins
  can also make authorized changes. The change uses identity and inbox checks
  before switching access. Instructors can complete an in-scope change without
  a separate admin approval. If a student cannot access their old inbox or
  sign in, staff use the school's existing identity check and record their
  confirmation. The student verifies the replacement inbox before access
  switches. Keep identity documents and private evidence outside application logs.
- **Instructor creation.** An admin can add an instructor with **Manual login**.
  Students and instructors set up for manual login use the same verification,
  temporary password, mandatory first-login change, and self-service reset flow.
- **Registration and Google verification.** Treat staff-created enrollment or
  instructor creation followed by activation as SkillBridge registration for
  this plan. Manual accounts verify through a SkillBridge email. Google-only
  accounts use the existing verified DNSC Google sign-in. Ask the evaluator if
  the course additionally expects a SkillBridge verification email for that path.
- **Admin recovery.** Plan email-based self-service reset for the designated
  password-based admin. Keep the existing DNSC sign-in email and deliver reset
  mail to the separate recovery inbox the project owner selected for that
  account. Verify ownership of the recovery inbox before enabling delivery and
  keep its address in private account configuration. Keep operator-assisted
  recovery as a fallback. A broader recovery settings workflow is future work.
- **Credential expiry.** Verification links and temporary passwords last
  **24 hours** from issuance. The first-login session that only allows a
  password change lasts **10 minutes**. Reset links last **30 minutes** from
  issuance. A used or replaced credential becomes invalid sooner.
- **Temporary password format.** New temporary passwords have exactly
  **10 characters**, with mixed case, a number, and one familiar special
  character. The generator avoids commonly confused characters.
- **Registered inbox.** Use the final email address saved during student
  enrollment or instructor creation for verification and temporary credential
  delivery. Send a reset link to that account's current verified registered
  email. Staff should review any suggested address before confirming that it is
  the person's real, reachable inbox.
- **Activity Logs.** Open to **My Activity** for every user. Instructors can
  switch to **My Students** for OJT activity in batches they currently manage,
  including students enrolled by an admin. Admins can switch to **Instructors**
  or **Students**. Show relative times such as **8 hours ago**. Record when a
  student submits a specific assessment and when the student explicitly signs out.
- **Deadline reminders.** Save reminders at **72, 48, and 24 hours** before the
  deadline for eligible students with unfinished required assessments. Check
  completion, current deadline, and batch access before creating each notice.
- **Local testing and Supabase.** Build and test locally first. If the work
  requires a Django migration, apply the reviewed migration to the verified
  existing Supabase database selected by the project owner, then verify the
  local app against it before handing it over for manual testing. Use disposable
  local PostgreSQL for rehearsals and automated suites. Document the reason for
  any new table. See [database design and migration](#database-design-and-localhost-testing).

## Decisions still open

| Decision | Proposed starting point | Question to resolve |
| --- | --- | --- |
| Notification and audit retention | The project owner agreed to the suggested retention approach. Use 90 days for routine notification history and 180 days for audit history as planning targets. Paginate the inbox and count unread notices independently of cleanup. | Confirm any school evidence holds and who can run cleanup before enabling deletion on the shared database. |
| Evaluator proof | Demonstrate staff-created activation, actual manual-account verification email, temporary credentials, first-login change, self-service reset, and verified DNSC Google sign-in. | Confirm whether staff-created activation is accepted and whether the evaluator expects SkillBridge emails for Google-only accounts or a separate public sign-up page. |

Treat these as decisions for the user, DNSC IT, or the evaluator where relevant.
Record the answer and its source here before implementing the affected behavior.
Request only public configuration details or the responsible contact during
planning. Keep passwords, client secrets, and real student records out of chat
and project documentation.

## Current starting point

- **Accounts.** Students and instructors use verified DNSC Google identities.
  Students need an eligible enrollment. Admins have password sign-in and
  operator-assisted recovery. The current admin password endpoint is role-gated.
  Student and instructor passwords and app-owned verification and reset email
  flows are proposed for Section I. [Authentication and recovery](AUTHENTICATION_AND_RECOVERY.md)
- **Enrollment and mail.** Instructor and admin enrollment share a preview and
  confirmation flow. Welcome and enrollment email use a durable outbox that
  distinguishes queueing from delivery. The current outbox stores rendered
  email bodies, which matters when introducing credentials or links.
  [Enrollment](IAMS_ENROLLMENT_IMPORT.md) · [Email delivery](ENROLLMENT_EMAIL_DELIVERY.md) · [Email model](../skillbridge-backend/api/models.py)
- **Notifications and audit.** The notification bell uses recipient-scoped SSE
  and browser-based read state. The focused review confirmed that a real retake
  approval appeared on an open student page, changed the badge from 1 to 2, and
  was recorded in admin batch history. Current coverage includes selected
  management actions. [Live data freshness](LIVE_DATA_FRESHNESS.md) · [Staff notifications](STAFF_NOTIFICATIONS.md) · [Student notifications](STUDENT_NOTIFICATIONS.md) · [Audit endpoint](../skillbridge-backend/api/management_views.py)

## 1. Real-time application notifications

### Per-user notification records

Proposed design. Store one notification row per recipient in PostgreSQL. If one
assessment publication notifies 30 students, each student has their own row and
read status. Verify the need for a dedicated table under the
[schema review](#review-the-schema-before-adding-a-table). The notification
history is separate from the activity audit trail
and from the short-lived SSE change events. An audited action can create a
notification linked to that event. SSE tells each recipient's open client to
refresh its list and badge from the stored records.

| Field | Purpose |
| --- | --- |
| `id`, `recipient_id` | Identify the notification and the single user who can view and update its read state. |
| Event type, message, and destination | Show what happened and where to go. Keep the destination subject to normal access checks. |
| Source event or reminder key | Link to the activity event where applicable and identify duplicate deliveries on retry. |
| `notified_at` | Server timestamp for when the notice becomes available in the recipient's inbox. Use this for labels such as **8 hours ago**. |
| `read_at` | Server timestamp for when the notice entered its current read state. An empty value means unread. |
| `first_opened_at` | Server timestamp for the first time the user opened that individual notice. Keep it empty until an individual open is recorded. |

Opening the bell shows the inbox and leaves read state unchanged. Opening an
individual notification records its first open and marks it read. **Mark as
read** and **Mark all as read** set read timestamps without filling the open
timestamp. The per-notification actions appear in the bell and Notification
History. **Mark all as read** applies across the user's inbox pages through the
latest notification in the displayed snapshot. A notice that arrives afterward
remains unread. **Mark as unread** clears `read_at` and keeps
the original open timestamp. Store exact server times and display readable
relative time with the exact Manila timestamp available in details. An open
timestamp records a click or open action and does not establish that the user
read the full message.

Use the authenticated user as the recipient for list, count, and update requests.
Keep read and open history private to that recipient in the proposed dashboard
design. Use a database uniqueness constraint for one delivery per recipient and
source key. Index and paginate recipient history by notification time and ID.
Check the query plan with representative data before adding a separate unread
index. Agree on notification history retention and the cutover from browser-only
read state before rollout. Preserve existing reminders during the transition and
avoid creating old notifications or read timestamps without evidence.
[PostgreSQL constraints](https://www.postgresql.org/docs/current/ddl-constraints.html) · [PostgreSQL multicolumn indexes](https://www.postgresql.org/docs/current/indexes-multicolumn.html)

### Checklist

- [ ] Demonstrate a new notification reaching a signed-in recipient on the same page without a refresh, route change, or reload. Reuse the existing SSE transport and verify it in the hosted release.
- [ ] Update the unread badge automatically for delivered notices and after read-state changes. Verify that reconnecting retrieves missed updates without creating duplicates.
- [ ] Add persistent per-user notifications, with notification, read, and first-open timestamps. Show **All** and **Unread** in the recipient's history with newest notifications first.
- [ ] Add **Mark as read**, **Mark as unread**, and **Mark all as read**. Verify individual open tracking separately from explicit read actions, preserving the original first-open timestamp on repeats or when marking unread.
- [ ] Verify that read state and counts agree across devices after the update. Test an unread notice arriving during **Mark all as read**, pagination, and unauthorized attempts to list or update another user's notifications.
- [ ] Schedule notices at 72, 48, and 24 hours before the deadline for eligible students with unfinished required assessments. Use Manila time for display and duplicate protection per recipient, assessment, and reminder window. Test deadline changes, submissions, retakes, and multiple worker runs.
- [ ] Define recipients and message content for the events below. Keep the notice and destination under existing role, batch, and program authorization.
- [ ] Have successful actions that require a notice record the audit event and durable notification consistently. Publish the live update after commit. Verify that failed transactions and retries produce no false or duplicate notice.

| Event | Proposed recipient and destination |
| --- | --- |
| Enrollment confirmed or account access activated | Affected account. Show onboarding status after sign-in, with the approved email flow for users who cannot sign in yet. |
| Assessment published or deadline approaching | Students eligible for that assessment. Link to the assessment list or detail with current availability. |
| Retake requested or decided | Authorized reviewing staff for a request. The affected student for the decision. |
| Required assessment results ready | The student whose completion and evidence gates are satisfied. |
| Placement approved, rejected, or status changed | Affected student or responsible coordinator, according to the approved notification policy. Keep internal remarks in authorized views. |
| Security event or credential change | Affected account or authorized admin as appropriate. Use email where the account has no active session. Keep credentials and recovery links out of in-app notices. |

## 2. Account creation and registration email verification

### Enrollment and sign-in flow

1. An instructor starts enrollment for an active batch they manage, or an admin
   selects an authorized active batch. Show the student ID, enrollment email,
   and the two sign-in choices in the single-student or import review. Default
   new rows to Google. In bulk review, offer **Apply login method to all new
   students**, with Google and Manual choices. Apply it across the full review,
   including rows on other pages. Show how many rows will change, keep personal
   overrides available after the bulk action, and summarize the final counts by
   method before confirmation. The review action only updates the draft. In the
   admin's add-instructor flow, show the instructor email and allow **Manual
   login** at creation.
2. Reconcile the row to the existing student account. Conflicting IDs, emails,
   and identity links require review. Confirming the batch creates or reuses the
   account and enrollment. For an existing account, show its configured method
   and leave it in place during ordinary enrollment, transfer, and re-enrollment.
3. For **Google**, require a validated DNSC Workspace identity and bind it to the
   approved account using the stable provider subject. Google proves identity.
   SkillBridge still decides role, approval,
   enrollment eligibility, and which methods the user can use. Handle first
   linking and changes through an approved account-ownership flow. A matching
   email alone must never link or merge accounts.
   [Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect)
4. For **Manual login**, accept a valid personal or school address and send a
   branded onboarding email to the final address saved during enrollment or
   instructor creation. It gives the sign-in address,
   a system-generated temporary password labeled as temporary, and a one-use
   verification link or code. A suggested email address needs staff review for
   ownership and deliverability before sending credentials. If delivery fails,
   keep access pending and allow authorized staff to review, correct, and resend.
   Address corrections invalidate earlier verification links and temporary
   credentials.
5. The student or instructor verifies the inbox and signs in with the temporary password.
   The backend starts a short-lived, restricted first-login session for setting
   a new password only. After the user sets a new password, retire the temporary
   credential and restricted session, then require a normal sign-in. Apply
   existing role and approval rules, including the student's enrollment check,
   before granting full access.

### Changes to an existing student's access

Use a separate student account action for registered email and sign-in method
changes. The API checks current enrollment and the instructor's
[managed-batch scope](../skillbridge-backend/api/management_access.py), including
ownership and program grants. Admins use their existing authority. Verify the
student's identity through an established school process. If the original inbox
is unavailable, use that process to verify the student before accepting a new
address. Keep the change pending if identity or delivery address cannot yet be
verified.

Keep the same student account and academic history. If the address changes,
verify the replacement inbox before making it the registered destination. Use
restricted setup to verify the replacement sign-in method before switching full
account access.
Once the approved change takes effect, invalidate obsolete credentials or links,
revoke affected sessions, and log the actor, student, and outcome. Check scope
again when applying a pending change so a transfer or revoked assignment cannot
leave an instructor with access to make the change later.

### Password requirements

> Password should be at least 8 characters, must have 1 special character, must have 1 small letter,1 capital letter, and 1 number

Apply this rule when generating a temporary password and when a manual-login
student or instructor sets, changes, or resets their SkillBridge password. Each
character type is a minimum of one. Use the same requirements in the form and
the backend. Keep Django's existing password checks in addition to this rule.

### Checklist

- [ ] Default new enrollment rows to **Google login**. Verify that **Apply login method to all new students** can switch all eligible rows to **Manual login** or **Google login** across review pages. Verify individual overrides, final counts, and preservation of existing account settings.
- [ ] Allow admins to choose Manual login when adding an instructor. Use the saved instructor email and the same first-login workflow as manual student accounts.
- [ ] Make enrollment confirmation and queued invitations safe to retry. Existing accounts retain linked identities and credentials during ordinary enrollment.
- [ ] Keep Google working for existing authorized accounts. Test an instructor applying an in-scope access change directly and rejection of a cross-batch request, a revoked grant, or an unverified replacement address. Verify session revocation and the audit record after an applied change.
- [ ] Send an app-owned email verification link or code to the approved registration address, including provider-only accounts if the evaluator requires it.
- [ ] Validate the recipient's email before granting full access in the applicable registration flow. Use a one-use, purpose-bound token that expires and is tied to the current address and account. Require explicit confirmation to consume it.
- [ ] Generate a unique temporary password with a secure random generator for every applicable account. Store only a password hash for authentication.
- [ ] Enforce the [password requirements](#password-requirements) for generated temporary passwords, first-login changes, later changes, and resets. Test an accepted password and a rejection for every missing requirement.
- [ ] Deliver temporary credentials automatically and only to the confirmed inbox. Encrypt any credential-bearing delivery payload needed for retries, restrict worker access, and discard the sensitive content when it is no longer needed. Review provider settings for secret link tracking and logging before release.
- [ ] Force a password change at initial manual sign-in. Deny general application APIs, ordinary token refresh, and SSE until verification and password change finish. Enforce this in the backend on every relevant entry point.
- [ ] Enforce the confirmed 24-hour verification and temporary-credential expiry and the 10-minute restricted first-login session. Invalidate older credentials on reissue, address change, or permanent password save. Test concurrent use and late delivery of an older email.
- [ ] Add the official SkillBridge logo and system name, project colors, and clear verification, temporary password, and sign-in instructions to responsive email templates. Check actual inbox rendering on phone and desktop.

## 3. Forgot Password and Reset Password

- [ ] Give students and instructors created with **Manual login** a **Forgot password?** flow using the verified registered email saved through enrollment or instructor creation. For Google account recovery, show general DNSC guidance without revealing account existence.
- [x] Verify that the sign-in chooser has equal-height Google and email/password controls with visible hover and keyboard focus, and that the dedicated password page sends users to the correct dashboard or onboarding step based on their authenticated role. Confirm that existing admin links still work.
- [ ] Add self-service reset for the designated password-based admin. Accept the existing sign-in email on the reset form and deliver only to that account's separately verified recovery inbox. Allow the form to request a reset without changing the destination. Verify that the admin can still sign in with the original address, that the recovery inbox is verified before delivery, and that another account cannot route reset mail to it. Keep assisted recovery available.
- [ ] Return a consistent response for accepted requests and limit attempts per account identifier and source as appropriate. Keep request responses and timing from exposing account existence.
- [ ] Send a branded email with a secure, single-use reset link valid for 30 minutes to the verified registered inbox. Keep an internal digest rather than the raw reset token in the recovery record. Bind validation to the intended account and reset purpose.
- [ ] Apply the [password requirements](#password-requirements) and Django's password validators and hashing when the user sets a new password. Consume the token and update the password in one transaction. Revoke earlier sessions and obsolete recovery credentials after success, and require a fresh sign-in.
- [ ] Display useful messages for request receipt, successful reset, and invalid or expired links. Provide a fresh request path. Test that reused, expired, wrong-purpose, and superseded tokens cannot change credentials.
- [ ] Notify the verified inbox after a successful password reset. Include support instructions for an unexpected change and exclude the new password. [OWASP password recovery guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html)
- [ ] Prove that a designated user receives an actual email, completes recovery without an administrator, and signs in with the new password. Record provider-only recovery instructions as a separate path. [OWASP password recovery guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html)

## 4. Activity logs and audit trail

### Dashboard views and filters

| Role | View buttons | What each view contains |
| --- | --- | --- |
| Student | **My Activity** | Their own history, including successful assessment submissions and explicit sign-outs. A student with only one view needs no scope switcher. |
| Instructor | **My Activity**, **My Students** | **My Activity** shows the instructor's own history. **My Students** shows OJT events for students in batches the instructor currently manages, including those enrolled by an admin. Filter by batch, student, date, and activity. Include submissions, retakes, and placement decisions within that batch. Keep students' sign-ins, sign-outs, and password activity private from instructors. |
| Administrator | **My Activity**, **Instructors**, **Students** | **My Activity** shows the signed-in admin's own history. **Instructors** and **Students** let an authorized admin browse activity for the selected role and search or filter by person, date, and activity. Use program or batch filters where useful. Apply separate permissions to sensitive security events. |

Use labeled buttons to switch views and a searchable person filter within a
staff view to find a specific account. Keep the dashboard on a short recent list
with a **View history** link for search, filters, and pagination. Start with **My
Activity** and load the staff views when selected. Reset pagination on scope or
filter changes and show the filtered count. [Collection UI guidance](../.agents/skills/skillbridge-collection-ui/SKILL.md)

The Activity Logs history uses a compact toolbar, removable filter chips, a desktop table, and stacked event rows in narrow layouts. All staff views include search, a Manila date range, category, specific action, and outcome. Staff views of other people include a batch selector. Students can search and filter their own events by date or activity category. The UI reuses the [collection filter dropdown](../skillbridge-frontend/src/components/GroupedFilterPanel.jsx) and [SkillBridge calendar picker](../skillbridge-frontend/src/components/instructor/ScheduleDateTimePicker.jsx) in date-only mode. **Outcome** appears under **More filters** and only pending, denied, or failed outcomes receive badges. The server continues to determine the events each role can access.

### Checklist

- [ ] Define the audit event record with actor ID or display name, role at the time of the event, action, module or transaction, readable description, timestamp, and status where applicable. Keep event data useful if an actor changes role or account status. Display relative times such as **8 hours ago** and make the exact Manila timestamp available in the row details.
- [ ] Record **Completed [assessment title]** after the backend successfully finalizes a student's submission. Link the event to the assessment and attempt, capture the title for history, and record one event per completed attempt even if the request is retried.
- [ ] Record **Signed out** when the student explicitly logs out. Add a server-side event to the sign-out path, which currently clears the browser session locally. Record session expiration separately if tracked. Leave ordinary tab closure out of the sign-out history.
- [ ] Record the additional events below automatically. Record security failures through the authorized security view.
- [ ] Add **Activity Logs** to each dashboard with **My Activity** as the default. Add the instructor's **My Students** view and the admin's **Instructors** and **Students** views with the filters above.
- [ ] Apply role and batch access before returning events, counts, and filter choices. Use the current [managed-batch rules](../skillbridge-backend/api/management_access.py) for instructor ownership and program grants. Limit student-event results to eligible enrollments and events in the batch the instructor can access. Never use a student ID by itself to scope an instructor's search.
- [ ] Verify that an instructor sees appropriate student events for a roster entry enrolled by an admin and cannot see a different batch's history, private account events, or history after losing the relevant access. Cover transfers, revoked grants, and stale open views. Verify that a student can access their own history and an authorized admin can find both instructor and student logs.
- [ ] Provide pagination, keyword search, and applicable date, role, action, module, and status filters. Validate filters and sort fields on the backend. Verify keyboard access, narrow layouts, filtered counts, and pagination resets after switching views or changing a filter.
- [ ] Give application users read-only audit access. Prevent ordinary record deletion, tampering, and modification through application routes. Establish a documented retention policy, restrict maintenance access, and preserve relevant evidence across account or batch changes.
- [ ] For audited actions that require a notice, create the appropriate recipient notification from the committed event. Test one student event, one coordinator event, and one admin event across the authorized and excluded views.
- [ ] Keep passwords, reset/verification tokens, raw authorization headers, answer keys, private evidence files, and unnecessary personal details out of the event schema and logs. Record sanitized outcomes and use limited-access security details when necessary. [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)

Suggested additional dashboard events:

| Role | Events worth showing |
| --- | --- |
| Student | Account or email verified, signed in, password changed or reset, enrolled in or moved to a batch, retake requested or decided, and placement decision recorded. |
| Instructor | In **My Activity**, show student enrollment, assessment publication or edits, retake review, and placement decisions performed by the instructor. In **My Students**, show submissions, retakes, and placement decisions for eligible students and batches. |
| Admin | Instructor added or approved, school program or role access changed, sign-in method changed, account archived or restored, and key enrollment, assessment, or placement records changed. Restrict security events such as failed sign-ins to authorized admins. |

Keep assessment answers, email secrets, and private decision remarks outside
dashboard summaries. A student's successful submission is an activity log
event. Send a notification only if the agreed recipient policy calls for one.

## Database design and localhost testing

### Review the schema before adding a table

- [ ] Inspect existing Django models, migration history, and callers. For each
  schema proposal, record what needs to be stored, who can access it, its
  lifecycle, and how the app reads it. Compare reusing a model, adding fields,
  and adding a table. Choose the simplest option that preserves existing
  behavior and meets the new requirements. [Existing models](../skillbridge-backend/api/models.py)
- [ ] Keep the existing `User` account and Django password hashing. Review
  whether expiring credentials need an independent record for issuance, revocation,
  and one-use validation. Review `ManagementAction` and its callers before adding
  audit storage. The notification table proposal is for durable per-recipient
  history and mutable read state. Compare it with the existing storage, whose
  `ChangeEvent` rows have a short SSE transport lifetime. Keep mail queueing in
  the existing outbox and review how sensitive deliveries will be protected.
  [Live data freshness](LIVE_DATA_FRESHNESS.md) · [Email delivery](ENROLLMENT_EMAIL_DELIVERY.md)
- [ ] For each necessary table or field, document the ownership rules, retention,
  constraints and indexes needed for actual queries, and the effect on existing
  rows. Prefer compatible, additive changes and test the upgrade from the
  currently applied schema with representative synthetic data.
- [ ] Keep database credentials and sensitive tables behind Django. Use the
  existing role, batch, and program checks and parameterized queries. For tables
  created or changed in a Supabase-exposed schema, verify Row Level Security
  and grants explicitly. Test that the Data API roles `anon` and `authenticated`
  cannot reach backend-only data and that normal Django requests still work.
  Keep connection secrets out of frontend configuration, logs, and tracked files.
  [Supabase API security](https://supabase.com/docs/guides/api/securing-your-api)

### Apply required migrations for manual localhost testing

**Connection check, 1 Dec 2026.** The configured Django connection passed
`SELECT 1` over TLS in a read-only transaction. Its project matches the Supabase
project documented for Railway. The project owner confirmed the existing
Supabase database as the target for required, reviewed Section I migrations.
[Railway release handoff](RELEASE_AND_RECOVERY_HANDOFF.md)

- [ ] Implement and test locally. When a schema change is necessary, review the
  checked-in Django migration and rehearse it on disposable PostgreSQL. Check
  migration consistency and run the affected tests there. Use synthetic rows
  to verify that both existing accounts and fresh accounts work.
- [ ] Verify that the local Django backend still points to the authorized
  Supabase database immediately before migration. Use a private, TLS-enabled
  connection. Because the target serves the Railway environment, verify the
  backup and recovery plan and that the schema change is compatible with
  existing records and the currently deployed release.
  [Supabase connection guidance](https://supabase.com/docs/guides/database/connecting-to-postgres)
- [ ] On the verified target, inspect `manage.py showmigrations api` and
  `manage.py migrate --plan`. Check the full pending set for unrelated changes
  before applying it. Apply only the reviewed Section I migration set and its
  reviewed prerequisites. Resolve any unrelated pending migration before running
  a command that would apply it. Verify the final migration state and keep
  Django migrations as the source of schema history. Use the disposable local
  database for automated suites.
  [Django migration commands](https://docs.djangoproject.com/en/6.0/ref/django-admin/#migrate)
- [ ] Start the local Django backend against the verified Supabase target and
  the frontend against that local API. Check health, an existing sign-in, the
  affected workflows, and role or recipient access with designated test data.
  Record the database environment label, applied migration names, localhost
  address, security checks, and manual test steps in the update log. If the
  feature requires no schema change, record that and verify the workflow on
  localhost. [Local setup and operations](LOCAL_SETUP_AND_OPERATIONS.md)

## Security and release gates

- [ ] Verify the approved expiry windows against server time. Verify that enrollment review changes require confirmation and that later account changes respect current batch scope, verified identity, and confirmed inbox ownership.
- [ ] Use HTTPS and approved Google origins. Keep local and hosted provider configuration separate.
- [ ] Use Django ORM queries or bound SQL parameters. Keep field names and ordering allowlisted and validate lengths/types for sign-in, enrollment, and log filters. Verify these controls with defensive local tests that use synthetic data. [OWASP SQL injection prevention](https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html)
- [ ] Test wrong-role requests, unauthorized batch access, invitation expiry and resend, denied provider linking, first-login restrictions, token reuse and concurrent reset, loss of access, and logging redaction. Verify current Google users and password-based admins retain appropriate access across migration.
- [ ] Rehearse with a disposable local or staging database and designated synthetic accounts. Recheck hosted API health, Google configuration, email worker and inbox delivery, scheduled jobs, and live SSE after Railway resumes. Record real results and any exclusions.
- [ ] Capture evidence for each Section I item. Record the actual branded emails with credentials and links masked, first-login access restriction, successful password recovery, and a split-screen workflow showing the actor, the recipient's changing unread badge, and the audit entry. Keep the recipient on the same page.
- [ ] Link the source files or screenshots and video timestamps to the [full checklist](IT_415_FINAL_SUBMISSION_CHECKLIST.md#ii-proof-of-feature-implementation). Update checked statuses after verifying the same release used for the demo.

## Suggested implementation order

1. Once coding is authorized, define the shared audit event and notification
   rules and implement the confirmed enrollment default, bulk switch, and
   account-change authority.
2. Deliver manual enrollment, branded verification, forced first-login password
   change, and self-service reset. Validate the existing Google and admin login
   behavior throughout this work.
3. Build dashboard audit views, read/unread state, scheduled reminders, and
   event notifications using the agreed role scopes.
4. Run the full Section I acceptance rehearsal and collect evidence. Cover the
   rest of the system when producing the final video and manual.

## Section I readiness check

The [course checklist](IT_415_FINAL_SUBMISSION_CHECKLIST.md#i-required-system-features)
records features verified by the localhost rehearsal and earlier delivery
evidence. Rerun the affected checks on the final release for the deployment and
demo requirements in Sections II and III.

| Area | Evidence still needed |
| --- | --- |
| Real-time notifications | Rehearse live SSE delivery, read state across sessions, and scheduled reminder execution on the resumed host. |
| Registration and temporary credentials | Show the updated branded messages in Gmail. Demonstrate manual instructor activation for the evaluator and confirm whether provider-only accounts or staff-created registration require additional evidence. |
| Forgot and reset password | Show the updated branded reset email in Gmail. Rehearse recovery for the designated admin after the recovery inbox is verified on the target release. |
| Audit trail | Capture the assessment submission and sign-out records, the permitted instructor and admin views, and the search/filter behavior in the submission demo. |

Hosted proof depends on restoring Railway access, the email worker, and
designated test accounts. The localhost rehearsal provides the feature evidence
while that deployment verification remains open.

The local implementation covers manual onboarding, verification,
first-password change, and self-service reset. Evaluator decisions, record
retention, and restored hosting remain checks for the affected rollout or final
evidence.

## Proposed companion changes for Section I

Keep student setup and announcements as two independently reviewable changes.
Student setup supports the registration journey. Announcements can demonstrate
the real-time notification and audit trail requirements. The course checklist
tracks its original requirements and evidence separately. Approval of the
behaviors below records planning decisions. See the [pause checkpoint](#pause-checkpoint)
for implementation status.

### Change A. Student setup and My Profile location editing

Use the four supplied student setup screenshots as the visual reference for
the green styling and existing Details, Location, Pin, and Review steps. Show
the enrolled program as read-only text with the code, full name, and institute
when available. Keep staff review for program changes. Replace the stay and
travel option buttons with accessible dropdowns, keep the permanent home
address visible, and show boarding address fields when applicable. Retain the
draft addresses, preferences, and pin when navigating back from Review.

Offer **Use my current location** and manual click, tap, and drag in setup and
My Profile. Request location only on that action. Keep manual placement available
after permission denial, timeout, or a weak estimate. Ignore a late result once
the student places or moves a pin. Save one confirmed pin in setup and apply My
Profile changes only on confirmation. Keep coordinates out of logs and analytics.
Check desktop and mobile with synthetic data, including keyboard selection,
back navigation, denied location permission, and profile persistence on reload.
[Program behavior](DYNAMIC_PROGRAM_PROFILES.md) · [Current profile behavior](STUDENT_PROFILE_LAYOUT.md)

**Confirmed.** If the OJT stay or its address changes, keep the saved pin
visible and ask the student to confirm or move it before saving. Keep the pin
for unrelated edits. A usable device estimate suggests a movable pin. A weak
estimate can center the map and prompt the student to place the pin manually.
Use **Continue** or **Save changes** to confirm the pin.

**Confirmed pin visibility.** Keep existing coordinate access for this update.
Students place or adjust a single
pin on a map. The system stores its latitude and longitude and uses it for
partner distances and location matching. The current shared staff student
detail screen does not show the exact pin. The coordinate-display component is
present in the source tree without a current screen caller. The scoped staff
recommendation API includes the stored address, which can contain the pin
coordinates. Keep the existing scope, student map, and server-side distance
calculation. Preserve the current staff screens.
[Student setup](../skillbridge-frontend/src/pages/student/StudentSetup.jsx) · [Staff detail screen](../skillbridge-frontend/src/components/StudentDetailModal.jsx) · [Staff recommendation API](../skillbridge-backend/api/views.py)

### Change B. In-app announcements

Plan title, message, publisher, publish date, optional expiry, audience preview,
edit, and withdrawal. Admins can publish to everyone or a selected audience.
Instructors can publish to active batches they currently manage. Validate publish
and read permissions on the server. Show matching announcements in the existing
bell, link to **View all announcements**, and reserve the dashboard banner for
important posts. Use the per-user notification plan for same-page delivery and
read status, and record publish, edit, and withdrawal in Activity Logs. Keep the
first release in-app. Test cross-batch visibility, instructor audience limits,
withdrawal and expiry, and the bell on desktop and mobile. Review existing storage
before approving any announcement migration.
[Per-user notification records](#per-user-notification-records) · [Audit trail](#4-activity-logs-and-audit-trail)

**Confirmed.** Admin audiences are **Everyone**, **Role**, **Program**, and
**Batch**. Instructors can select one or more of their own active batches. Users
who join later can see still-active announcements for their current audience in
**View all announcements**. The bell notice goes to users eligible at publication.
Recheck audience access in both places after a transfer.

Admins can set important banners for their selected audience and moderate posts.
Instructors can set important banners for their own active batches and edit or
withdraw their own posts while they have access. Ordinary edits preserve read
state. Publish an important correction again to send a fresh notice. Withdrawn
and expired posts leave the active views.

## Future work

**Microsoft login.** Deferred by the project owner. The course checklist
specifies verification and recovery behavior for applicable accounts and does
not prescribe a Microsoft sign-in option. If revisited, confirm available roles
and DNSC IT ownership of the organizational tenant, app registration, and
redirect URLs. Use a maintained OpenID Connect integration with authorization
code flow and PKCE, validate issuer, tenant, signature, audience, expiry, state,
and nonce as applicable, and bind the approved account through stable tenant
and user identifiers. Review account linking with DNSC IT.
[Microsoft claims validation](https://learn.microsoft.com/en-us/entra/identity-platform/claims-validation) · [Microsoft authorization code flow](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow)

## Update log

| Date | Update | Verification and remaining work |
| --- | --- | --- |
| 30 Nov 2026 | Recorded the current Section I planning baseline for the three sign-in options, manual student and instructor recovery, password rule, and role-scoped Activity Logs. | Markdown links checked. Open decisions are listed above and implementation acceptance checks remain open. |
| 30 Nov 2026 | Recorded the per-user notification table proposal and the behavior of notification, read, and first-open timestamps, including **Mark all as read**. | Reviewed the current notification menu, read-state hook, and SSE event model. Verified Markdown links and preserved checklist marks. Implementation and cross-device behavior remain open. |
| 30 Nov 2026 | Compared the four Section I plans with the course checklist and recorded remaining decisions and acceptance evidence. | Verified the 43 Section I items and review marks. Added decisions for the reminder schedule and credential expiry. Hosted and implementation checks remain open. |
| 30 Nov 2026 | Confirmed operator-assisted admin recovery for the first release and 72-, 48-, and 24-hour reminders for unfinished required assessments. Grouped the decisions for the first local implementation and final rollout. | Verified the Markdown links and preserved the review marks. Enrollment defaults, account-change authority, and credential expiry are open for confirmation. |
| 30 Nov 2026 | Deferred Microsoft login to future work. Section I enrollment now plans Google login and Manual login. | Reviewed the provider-neutral course requirements, verified Markdown links, and retained existing checkmarks. The three account decisions remain open. |
| 30 Nov 2026 | Confirmed Google as the new-student default with a bulk review switch, direct instructor account changes for students in currently managed batches, and the 24-hour, 10-minute, and 30-minute expiry windows. | Verified the Markdown links and preserved all course checkmarks. The first local slice is specified and awaits coding authorization. |
| 1 Dec 2026 | Added schema reuse and security review, local PostgreSQL rehearsal, and the Supabase migration and localhost handoff steps for required schema changes. | Reviewed existing models, project guidance, and official Supabase and Django references. Verified Markdown links and checklist marks. No migration or local app run in this documentation update. |
| 1 Dec 2026 | Recorded student setup and in-app announcements as separate proposed changes, with questions about pin confirmation, pin visibility, audiences, and publishing. | Reviewed the four screenshots, current setup and profile behavior, and notification scope. Verified Markdown links and preserved course checkmarks. Decisions are pending. |
| 1 Dec 2026 | Confirmed pin reconfirmation and suggestion behavior and the announcement audience, banner, and editing rules. Corrected the description of exact pin visibility. | Traced student setup, the shared staff detail screen, and the scoped staff API. Verified Markdown links and unchanged review marks. Staff coordinate exposure is the remaining choice for these two changes. |
| 1 Dec 2026 | Confirmed existing pin access and staff-created activation as the planned registration flow. Recorded Google verification scope, per-account admin recovery, proposed retention, and the Supabase connection result. | `SELECT 1` passed over TLS in a read-only transaction. The configured project matches the documented Railway project. No migration, account change, or email send. Admin mailbox ownership and the migration target remain to confirm. |
| 1 Dec 2026 | Confirmed the existing Supabase database for reviewed Section I migrations and a separate per-account admin recovery inbox. | Checked the migration files and found no Section I migration to apply yet. Verified Markdown links and checkmarks. Inbox ownership verification and any future migration are implementation steps. |
| 1 Dec 2026 | Renamed the implementation branch to `section-i-implementation`. Began student setup, durable notifications, Activity Logs, and announcements. Confirmed staff use the existing school identity check when students lose their old inbox or sign-in access. | Desktop and mobile browser checks passed for student setup and profile. The focused backend suite needs a deadline test fixture correction and lint found a banner render error. See the [pause checkpoint](#pause-checkpoint). |
| 1 Dec 2026 | Resumed Section I, fixed the checkpoint failures, implemented the account workflows, and applied the three reviewed migrations to the approved Supabase database. | Passed 47 focused PostgreSQL tests and desktop/mobile synthetic browser checks. Verified TLS, migration records and the four new tables' access restrictions. Local API health and the frontend sign-in route passed. Real inbox, Google, and hosted evidence remain open. |
| 1 Dec 2026 | Ran a real localhost Playwright rehearsal for onboarding, recovery, and live announcements. | The mail provider reported three test messages delivered. Verified reset-link replay rejection, a live badge update across two browser sessions, and the audit record linked to two scoped notices. The [course checklist](IT_415_FINAL_SUBMISSION_CHECKLIST.md#i-required-system-features) now has 33 checked items. |
| 1 Dec 2026 | Matched the two sign-in controls and unified manual student, instructor, and admin sign-in on a dedicated page. The legacy admin URL redirects to the shared form. | Chrome Playwright verified sizing, hover, focus, and navigation at 320, 390, and 1280 px. Mocked browser checks covered role redirects, first-password change, recovery, and rate-limit feedback. The isolated Django suite passed 21 tests, including all three roles on the shared endpoint. Frontend lint, build, and Node tests passed. |
| 1 Dec 2026 | Updated the [checked course PDF](../output/pdf/Capstone_Final_Submission_Checklist_SkillBridge_Checked.pdf) to match the current Section I checklist. | Verified 33 checked and 10 open boxes against the Markdown checklist. Rendered all 11 pages and confirmed that the only visual changes were 18 new checkmarks on pages 1–3. |
| 1 Dec 2026 | Reused the instructor approval card for newly generated enrollment, account verification, access change, and password recovery emails. Switched new temporary passwords to 10 characters with one familiar symbol. | Rendered all eight variants in local Chrome at phone and desktop widths. The updated layout still needs direct inbox rendering evidence. |
| 1 Dec 2026 | Confirmed individual **Mark as read** and **Mark as unread** actions in the bell and added those controls for saved notices and current reminder summaries. Clarified the branded reset email's instructions. | The focused Django suite passed 17 tests, including recipient scope, all three reminder windows, the exact 30-minute reset cutoff and replacement link, and scoped activity search for all three roles. Chrome Playwright passed at 375 and 1440 px with mocked requests for notification actions, keyboard focus, expiry feedback, and activity filters. Eight frontend read-state tests, lint, and build passed. Hosted reminder execution, the updated email's inbox rendering, and the final audit demonstration remain open. |
| 1 Dec 2026 | Verified the remaining Section I course features in Chrome against local Django and disposable PostgreSQL. Updated the course checklist and PDF review copy to 43 of 43. | Verified generated mail at desktop and phone widths, password reset feedback, live notifications and read state, three reminder windows, and audit records with scoped search and filtering. See the [localhost Chrome rehearsal](#localhost-chrome-rehearsal) for test scope and remaining release evidence. |
| 1 Dec 2026 | Rounded the SkillBridge logo in the shared email header. | Verified the generated verification and reset emails in Chrome at 375 and 1280 px. Gmail rendering remains a release check. |
| 2 Dec 2026 | Added consistent page gutters to instructor and admin Activity Logs history. Improved dashboard cards, responsive filter spacing, and the readability of event details and timestamps. | Checked both staff dashboards and history pages in local Chrome at 320, 375, 768, and 1440 px with synthetic activity. Verified scope controls, search, batch filtering, clearing filters, pagination, and long event names. |
| 2 Dec 2026 | Implemented the compact Activity Logs toolbar and responsive table across all staff history tabs. Added a simpler set of filters for students' personal history and reused the shared filter dropdown and Manila-date picker. | Local Chrome with synthetic activity covered all three roles, scope switching, date selection and focus return, batch choices, outcome and category filters, clearing filters, pagination, and long event names at 320, 768, and 1440 px. |
| 2 Dec 2026 | Applied the same 44 px filter controls and plain toolbar to all three Activity Logs routes. Updated the verification and reset emails and screens, student retake submission and review feedback, notification and announcement detail dialogs, and the content-sized batch archive review. | Chrome covered all three Activity Logs routes, recovery feedback, the rendered email buttons, opening notices without leaving the current page, and retake confirmation. The batch closeout flow saved a report and archived a synthetic batch against local Django. Fourteen credentials and activity tests passed in isolated SQLite. |
| 2 Dec 2026 | Unified the sign-in, verification, and recovery cards. Added password visibility controls, scoped validation messages, and a distinct expired-link screen. Aligned the branded email layout with the recovery screens. | Local Chrome passed sign-in, recovery help, and Section I verification and reset regressions. Eight credential tests passed on an isolated Django database. Live inbox rendering remains a release check. |
| 2 Dec 2026 | Moved the student dashboard Activity Logs card into the dashboard's shared width and padding. | Playwright measured matching left and right edges between Activity Logs and the dashboard grid at 390, 1024, 1440, and 1920 px with synthetic data. |
| 2 Dec 2026 | Clarified why an unlocked combined assessment score of 0% produces no position suggestions. The student dashboard and Results page use the same explanation. | Scoring, ranking, and placement eligibility rules are unchanged. |
| 3 Dec 2026 | Allowed personal email addresses for Manual login in student enrollment, instructor creation, and supported account changes. Kept the DNSC domain requirement for Google login and added Spam, Junk, and Trash guidance to recovery and verification feedback. | 63 isolated Django tests passed, including invitation correction, verification, and re-enrollment. Local Chrome with mocked APIs verified personal-email entry, bulk switching spreadsheet rows to Manual login, and the recovery guidance. Frontend lint and build passed. |
| 3 Dec 2026 | Reviewed Section I for a GitHub merge. Kept the production branch at its current release while Railway was unavailable. | Vercel returned HTTP 200 and the Railway health endpoint returned HTTP 404. Recheck the matched hosted frontend and backend, account mail, and the reminder scheduler when Railway resumes before publishing to `main`. |
| 3 Dec 2026 | Consolidated live activity and notification refreshes with the existing post-commit events for assessment submission and batch publication. A saved notice and its assessment refresh now share the same delivery. | The focused PostgreSQL run passed 85 tests for Realtime, account workflows, notifications, and enrollment. Local Chrome passed Section I and sign-in smoke tests. Frontend lint, build, and 369 unit tests passed. |
| 3 Dec 2026 | Added a live password checklist under the new-password field for first sign-in and password reset. | Local Chrome verified that each check updates while typing and clears when the user deletes a required character. Reviewed the layout at 320, 375, and 1440 px. |
| 3 Dec 2026 | Fixed Enrollment emails to show manual verification invitations and accept personal addresses for Manual login. A reissued invitation replaces the previous credentials. | PostgreSQL regression checks covered queued history, background sending with a mocked provider, safe reissue, and duplicate-send protection. Frontend lint for the changed component and the Vite build passed. |
| 12 Dec 2026 | Verified the shared student map control, setup-to-profile pin retention, live password rules, manual invitations, program category assistance, individual results and position editing before publishing. | 427 frontend tests and 137 isolated PostgreSQL tests passed. Chrome covered the changed workflows, including personal-email enrollment, bulk switching and the resend warning. Lint, build, Django checks and migration drift checks passed. GPS and mail delivery were simulated. Hosted verification remains separate. |

## Pause checkpoint

### UI follow-up paused on 2 December 2026

- Branch `section-i-implementation`. The Activity Logs, account recovery, student retake, notification and announcement, and archive dialog changes are preserved as workspace edits. No commit, push, deployment, or shared database change was made during this follow-up.
- Verified in local Chrome that Activity Logs works for all three roles at 320, 768, and 1440 px. The focused Section I browser regression passed at 375 and 1440 px, including verification and reset feedback. Rendered both email buttons at 320 and 720 px. The separate notice and retake checks passed for all three notice roles and at both retake widths. Frontend lint and build, a final targeted lint check, and 14 isolated Django tests passed.
- The existing instructor cycle test verified the compact review at desktop and phone sizes, then saved a report, archived a synthetic batch, and downloaded all three formats. The broader cycle test stopped at the later **Archive partner** control. Other broader browser suites stopped at older dashboard, enrollment, or fixture expectations. Live inbox rendering remains unverified.
- Resume by checking Git status and running the focused admin **Review & archive batch** check. Update the disposable browser fixture or its route to select the batch’s institute and program before opening the admin review. Run the same geometry and keyboard checks for both staff roles and record the result. Each task-owned test server exited through its test wrapper.

Resumed on 2 December 2026. The focused admin and instructor archive dialogs
passed at 1440 × 950, 375 × 600, and 812 × 375 with a scoped disposable Django
fixture. The checks covered sizing, the review checkbox, and dismissal of the
nested confirmation by keyboard.

Paused and resumed on **1 December 2026** at the owner's request. The notes below
record the state at the pause. See [resumed work](#resumed-work) for subsequent
changes. The local and GitHub branches were `section-i-implementation` at
`88ebf1c`. The implementation is preserved as uncommitted workspace changes.
The 19 previously staged assessment files retain their original index entries.
No commits, pushes of implementation code, deployment, email delivery, or
shared database migration were performed.

### Work in the workspace

- Student setup shows the enrolled program as read-only text. The four-step
  flow uses native stay and travel dropdowns and preserves draft addresses,
  selections, and the pin on return from Review. Setup and My Profile share a
  Leaflet map with one-time device location and manual pinning. My Profile asks
  users to confirm the pin when the OJT stay changes.
- Activity history extends the existing `ManagementAction` table with actor
  snapshots, descriptions, status, and an optional idempotency key. Backend
  and dashboard work in progress includes personal history, currently managed
  student activity, admin role views, successful submission entries, explicit
  sign-out, and scoped retake events.
- Draft migration `0046_activity_and_notifications` adds the durable
  notification inbox. A separate table holds each recipient's delivery, read,
  and first-open timestamps because the SSE event table is short-lived and
  browser reminders previously stored read state on the device. The new table
  denies access to Supabase Data API roles. The bell and inbox use the existing
  live invalidation path. Some projected reminders still use browser state.
- Draft migration `0047_announcements` adds announcement content and its batch
  relation. A shared post needs a separate record for edits, expiry, withdrawal,
  and audience checks for people who join after publication. The relation
  supports targeting multiple batches. The post and relation deny Data API
  access. Publisher preview, dashboard banners, and scoped bell delivery are
  in the working tree. Keep student setup and announcements independently
  reviewable when organizing the changes.

### Checks that ran

- The synthetic Playwright setup and profile suite passed with zero page
  errors. It covered setup at 375px and 1440px, back navigation, permission
  denial, timeout, weak estimates, late replies after manual placement, one
  final profile write, reload persistence, and profile layouts from 320px to
  1440px. Leaflet, the device location API, and the server responses used
  fixtures. The test server stopped after the run.
- Frontend lint and a production build passed for the earlier setup and
  profile slice. The later lint run found a React purity error in
  `ImportantAnnouncement` from calling `Date.now()` in render and an unused
  lint directive. The complete branch still needs a fresh production build.
- The focused SQLite suite found 25 tests. Django's system check passed and
  24 tests passed. The deadline job test stopped while building its fixture
  because `Assessment.created_by` is required. The suite included announcement
  scope, read/open timestamps, explicit sign-out, profile recovery, and the
  existing enrollment-to-assessment journey. Disposable PostgreSQL and
  migration rehearsals remain pending.

### Exact next step

1. Recheck Git status and this checkpoint. Add `created_by=self.instructor` to
   the synthetic deadline fixture and fix the banner's React purity error and
   unused lint directive. Rerun the focused suite, lint, and full frontend build.
2. Rehearse both draft migrations on disposable PostgreSQL and test scope
   changes, notification reconnects, reminder windows, and announcement
   publication on desktop/mobile. An existing disposable PostgreSQL runtime
   is available under the local `work/defense_audit/postgres-runtime` directory.
3. Finish the enrollment login-method choices, manual verification and first
   password change, reset, staff access changes, designated admin inbox
   verification, remaining notification event coverage, and retention handling.
   Confirmed account decisions are above. Actual inbox and hosted checks are
   still pending.
4. Only after local verification, apply the reviewed migrations to the
   authorized Supabase database and verify against localhost. Keep all newly
   affected course checklist marks open until the required evidence is recorded.

## Resumed work

- Corrected the synthetic deadline fixture and the dashboard announcement expiry
  render. The original 25-test focused SQLite suite passed after those fixes.
- Added staff-selected manual sign-in during enrollment and instructor creation,
  inbox verification, one-use temporary-password setup, self-service recovery,
  and scoped staff-assisted changes for a student's address or method.
  Existing users keep their method. Manual accounts use Django password hashes.
  Google sign-in binds the verified provider subject to the authorized account
  on sign-in when provided by Google.
- Migration `0048_account_credentials` extends `User` and adds
  `AccountChallenge`. A challenge needs its own lifetime, purpose, inbox
  binding, and single-use record, independent of account status or mail retries.
  The challenge stores a token digest and is private to Django. The existing
  outbox holds encrypted mail bodies while delivery is pending and clears
  credential-bearing content when delivered, superseded, cancelled, or expired.
- Added activity and notices for enrollment, account verification or password
  changes, and placement decisions. Private placement remarks and recovery
  addresses stay out of dashboard activity. Retained the existing legacy
  reminder projections while durable inbox coverage is rolled out.
- The email worker scans for due assessment reminders once per minute. The
  scheduler rechecks the current deadline, batch eligibility, and completed
  attempts, and uses a unique key for each recipient and reminder window.
- Account mail needs a Fernet key in private `ACCOUNT_MAIL_ENCRYPTION_KEY` on
  the web process and mail worker when debug mode is off. Configure
  `ADMIN_RECOVERY_ACCOUNT` and `ADMIN_RECOVERY_EMAIL` privately. The designated
  admin must request and confirm the recovery-inbox verification before resets
  can be delivered. Keep actual credentials and inbox addresses out of Git.
- Local lint and production build passed after the account UI was added.
  The SQLite compatibility run completed 84 tests with four PostgreSQL-only
  skips. The focused PostgreSQL suite passed 47 tests covering account actions,
  recipient scope, inbox timestamps, deadline idempotency, the existing
  enrollment-to-assessment journey, and committed change events. The rehearsal
  upgraded PostgreSQL from migration `0045` and verified the four new tables
  use row-level security with direct Data API grants revoked. The Section I
  browser test passed at 375px and 1440px with synthetic API responses for first
  password change, reset request, announcement publication, read state, and
  instructor activity scopes and filters. The final focused SQLite runs also
  passed the assisted recovery, email schema, and student search regressions.

### Shared database and manual testing

- Took a schema-only snapshot of the two existing tables affected by the
  migration. Verified the configured Supabase project over TLS. Applied
  `0046_activity_and_notifications`, `0047_announcements`, and
  `0048_account_credentials` in one transaction on 1 December 2026.
  Verified each migration record and all four new tables' access restrictions.
- Open [local SkillBridge](http://localhost:5173/login). The local frontend
  responds and the backend's [health endpoint](http://127.0.0.1:8000/api/health/)
  confirms the Supabase connection. Anonymous requests to the activity,
  notifications, and announcements endpoints returned HTTP 401. Use approved test
  accounts for manual workflows. The admin recovery destination is configured privately. The
  account owner still needs to verify that inbox through the admin dashboard.
- Test enrollment with a new manual account and an existing Google account,
  then verify the invitation, first password change, and reset. Open the
  notification bell as an eligible student while a coordinator publishes an
  announcement. Compare read state in two sessions. Check **My Activity**
  after a submission and explicit sign-out, and **My Students** from both a
  managing and an unrelated instructor account.
- The shared email worker was left stopped for this local handoff to avoid
  processing existing queued mail. Actual inbox delivery, production Google,
  the hosted reminder schedule, and hosted same-page SSE still need evidence.
  Before the real credential-mail test, review [Brevo's transactional preview retention](https://help.brevo.com/hc/en-us/articles/4415743225746-Configure-a-custom-retention-period-for-your-transactional-logs-and-email-previews)
  and verify how the provider handles verification-link tracking.
- The final submission checkmarks still reflect the reviewed release evidence.
  School guidance on retention exceptions and the evaluator's registration
  expectations remain open.

### Localhost acceptance with the mail provider

- Playwright used the actual local frontend and Django API with a disposable
  database. The test fixture provisioned a manual student with the approved Gmail
  inbox. Ordinary enrollment still requires a DNSC address.
- The real email worker sent the verification message with a generated temporary
  password, the reset link, and the password-change confirmation. The provider
  reported all three delivered. Browser
  automation used the same links generated by the test outbox. Chrome inbox
  access stopped because the tool could not verify the current URL. Direct
  Gmail rendering and clicking from the inbox remain open.
- Verified that an unverified account could not sign in, verification enabled
  restricted login, the temporary password required replacement, and the
  temporary password stopped working after the change. Verified a reset
  through the real local endpoint, rejection of a second use of the same link,
  invalidation of the old password and session, and sign-in with the new password.
  Earlier PostgreSQL tests also covered expired and replaced verification links.
- An instructor published a batch announcement while the student stayed on the
  dashboard in a separate browser session. The unread badge increased without
  navigation or refresh. A student from another batch received a not-found
  response for the announcement. The instructor audit record stored the action,
  role, description, and success status and linked to two recipient notices.
- Ordinary staff enrollment review returned an invalid row for the Gmail address
  and a ready row for a synthetic DNSC address with manual login selected.
- Hosted SSE, full scheduler behavior, reset expiry, the designated admin inbox,
  live DNSC Google sign-in, and the remaining audit and checklist evidence are
  still open.
- The database and outbox used here were disposable. The shared production
  database, shared outbox, and configured admin recovery inbox were left alone.

### Localhost Chrome rehearsal

On 1 December 2026, Chrome Playwright used the current Vite frontend and real
Django endpoints with a disposable PostgreSQL database. The rehearsal used
synthetic admin, instructor, student, and out-of-scope student accounts.
Railway, the shared database, and outbound email were outside this run.

- The real enrollment API accepted a reviewed manual student. Chrome rejected
  the temporary password before verification, required a change after
  verification, and rejected the old temporary password after that change.
- The generated verification and reset emails displayed the official logo,
  project name, and workflow instructions at 375 and 1280 pixels without
  horizontal overflow. Chrome used the actual saved outbox bodies.
- The reset page rejected an expired link and a reused link, accepted a fresh
  link, displayed the expected messages, and allowed sign-in with the new
  password. The previous cutoff test verified expiry at exactly 30 minutes.
- A published announcement arrived in open Chrome sessions without a reload.
  One session's read and unread actions reached the second session. Opening
  the item saved the first-open timestamp and linked the original activity.
  The out-of-scope student could neither open the announcement nor update the
  recipient's notification.
- The local background worker generated 72-, 48-, and 24-hour reminders for
  eligible students. A second run created no duplicates. Chrome displayed all
  three notices. The test ran the scheduled worker entry point twice with
  outbound mail disabled.
- Completing a real assessment and signing out from the profile menu created
  audit records. Search and the action filter found the assessment record in
  student, instructor, and admin views. A student outside the batch was
  denied access to the instructor's student view. Assessment completion is
  stored using its student-facing label, such as `Completed Assessment 1`.

Final release evidence still includes the Railway worker, hosted SSE delivery,
and the current branded emails rendered in Gmail. See the
[Section I readiness check](#section-i-readiness-check).
