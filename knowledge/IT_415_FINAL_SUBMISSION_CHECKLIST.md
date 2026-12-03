# IT 415 Final Submission Checklist

SkillBridge | Application Development and Emerging Technologies | Web-based system

Source: `Capstone_Final_Submission_Checklist_Updated.pdf`, Sections I–VI.
This Markdown copy follows the course checklist's order and mirrors the checked PDF.
Checked items reflect evidence available in the review. Blank items may be partial,
missing, pending verification, or outside the web-based project scope. Nothing in
the [Section I implementation checklist](IT_415_REQUIRED_SYSTEM_FEATURES_PLAN.md)
counts as complete until it is implemented and verified.
See its [update log](IT_415_REQUIRED_SYSTEM_FEATURES_PLAN.md#update-log) for
decisions, changes, and verification results from each update.

The demo video, user manual, and GitHub repository must cover **all project
features, modules, and user roles**. For every required feature, provide a source
link or actual screenshots and demonstrate the feature in the video.

## I. Required system features

The review currently marks **43 of 43** Section I items based on localhost and
earlier mail-delivery evidence. See the
[Section I readiness check](IT_415_REQUIRED_SYSTEM_FEATURES_PLAN.md#section-i-readiness-check)
for remaining decisions and the evidence required to mark the other items.
See the [local implementation and verification](IT_415_REQUIRED_SYSTEM_FEATURES_PLAN.md#resumed-work)
and [manual testing handoff](IT_415_REQUIRED_SYSTEM_FEATURES_PLAN.md#shared-database-and-manual-testing).
The [localhost acceptance record](IT_415_REQUIRED_SYSTEM_FEATURES_PLAN.md#localhost-acceptance-with-the-mail-provider)
identifies the checked account behaviors and the remaining live evidence.
The [Chrome rehearsal](IT_415_REQUIRED_SYSTEM_FEATURES_PLAN.md#localhost-chrome-rehearsal)
records the latest results. Hosted deployment and submission evidence appear
in Sections II and III.

**SkillBridge testing notes.** Implement and test locally first. Review existing
models before adding tables and document the reason for each schema change. If a
change requires a migration, rehearse it on disposable PostgreSQL, apply the
reviewed Django migration to the verified Supabase target for localhost testing,
and verify the local app, database access controls, and affected workflows before
the manual test handoff. See the
[database design and migration checklist](IT_415_REQUIRED_SYSTEM_FEATURES_PLAN.md#database-design-and-localhost-testing).
The configured Supabase connection passed a read-only TLS check. The project
owner selected this existing database for reviewed Section I migrations after
local rehearsal and backup review.

### 1. Application notifications (real-time)

- [x] Implement real-time notifications that appear without manually refreshing or reloading the page.
- [x] Receive and display new notifications automatically while the user is logged in.
- [x] Use Firebase, WebSockets, Server-Sent Events (SSE), or another suitable asynchronous mechanism.
- [x] Use Cron Jobs or scheduled background tasks for time-based notifications, where applicable.
- [x] Automatically update the notification badge or unread count without reloading.
- [x] Allow users to view notifications and mark them as read or unread.
- [x] Ensure notifications are relevant to user roles, activities, and transactions.
- [x] Integrate relevant system activities and transactions from the Activity Logs with notifications.

**SkillBridge implementation notes.** The saved notification inbox tracks when
each notice became available, when it was marked read, and when it was first
opened. The bell and Notification History support **Mark as read**,
**Mark as unread**, and **Mark all as read**. Existing dashboard reminder
summaries keep their state in the current browser.

The dedicated worker scans for reminders about once a minute and creates them
at **72, 48, and 24 hours** before the deadline for eligible students with
unfinished required assessments. The local worker entry point delivered all
three reminder windows to Chrome and a second run created no duplicates.
The hosted worker still needs a check after Railway resumes.
The plan proposes retaining routine notification history for **90 days** and
audit history for **180 days**, with cleanup subject to the applicable school
or course requirements.

**Acceptance criteria.** The intended recipient must receive and see a triggered
notification automatically without refreshing, reloading, or navigating away.

### 2. Email verification – account creation and registration

- [x] Implement email verification for newly registered users.
- [x] Send an email verification link or code to the registered email address.
- [x] Validate the email address before granting full account access.
- [x] Implement expiration and validation mechanisms for verification links or codes.

Staff-created enrollment or instructor creation followed by activation is the
planned registration path. The checked email-validation item reflects the
existing verified DNSC Google identity check. The SkillBridge manual-account
verification flow passed locally. Confirm whether the evaluator expects a
separate verification email for Google-only accounts.

#### For accounts created by an administrator

- [x] Automatically generate a secure temporary password.
- [x] Automatically send temporary credentials to the registered email address.
- [x] Require the user to change the temporary password upon first login.
- [x] Restrict access to main functionalities until the required password change is completed.
- [x] Ensure temporary credentials expire or become invalid after successful password reset.

**SkillBridge implementation notes.** Default new students to **Google login**.
Before confirming enrollment, staff can switch all eligible new rows to
**Manual login** or **Google login** together and override individual rows.
Existing accounts retain their sign-in method during ordinary enrollment.
Instructors can make verified email or sign-in changes directly for students in
their currently managed batches. Admins can add instructors with **Manual
login**. Send verification and temporary credentials to the email saved during
enrollment or instructor creation. Verification links and temporary passwords
last **24 hours**. The restricted first-login password-change session lasts
**10 minutes**. New temporary passwords have exactly **10 characters**,
including one special character. Microsoft sign-in is listed under
[future work](IT_415_REQUIRED_SYSTEM_FEATURES_PLAN.md#future-work).

**Password rule for manual student and instructor accounts.**

> Password should be at least 8 characters, must have 1 special character, must have 1 small letter,1 capital letter, and 1 number

Apply the rule to generated temporary passwords, first-login password changes,
later password changes, and self-service resets. See the
[implementation checklist](IT_415_REQUIRED_SYSTEM_FEATURES_PLAN.md#password-requirements).

#### Email template requirements

- [x] Include the official project logo and system name.
- [x] Use official branding and color scheme.
- [x] Provide clear verification or activation instructions.
- [x] Maintain a professional and responsive email layout.

New messages reuse the green SkillBridge instructor approval card with the
official project logo and short instructions specific to enrollment,
verification, or recovery. Chrome rendered the generated verification and reset
messages at 375 and 1280 pixels with a loaded logo, visible instructions, and no
horizontal overflow. A Gmail check on the final release is still due.

**Acceptance criteria.** Verification and temporary credential delivery must work
through actual email transactions. Administrator-created accounts must require a
password change on first login where that flow applies.

### 3. Email verification – forgot and reset password

- [x] Implement a functional Forgot Password feature.
- [x] Allow users to request a reset using their registered email address.
- [x] Automatically send a secure password reset link or verification code.
- [x] Implement expiration for reset links or codes.
- [x] Ensure reset links or codes can only be used once.
- [x] Allow users to securely create a new password.
- [x] Display appropriate success and error messages.
- [x] Use a professional email template consistent with project branding.

**SkillBridge implementation notes.** Self-service reset applies to students
and instructors set up for **Manual login**. Send the reset link to the account's
current verified registered email. The link is valid for **30 minutes** and can
be used once. Enforce the same password rule during reset.
The designated password-based admin uses the same reset form. The account
keeps its DNSC sign-in email and must verify its separate recovery inbox before
it can receive reset mail. Operator-assisted recovery remains available.

**Acceptance criteria.** Users must be able to recover SkillBridge password accounts
through actual email verification without manual administrator intervention.

### 4. Activity logs and audit trail

- [x] Implement a functional activity logging and audit trail mechanism.
- [x] Automatically record relevant system activities and transactions.
- [x] Record activities performed by different user roles.
- [x] Integrate relevant logged activities with application notifications.
- [x] Restrict access to activity logs to authorized users.
- [x] Protect logs against unauthorized modification or deletion.
- [x] Provide search and filtering functionalities.

#### Required activity log information

- [x] User ID or name.
- [x] User role.
- [x] Action performed.
- [x] Module or transaction involved.
- [x] Activity description.
- [x] Date and time.
- [x] Activity or transaction status, where applicable.

Examples include account creation and registration, login and logout, record
creation, modification and deletion, transaction processing, approvals and
rejections, status changes, and administrative actions. The localhost rehearsal
verified automatic assessment and sign-out records, along with search and
action filtering in student, instructor, and admin views.

**SkillBridge implementation notes.** Open every dashboard's Activity Logs to
**My Activity**. Students see their own history. Instructors can switch to **My
Students** to see OJT events in the batches they currently manage, including
students enrolled by an admin. Admins can switch to **Instructors** or
**Students** and filter by person. Show relative timestamps such as **8 hours
ago** with the exact Manila timestamp available. Record the assessment title
for each successfully completed submission and log explicit student sign-out.
Student sign-ins, sign-outs, and password events stay private from instructors. See the
[Activity Logs plan](IT_415_REQUIRED_SYSTEM_FEATURES_PLAN.md#4-activity-logs-and-audit-trail)
for the controls, permissions, and acceptance checks.

**Acceptance criteria.** Relevant activities and transactions are recorded
automatically. Activities that require user notification trigger the corresponding
application notification.

**Proposed companion work.** Student setup and My Profile improvements support
the registration journey. In-app announcements can provide another example of
live notifications and audit entries. Review them as two separate changes. The
pin confirmation flow, existing coordinate access, announcement audiences, and
publishing rules are confirmed.
See the [companion change plan](IT_415_REQUIRED_SYSTEM_FEATURES_PLAN.md#proposed-companion-changes-for-section-i).

## II. Proof of feature implementation

- [ ] For every required feature, provide a GitHub repository link to the relevant source code, file, or implementation, or actual screenshots showing the feature.
- [ ] Demonstrate each required feature in the submitted system demo video.

The evidence must show the feature working. Show the transaction in the video
alongside any source links or screenshots supplied as supporting proof.

## III. Required documentation and file submission

### 1. System demo video (.mp4)

- [ ] Introduce the project, including its name and purpose.
- [ ] Demonstrate all project features, modules, functionalities, and end-to-end workflows, including those specific to the capstone project scope.
- [ ] Demonstrate all system perspectives based on different user roles.
- [ ] Demonstrate actual system transactions and all required features in Section I.
- [ ] Demonstrate real-time notifications without refreshing the page.
- [ ] Demonstrate registration and email verification.
- [ ] Demonstrate administrator-created accounts and forced password changes, where applicable.
- [ ] Demonstrate Forgot Password and Reset Password functionalities.
- [ ] Show actual branded email templates received through email.
- [ ] Demonstrate Activity Logs and Audit Trail.
- [ ] Ensure the video is clear, readable, and properly organized.
- [ ] Submit in .mp4 format.

The video must cover every system feature and user role.

### 2. System user manual (.pdf)

- [ ] Cover page with project title and official branding.
- [ ] Table of contents.
- [ ] System introduction, overview, purpose, and intended users.
- [ ] Minimum hardware and software requirements, where applicable.
- [ ] System access or installation instructions.
- [ ] Account registration, login, and email verification instructions.
- [ ] Forgot Password and Reset Password instructions.
- [ ] Step-by-step instructions for all project features, functionalities, modules, and workflows, including project-specific features beyond Section I.
- [ ] Instructions covering all applicable user roles and perspectives.
- [ ] Actual system screenshots with corresponding descriptions and instructions.
- [ ] Common issues and troubleshooting guidelines.
- [ ] Submit in .pdf format.

Use screenshots and instructions from the final system version.

### 3. GitHub repository

- [ ] Complete, functional source code for all project features, modules, and user roles, including frontend, backend, and integrations, where applicable.
- [x] Properly organized files and folders.
- [x] Database schema, migrations, or initialization scripts, where applicable.
- [x] Required dependencies and configuration instructions.
- [x] README.md file.
- [ ] Repository access granted to the evaluator.

#### README.md requirements

- [x] Project name and description.
- [ ] Complete list and descriptions of all system features and modules, including project-specific functionalities beyond Section I.
- [x] Technologies and frameworks used.
- [x] System requirements.
- [x] Installation and configuration instructions.
- [x] Database setup instructions, where applicable.
- [x] Environment variable configuration guide, where applicable.
- [x] Instructions for running the system locally.
- [ ] Hosted system or landing page URL.
- [ ] Development team members.

Keep credentials and sensitive information out of the repository. Provide an
environment configuration template such as `.env.example` where applicable.

### 4. System deployment and executable files

| Project type | Required submission |
| --- | --- |
| Web-based system | Functional hosted system URL |
| Android mobile application | Hosted web landing page URL and downloadable `.apk` |
| Windows desktop application | Hosted web landing page URL and downloadable `.exe` or installer |
| Hybrid or multi-platform system | All applicable hosted URLs and installation files |

#### A. Web-based system

- [x] Deploy the complete web application to a functional hosting platform.
- [ ] Submit the publicly accessible hosted system URL.
- [x] Configure database and backend services properly.
- [ ] Ensure all required features work in the deployed version.
- [ ] Ensure accessibility through supported browsers.
- [ ] Provide designated test accounts for all applicable roles.

Existing hosting and database setup are checked. Railway is intentionally paused.
Recheck the live site and its integrations after Railway resumes.

#### B. Android mobile application

Outside SkillBridge's web-based project scope.

- [ ] Generate a functional, installable .apk file.
- [ ] Ensure installation and access on supported Android devices.
- [ ] Ensure required backend services are accessible.
- [ ] Create and deploy a professional web landing page showcasing the mobile application.
- [ ] Include a functional APK download button on the landing page.
- [ ] Submit the actual .apk file and hosted landing page URL to the LMS.
- [ ] Provide designated test accounts for all applicable roles.

#### C. Windows desktop application

Outside SkillBridge's web-based project scope.

- [ ] Generate a functional .exe file or installer.
- [ ] Ensure installation and execution on supported Windows devices.
- [ ] Include required dependencies or installation instructions.
- [ ] Configure database and backend services, where applicable.
- [ ] Create and deploy a professional web landing page showcasing the desktop application.
- [ ] Include a functional application download button on the landing page.
- [ ] Submit the actual .exe file or installer and hosted landing page URL to the LMS.
- [ ] Provide designated test accounts for all applicable roles.

## IV. Web landing page requirements

This section applies to mobile and desktop groups. Its items are retained for
comparison with the original checklist and are outside SkillBridge's web scope.

### 1. Header and navigation

- [ ] Official project logo and system name.
- [ ] Functional navigation menu and accessible download button.
- [ ] Consistent project branding.

### 2. Hero section

- [ ] Project title and tagline or brief description.
- [ ] Actual application preview or screenshot.
- [ ] Prominent download or installation button.

### 3. About the system

- [ ] System overview, purpose, and objectives.
- [ ] Problem addressed by the system.
- [ ] Intended users and beneficiaries.

### 4. System features

- [ ] Core functionalities and brief descriptions of each major feature.
- [ ] Relevant icons, illustrations, or actual screenshots.

### 5. Application screenshots

- [ ] Actual application screenshots showing different modules and user perspectives.
- [ ] Clear and organized application previews.

### 6. System demo video

- [ ] Embedded demo video or accessible video link.
- [ ] Functional video playback or viewing access.

### 7. System requirements

- [ ] Supported operating systems and versions.
- [ ] Minimum hardware and storage requirements, where applicable.
- [ ] Internet connectivity and additional software dependencies, where applicable.

### 8. Download and installation

- [ ] Functional download button for the .apk file or .exe installer.
- [ ] Application version information.
- [ ] Step-by-step installation instructions.
- [ ] Instructions for accessing the application after installation.

### 9. User manual and documentation

- [ ] Functional link or download button for PDF user manual.
- [ ] Accessible installation and troubleshooting guides.

### 10. Development team

- [ ] Names of project members.
- [ ] Assigned roles and responsibilities.
- [ ] Institutional affiliation.

### 11. Footer

- [ ] Project name and branding.
- [ ] Copyright information.
- [ ] Relevant contact or support information.
- [ ] Functional navigation or resource links.

### Landing page technical requirements

- [ ] Responsive design for desktop, tablet, and mobile browsers.
- [ ] Professional, consistent, user-friendly interface.
- [ ] Consistent branding, typography, and color scheme.
- [ ] Functional navigation, buttons, and external links.
- [ ] Optimized images and media files.
- [ ] Properly hosted and publicly accessible URL.
- [ ] No unfinished sections, placeholder content, or broken links.

**Acceptance criteria.** Visitors can understand the system, explore features,
view screenshots, watch the demo, access the manual, and download the application.
Applicable groups must also submit the installer itself to the LMS.

## V. System test accounts

- [ ] Administrator account.
- [ ] Regular user account.
- [ ] Additional accounts for other system-specific roles.
- [ ] Functional login credentials.
- [ ] Sufficient sample data to demonstrate transactions and functionalities.

| User role | Email or username | Password or sign-in instructions |
| --- | --- | --- |
| Administrator | | |
| Student | | |
| Instructor / OJT coordinator | | |

Populate the evaluator submission through an approved private channel using
designated test accounts only. Keep credentials and real personal data out of
this repository.

## VI. Final submission checklist

### A. Required system features

- [x] Real-time notifications without page reload.
- [x] Automatically updated notification count.
- [ ] Email verification for registration.
- [ ] Automated temporary password generation, where applicable.
- [ ] Forced password reset upon first login, where applicable.
- [ ] Forgot Password functionality.
- [ ] Secure password reset functionality.
- [ ] Branded email templates.
- [ ] Activity Logs and Audit Trail.
- [ ] Integration of activity logs with application notifications.
- [ ] Proof of implementation for each required feature.

### B. Documentation and source code

- [ ] System demo video (.mp4) covering all features and user roles.
- [ ] System user manual (.pdf) covering all features and user roles.
- [ ] Complete GitHub repository link with all system functionalities.
- [x] README.md and installation instructions.
- [x] Database schema or migration files, where applicable.
- [ ] Designated test accounts for all applicable roles.

### C. Deployment requirements

- [ ] Web: Functional hosted system URL.
- [ ] Android: Functional .apk file, hosted landing page URL, and functional APK download button.
- [ ] Windows: Functional .exe file or installer, hosted landing page URL, and functional application download button.
- [ ] Hybrid: All applicable hosted URLs, installation files, and landing page requirements.
