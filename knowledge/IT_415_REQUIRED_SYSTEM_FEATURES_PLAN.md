# IT 415 Section I Implementation Checklist

[Full Sections I–VI checklist](IT_415_FINAL_SUBMISSION_CHECKLIST.md#i-required-system-features)

Planning only. This file describes proposed changes and the evidence needed to
check off Section I. The full checklist tracks the existing review status.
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
  a separate admin approval.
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
| Notification and audit retention | Start durable notifications from rollout. Propose 90 days for routine notification history and 180 days for audit history, subject to school or course requirements before cleanup is enabled. Paginate the inbox and maintain the recipient-scoped unread count independently of the cleanup schedule. | Confirm the periods, any records that need to be retained longer, and who can maintain sensitive security records. |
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
timestamp. **Mark all as read** applies across the user's inbox pages to the
unread notices available when the server processes the action. A notice that
arrives afterward remains unread. **Mark as unread** clears `read_at` and keeps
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
4. For **Manual login**, send a branded onboarding email to the final address
   saved during enrollment or instructor creation. It gives the sign-in address,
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

All four course requirements have a work plan. The current course review
records 15 of 43 Section I items as checked. Treat a checked item as evidence of
the reviewed behavior and rerun affected checks on the final release. See the
[course checklist](IT_415_FINAL_SUBMISSION_CHECKLIST.md#i-required-system-features)
for the running status.

| Area | Evidence still needed |
| --- | --- |
| Real-time notifications | A committed action appears for the intended user in the open hosted app. Show the unread badge, read and unread actions across sessions, the actual scheduled reminder, and the matching audit entry. |
| Registration and temporary credentials | Use one manual-login student and one manual-login instructor. Demonstrate actual branded emails, verification, limited access before the first password change, and invalidation of the temporary password. Confirm the evaluator's rules for provider-only accounts, staff-created accounts, and registration. |
| Forgot and reset password | Demonstrate actual email delivery and self-service reset for both manual-login roles and the designated password-based admin after the admin mailbox is confirmed. Verify expiry and single use. |
| Audit trail | Demonstrate a successful assessment submission and explicit sign-out, the agreed scope of the instructor and admin views, required fields and filters, and denial of unauthorized access or changes. |

Hosted proof depends on restoring Railway access, the email worker, and
designated test accounts. Confirm host and provider behavior on staging or
the intended release before marking any newly implemented requirement complete.

The first local implementation has confirmed account decisions and can focus
on manual onboarding, verification, first-password change, and self-service reset
once the user authorizes coding. Evaluator decisions, record retention, and
restored hosting remain checks for the affected rollout or final evidence.

## Proposed companion changes for Section I

Keep student setup and announcements as two independently reviewable changes.
Student setup supports the registration journey. Announcements can demonstrate
the real-time notification and audit trail requirements. The course checklist
tracks its original requirements and evidence separately. Approval of the
behaviors below records planning decisions. Implementation is pending.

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
