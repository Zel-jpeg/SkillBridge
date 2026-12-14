<p align="center">
  <img src="docs/skillbridge-logo.svg" width="112" height="112" alt="SkillBridge logo">
</p>
<h1 align="center">SkillBridge</h1>

<p align="center">
  OJT placement decision support for Davao del Norte State College<br>
  <a href="https://skillbridgeph.online/"><strong>Open SkillBridge</strong></a> ·
  <a href="#local-development">Local setup</a> ·
  <a href="#user-roles-and-access">Sign-in and roles</a>
</p>

SkillBridge helps coordinators match students with On-the-Job Training (OJT) positions. Students complete skills assessments and compare partner openings. Coordinators review the evidence behind each recommendation, check capacity and record a placement decision. Administrators manage institutional access and shared catalogs.

The system covers assessment, recommendation, placement decisions, and recommendation-cycle history. It does not track internship attendance, training hours, or OJT completion.

## Contents

- [Key capabilities](#key-capabilities)
- [User roles and access](#user-roles-and-access)
- [Technology and architecture](#technology-and-architecture)
- [Repository structure](#repository-structure)
- [Local development](#local-development)
- [Configuration](#configuration)
- [Assessment and recommendation workflow](#assessment-and-recommendation-workflow)
- [Verification](#verification)
- [Deployment and operations](#deployment-and-operations)
- [Documentation](#documentation)
- [Development team](#development-team)
- [Development conventions](#development-conventions)
- [Licensing and acknowledgments](#licensing-and-acknowledgments)

## Key capabilities

- **Accounts and secure access.** Staff enroll students and add or approve instructors. Assigned Google accounts use a verified DNSC identity. Manual invitations use branded email verification and temporary credentials, with a required password change before normal access. Manual account recovery uses a single-use reset link. The designated administrator can use self-service recovery after verifying a separate inbox. Authorized staff can review or change eligible students’ sign-in method or email address.
- **Dashboards and personal workspace.** Each role has its own dashboard, navigation, notification history, and activity views. Students confirm their enrollment profile, add or update contact and address information, and pin their location for distance and map views.
- **Institution and program management.** Administrators manage institutes, programs, accounts and instructor grants. Assigned staff work with institute-shared skills and versioned competency frameworks, skill categories, and tags for their programs.
- **Batch enrollment and cycle history.** Staff create and manage program batches, enroll individual students or review spreadsheet imports, monitor enrollment mail, and transfer or re-enroll eligible students. An administrator handles transfers between instructors. Batch closeout, archives, reactivation and historical records retain earlier assessment and decision evidence. Existing institute-shared batches preserve their full mixed-program rosters.
- **Assessment management.** Staff author and schedule multiple-choice, true/false, and identification assessments. Per-assessment settings control required completion and inclusion in competency evidence. Staff can save drafts, publish, duplicate, archive or restore eligible assessments, and use question category and tag suggestions during authoring.
- **Question Bank.** Publishing saves a private assessment template. Staff can preview a version, adapt its questions and answers for a new batch, or reuse individual questions. Unchanged copies keep their version. Edits to a colleague’s shared assessment create a separate private template.
- **Questionnaire exchange.** AIKEN and SkillBridge text formats support import and export. For Excel and CSV imports, staff can review answer keys, keep unresolved labels in drafts and confirm category suggestions before publishing. Staff can also copy shared institute skills into the target program.
- **Assessment attempts and retakes.** Students follow the timed question, review and submit flow. Server validation, interruption handling, saved attempt history, scoped time extensions, and staff review of retake requests support recovery and fairness.
- **Competency results and maps.** Students see individual assessment results and combined category evidence for the current batch. Completion and freshness checks control access to ranked matches. Students can inspect position requirements, score details, and map and distance views, then see saved placement decisions and previous batch records.
- **Partners and availability.** Partner profiles and position totals carry over between batches. Authorized staff can review previous totals, confirm capacity across active batches and archive unavailable openings. Office contact details are staff-only.
- **Assignment board.** Staff can filter waiting students by match and slot availability, review recommendations, and assign, transfer or remove placements. Dragging a card or selecting a position opens a review. The API checks scope, eligibility and shared capacity before saving. A failed transfer preserves the existing approval.
- **Reports and analytics.** Staff see scoped assessment, competency, placement and capacity results, including geographic placement views. Reports offer CSV and PDF exports, with spreadsheet export in placement reporting. Administrators can refresh recommendations, review model readiness and diagnostics, select an available active preprocessing model, and run comparisons on synthetic workflow data.
- **Live notifications, announcements and activity.** The notification bell and history update automatically and support read, unread, and mark-all-as-read actions. The worker creates scheduled reminders for unfinished required assessments. Staff can preview, publish, edit and withdraw announcements for authorized audiences. Role-scoped Activity Logs support search and filters, and relevant audit events link to affected users’ notices.
- **Durable email delivery.** The outbox queues branded account, enrollment, verification, password and access notices. Authorized staff can review delivery status and retry eligible enrollment notices. A queued job and a provider-accepted message have separate statuses from confirmed delivery.

## User roles and access

| Role | Sign-in | Main responsibilities |
| --- | --- | --- |
| Student | Verified `@dnsc.edu.ph` Google identity or activated manual account, as assigned by staff | Confirm an approved enrollment, set up a profile, take assessments, review results and recommendations, request retakes, and see placements and previous batch records. |
| Instructor / OJT coordinator | Verified `@dnsc.edu.ph` Google identity or activated manual account, with active and approved instructor access | Manage owned batches in assigned programs, enroll students, maintain authorized competency and catalog records, author assessments, review retakes, and make placement decisions. |
| Administrator | Individual email and password | Manage institutes, programs, users, instructor grants, shared catalogs, assessments and batches. Review reports, placement and activity across authorized scopes and maintain recommendations. |

Authorization is enforced by the Django API. Program grants, batch ownership, enrollment, account state, and record eligibility determine access; frontend navigation reflects those rules. Shared catalog visibility does not itself grant placement eligibility.

Staff assign a sign-in method during enrollment or account creation. SkillBridge has no public self-registration form.

- **Continue with DNSC Google Account** requires a verified `@dnsc.edu.ph` account.
- **Sign in with email and password** supports administrators and manual accounts. Students and instructors assigned manual sign-in can use their registered personal or school email. Open the invitation, verify your email, sign in with the temporary password, and choose a new password.
- **Forgot password?** sends eligible accounts a single-use reset link that expires after 30 minutes.

## Technology and architecture

| Layer | Implementation |
| --- | --- |
| Web client | React 19, React Router 7, Vite 8, Tailwind CSS 4 |
| Client data and UI | Axios, React Aria Components, TanStack Table, Recharts |
| Reports and files | jsPDF, jsPDF AutoTable, SheetJS |
| API | Django 6, Django REST Framework, Simple JWT |
| Database | PostgreSQL, managed through Django models and migrations |
| Matching and text processing | NumPy, scikit-learn TF-IDF/cosine similarity, selectable spaCy or Stanza preprocessing, deterministic regex fallback |
| Live updates | Django Server-Sent Events (SSE), recipient-scoped invalidation events, and visible-page revalidation |
| Optional integrations | Google OAuth, Supabase Storage, Brevo email delivery, and a separately gated Supabase Realtime pilot |
| Hosting configuration | Vercel for the frontend; Railway/Railpack with Gunicorn, gevent, and WhiteNoise for the backend |

The React client calls the Django REST API through a shared Axios client. Django owns authentication, authorization, grading, recommendation generation, placement validation, and persistence. PostgreSQL stores business records, evidence, audit events, and queued email notices. External providers support specific features; application authentication uses Django JWTs.

Frontend queries reuse cached data and reconcile it with the API through SSE invalidations and periodic visible-page refreshes. Generated reports and model comparisons remain explicit snapshots. The optional Realtime pilot is disabled by default and is separate from the normal SSE transport.

Exact dependency versions are recorded in the frontend [manifest](skillbridge-frontend/package.json) and [lockfile](skillbridge-frontend/package-lock.json), backend [base requirements](skillbridge-backend/requirements.txt), and [local runtime lock](skillbridge-backend/requirements-local.lock.txt).

## Repository structure

```text
SkillBridge/
├── skillbridge-frontend/
│   ├── src/
│   │   ├── api/              # HTTP client, session renewal, cache, live updates
│   │   ├── components/       # Shared and role-specific interface components
│   │   ├── context/          # Session and notification providers
│   │   ├── hooks/            # Data access and workflow hooks
│   │   ├── pages/            # Student, instructor, administrator, and shared pages
│   │   ├── router/           # Role-aware client routing
│   │   └── utils/            # Imports, exports, formatting, and domain helpers
│   ├── public/               # Static images, map assets, and vendor resources
│   ├── tests/                # Browser fixtures and workflow checks
│   └── vercel.json           # SPA rewrites and hosting headers
├── skillbridge-backend/
│   ├── api/
│   │   ├── management/       # Email worker and maintenance commands
│   │   ├── migrations/       # Versioned database schema changes
│   │   ├── models.py         # Domain models and database constraints
│   │   ├── urls.py           # API route definitions
│   │   ├── scoring.py        # Assessment grading and ranking integration
│   │   └── test_*.py         # API, integrity, scope, and regression tests
│   ├── core/                 # Django configuration and isolated test settings
│   ├── scripts/              # Data preparation and verification utilities
│   └── manage.py
├── knowledge/                # Current technical contracts and operating guides
├── refs/                     # Architecture, database, and capstone references
├── outputs/                  # Research, evaluation, and review artifacts
├── .agents/skills/           # Project-specific development and review workflows
├── AGENTS.md                 # Repository working conventions
├── railway.toml              # Backend web-service configuration
└── railway-email-worker.toml # Separate email-worker configuration
```

## Local development

The following commands use **PowerShell** and start from the repository root. The backend and frontend run in separate terminals. See [local setup and operations](knowledge/LOCAL_SETUP_AND_OPERATIONS.md) for detailed recovery guidance and environment-specific notes.

End users need a device with an up-to-date web browser, an internet connection for hosted use, and the sign-in method assigned to their account. Allow the Google pop-up when using DNSC Google sign-in. Laptop or desktop screens give staff more room for tables, maps, and assessment editors. The project does not specify a measured end-user CPU, RAM or storage minimum.

### 1. Install prerequisites

- Git.
- Python **3.13** and pip. The checked-in hosted runtime selection is in [`.python-version`](skillbridge-backend/.python-version); the local lock targets Windows Python 3.13.
- Node.js **24** and npm, matching the documented local reference runtime.
- PostgreSQL server and command-line tools. The documented local reference uses PostgreSQL **17**.
- A Google OAuth web client registered for the local frontend origin if you need DNSC Google sign-in.

Use a dedicated local development database. Existing student records and hosted databases are not development or test fixtures.

### 2. Create a local database

With a local PostgreSQL administrator account:

```powershell
createuser -U postgres --pwprompt --createdb skillbridge_local
createdb -U postgres -O skillbridge_local skillbridge_local
```

Enter a new local password when prompted. The role's `CREATEDB` permission supports disposable Django test databases; it is a local development convenience.

### 3. Configure and start the backend

```powershell
cd skillbridge-backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements-local.lock.txt
.\venv\Scripts\python.exe -m pip check

# Create the environment file only if one does not already exist.
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Edit the new `.env` before proceeding:

- Replace `SECRET_KEY` with a newly generated private value. You can generate one locally with `python -c "import secrets; print(secrets.token_urlsafe(50))"`.
- Set `DB_NAME`, `DB_USER`, and `DB_PASSWORD` for the database created above; use `DB_HOST=127.0.0.1` and `DB_PORT=5432`.
- Keep `DEBUG=True`, `ALLOWED_HOSTS=localhost,127.0.0.1`, and `FRONTEND_URL=http://localhost:5173` for this local setup.
- Set `GOOGLE_OAUTH_CLIENT_ID` if testing real Google sign-in.
- Keep external email credentials blank and `ENROLLMENT_SMTP_FALLBACK=False` for synthetic local work.

After confirming that the configuration points to the dedicated local database:

```powershell
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py createsuperuser --email local-admin@example.invalid --name "Local Admin" --role admin
.\venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Choose a new administrator password interactively. No default credentials are provided. The local lock includes spaCy Medium and its English model; installation downloads the model rather than downloading it during a request. A smaller base installation can use `requirements.txt`, with optional preprocessing packages described under [configuration](#configuration).

### 4. Configure and start the frontend

In a second terminal, from the repository root:

```powershell
cd skillbridge-frontend
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
npm ci
npm run dev -- --host localhost --port 5173 --strictPort
```

The frontend `.env` should contain:

```dotenv
VITE_API_URL=http://127.0.0.1:8000
VITE_GOOGLE_CLIENT_ID=
VITE_SUPABASE_REALTIME_PILOT=false
```

`VITE_API_URL` is the API server origin, without an `/api` suffix. For Google sign-in, use the same public web client ID in frontend `VITE_GOOGLE_CLIENT_ID` and backend `GOOGLE_OAUTH_CLIENT_ID`, and register `http://localhost:5173` as an authorized JavaScript origin. Restart Vite after changing its environment values.

Open [the local application](http://localhost:5173). The [email and password form](http://localhost:5173/login/password) serves administrators and manual accounts. Older `/admin/login` links redirect there. The [backend readiness probe](http://127.0.0.1:8000/api/health/) checks database connectivity.

An empty local database has no enrolled students or approved instructors. Use the administrator workflows to configure institutes and programs, add or approve instructors, assign program access, and prepare batches and enrollments. Use isolated test fixtures for account email flows when external delivery is disabled. Real Google sign-in requires a verified DNSC identity and the account’s approval and enrollment rules still apply.

## Configuration

Safe templates are provided in [backend `.env.example`](skillbridge-backend/.env.example) and [frontend `.env.example`](skillbridge-frontend/.env.example). Preserve existing environment files and keep populated files out of version control. Every `VITE_*` value is browser-visible; database passwords, service keys, and signing secrets belong only in backend configuration.

| Area | Variables / files | Purpose |
| --- | --- | --- |
| Django runtime | `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS` | Private application key, development mode, and accepted hosts. |
| PostgreSQL | `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | Application database connection. `DB_CONNECT_TIMEOUT`, `DB_SSLMODE`, and `DB_SSLROOTCERT` control connection behavior and TLS. |
| Origins | `FRONTEND_URL`, `CORS_ALLOWED_ORIGINS` | Exact frontend origins permitted to call the API. |
| Trusted proxy | `TRUSTED_PROXY_COUNT` | Leave at `0` locally. Set on a hosted system only after verifying the proxy chain. |
| Google sign-in | `GOOGLE_OAUTH_CLIENT_ID`, `VITE_GOOGLE_CLIENT_ID` | Matching public OAuth web client IDs for backend verification and frontend sign-in. |
| Frontend API | `VITE_API_URL` | Backend server origin used by the shared Axios client. |
| Optional images/evidence | `SUPABASE_STORAGE_URL`, `SUPABASE_STORAGE_SERVICE_KEY`, `COMPANY_IMAGE_BUCKET`, `RETAKE_EVIDENCE_BUCKET` | Backend-managed image storage and private retake evidence. Image-free partner management works without Storage configuration. |
| Optional email delivery | `BREVO_API_KEY`, `BREVO_SENDER_EMAIL`, `BREVO_WEBHOOK_SECRET`, `BREVO_ACCOUNT_EMAIL_RESERVE`, `EMAIL_TIMEOUT` | Configure the durable Brevo HTTPS worker and authenticated delivery events. The template also documents optional settings for the legacy isolated SMTP diagnostic path. |
| Manual account mail and designated admin recovery | `ACCOUNT_MAIL_ENCRYPTION_KEY`, `ADMIN_RECOVERY_ACCOUNT`, `ADMIN_RECOVERY_EMAIL` | Keep the Fernet key private and consistent between the backend and email worker. Set the designated admin’s sign-in account and independent recovery inbox privately, then verify that inbox in SkillBridge. |
| Optional Realtime pilot | `REALTIME_PILOT_*`, `SUPABASE_REALTIME_*`, `VITE_SUPABASE_REALTIME_PILOT` | Separately provisioned, restricted pilot; leave disabled for ordinary development. |

The default selected NLP preprocessor is **spaCy Medium**. `requirements-nlp-spacy.txt` installs the pinned spaCy/Medium resources. `requirements-nlp.txt` adds Stanza and the SBERT MiniLM comparison runtime. Run `python scripts/prepare_nlp.py --download` from the backend to provision and verify the model files before running comparisons. Admins can compare Medium, Stanza and MiniLM on the synthetic workflow. Live settings support Medium and Stanza. When Stanza fails, matching tries Medium. If Medium is unavailable, matching uses the deterministic fallback and records which model actually ran. NLP preprocessing supports text matching without changing identification-answer grading.

See [NLP runtime verification](knowledge/NLP_RUNTIME_VERIFICATION.md), [image storage](knowledge/PROFILE_IMAGES.md), [email delivery](knowledge/ENROLLMENT_EMAIL_DELIVERY.md), and the [Realtime pilot](knowledge/SUPABASE_REALTIME_PILOT.md) for feature-specific configuration.

## Assessment and recommendation workflow

1. **Prepare the program.** Administrators configure institutional access. Authorized staff maintain competency definitions, partner openings, program eligibility, and numerical position requirements.
2. **Prepare the batch.** Staff enroll students, author or import questions, map questions to categories, and publish assessments with the appropriate timing and completion settings.
3. **Grade the assessment.** The backend validates question and answer ownership before saving. Unanswered questions contribute zero against the full categorized question set. Identification answers use exact matching after trimming and lowercasing.
4. **Combine eligible evidence.** Submitted, unflagged, included assessments contribute raw and maximum category totals. Combined percentage is `100 × sum(raw scores) / sum(maximum scores)`, rather than an average of assessment percentages. Assessment-level history remains separate.
5. **Apply completion and freshness gates.** Active enrollment/batch rules, required assessment completion, profile review, finalized evidence, and current ranking inputs govern recommendation availability. Stale recommendations can be hidden while valid competency results remain readable.
6. **Rank eligible positions.** Program-scoped matching uses the batch's recorded framework and exact category identities. Personal order prioritizes requirement coverage, then requirement-demand alignment, then supporting NLP/location similarity, with stable IDs resolving ties.
7. **Review and decide.** Coordinators review suggestions or make permitted manual assignments. Approval separately checks authorization, enrollment, eligibility, freshness, existing decisions, and capacity, then preserves decision evidence. Cycle closeout retains assessment, recommendation, and decision history.

The retained **60% category / 25% NLP / 15% location** hybrid score is a legacy/reference metric; it does not determine current assessment-led personal order. Coverage, text similarity, and recommendation rank are decision-support measures, not success probabilities. Meeting all listed numerical minimums does not guarantee suitability or automatically approve a placement.

The detailed contracts are [assessment submission integrity](knowledge/ASSESSMENT_SUBMISSION_INTEGRITY.md), [assessment-led recommendations](knowledge/ASSESSMENT_LED_RECOMMENDATIONS.md), [scoped matching inputs](knowledge/SCOPED_RECOMMENDATION_INPUTS.md), and [recommendation-cycle scope](knowledge/OJT_CYCLE_SCOPE_REVIEW.md).

## Verification

### Frontend

From `skillbridge-frontend/`:

```powershell
npm run lint
npm run build
node --test "src/**/*.test.mjs"
```

These run ESLint, create the production bundle in `dist/`, and execute the source Node tests. Browser workflow fixtures live in `tests/` and require separate Python Playwright tooling and a browser runtime. Read each fixture's configuration before running it; fixtures use different ports and synthetic API/database setups. See [local verification guidance](knowledge/LOCAL_SETUP_AND_OPERATIONS.md#isolated-verification).

### Backend: isolated checks

In a dedicated PowerShell test terminal, from `skillbridge-backend/`, prevent loading the application `.env` and use synthetic settings:

```powershell
$env:PYTHON_DOTENV_DISABLED='1'
$env:DEBUG='True'
$env:SECRET_KEY='synthetic-test-only-secret'
.\venv\Scripts\python.exe manage.py check --settings=core.test_settings
.\venv\Scripts\python.exe manage.py makemigrations --check --dry-run --settings=core.test_settings
.\venv\Scripts\python.exe manage.py test api.tests api.test_submission_integrity api.test_multiple_assessments api.test_combined_competency api.test_assessment_led --settings=core.test_settings
```

`core.test_settings` uses in-memory SQLite and local-memory email. It supports focused unit/API checks but cannot establish PostgreSQL locking, cross-process event behavior, or production-provider behavior.

### Backend: PostgreSQL regression suite

In the same isolated test terminal, configure a **disposable localhost test database** and a development role with permission to create it:

```powershell
$env:SB_TEST_DB_NAME='test_skillbridge_local'
$env:SB_TEST_DB_USER='skillbridge_local'
$env:SB_TEST_DB_HOST='127.0.0.1'
$env:SB_TEST_DB_PORT='5432'
# Supply SB_TEST_DB_PASSWORD privately in this terminal when required.
.\venv\Scripts\python.exe manage.py test api --settings=core.sse_postgres_test_settings --noinput
```

These settings use `SB_TEST_DB_*` rather than the application credentials and require a database name beginning with `test_`. Django creates and destroys the test database; never point this command at a database containing records you need to retain. Close the test terminal afterward so its synthetic settings do not affect normal development.

Local tests verify the exercised behavior. Live Google sign-in, email delivery, hosted concurrency, backup/restore, and institutional LMS interoperability require their own acceptance checks.

## Deployment and operations

Open [skillbridgeph.online](https://skillbridgeph.online/) in a browser. Choose **Continue with DNSC Google Account** for an assigned institutional Google identity or **Sign in with email and password** for an activated manual account. Evaluators should obtain designated test accounts privately from the project team.

| Service | Production configuration |
| --- | --- |
| Frontend | Vercel serves [skillbridgeph.online](https://skillbridgeph.online/). Set `VITE_API_URL` to the Railway web origin without an `/api` suffix. |
| API and background jobs | Railway runs the Django web service, email worker and NLP worker. The [API health endpoint](https://skillbridge-production-1e3c.up.railway.app/api/health/) checks web service availability. |
| Database | Supabase hosts PostgreSQL. Review [Django migrations](skillbridge-backend/api/migrations/) and the backup plan before a release. |

For the current domain, set `FRONTEND_URL` to the single origin `https://skillbridgeph.online`. Put additional trusted browser origins in `CORS_ALLOWED_ORIGINS` as a comma-separated list. Register each sign-in origin in the Google web client’s **Authorized JavaScript origins**. Keep backend hostnames in `ALLOWED_HOSTS`.

After a deployment, check both sign-in methods, open a verification or recovery email from a test inbox, and confirm a new announcement reaches a second session without refreshing. Check worker logs separately if messages are delayed.

The repository includes the following deployment references.

| Service | Configuration | Behavior |
| --- | --- | --- |
| Frontend | [Vercel configuration](skillbridge-frontend/vercel.json) | Use `skillbridge-frontend` as the root, `npm ci` to install, `npm run build` to build, and `dist` as output. Includes SPA rewrites and security headers. |
| Backend web | [Railway web command reference](railway.toml) | Runs from `skillbridge-backend`, installs production requirements, collects static files, applies reviewed migrations before deployment, and starts Gunicorn/gevent. The readiness path is `/api/health/`. |
| Email and reminder worker | [Railway worker command reference](railway-email-worker.toml) | Runs `python manage.py process_email_outbox` as a separate service. It processes saved notices when delivery is configured and checks assessment reminder windows about once a minute. |

The [production requirements](skillbridge-backend/requirements-production.txt) constrain dependencies to the tested lock and include the selected NLP resources. The backend [Procfile](skillbridge-backend/Procfile) also contains web and worker commands. Use Django `runserver` for Windows development; the Gunicorn service configuration targets Linux hosting.

For a new hosted environment, configure production secrets, database TLS, accepted hosts, exact CORS origins, Google authorized origins, frontend API values, and the host-specific Content Security Policy in `vercel.json`. The checked-in CSP includes existing service origins and must be reviewed when domains or providers change. Production Django settings default to HTTPS redirects and required database TLS.

Review the migration plan and backups before a release. Starting the email worker can send queued messages. Use Railway’s dashboard or supported infrastructure-as-code settings for active deployment configuration. The TOMLs preserve the intended commands for reference. Follow the [release and recovery handoff](knowledge/RELEASE_AND_RECOVERY_HANDOFF.md) and [Railway configuration guide](knowledge/RAILWAY_CONFIGURATION_MIGRATION.md) for the deployment procedure and acceptance checks.

## Documentation

| Resource | What it covers |
| --- | --- |
| [Project overview and documentation map](knowledge/PROJECT_OVERVIEW.md) | Architecture, current behavior, and links to the detailed knowledge base. |
| [Local setup and operations](knowledge/LOCAL_SETUP_AND_OPERATIONS.md) | Installation, isolated verification, dependency recovery, and operating notes. |
| [Multi-institute workflows](knowledge/MULTI_INSTITUTE_WORKFLOWS.md) | Administrative, coordinator, and student workflows across programs. |
| [Questionnaire import](knowledge/QUESTIONNAIRE_IMPORT.md) / [export](knowledge/QUESTIONNAIRE_EXPORT.md) | Supported formats, review steps, answer keys, and interoperability boundaries. |
| [Authentication and recovery](knowledge/AUTHENTICATION_AND_RECOVERY.md) | Sign-in methods, account gates, provider failures, and assisted recovery. |
| [Live data freshness](knowledge/LIVE_DATA_FRESHNESS.md) | Cache behavior, scoped events, reconnection, snapshots, and transport limits. |
| [Database connections](knowledge/DATABASE_CONNECTIONS.md) | Connection timeouts and local startup troubleshooting. |
| [API routes](skillbridge-backend/api/urls.py) / [domain models](skillbridge-backend/api/models.py) | Implemented endpoint definitions and persistence contracts. |
| [ERD](refs/SkillBridge_ERD.md) / [data-flow reference](refs/SkillBridge_DataFlowDiagram.md) | Database and process design background. |
| [Development and acceptance checklist](outputs/defense-review/SkillBridge_Continuous_Development.md) | Recorded development status, acceptance gates, and handoff context. |
| [Agent instructions](AGENTS.md) | Repository conventions, task scope, and verification expectations. |

The capstone submission includes a **System User Manual**, a **demo video** and **feature screenshots**. The manual covers students, instructors, OJT coordinators and administrators. The screenshot evidence follows a notification from publication to the audit log and illustrates email verification, first sign-in and password recovery. Share the completed LMS form privately because it contains evaluator credentials.

Feature guides and trackers include dated decisions and verification receipts. Use current code and tests to resolve differences with older architecture notes, research proposals, or historical status reports. Research and evaluation artifacts do not by themselves establish production behavior or independently validated placement effectiveness.

## Development team

| Member | Project role |
| --- | --- |
| David Rey P. Bali-os | Project management and development |
| Lemuel P. Brion | Systems analysis and documentation |
| Azel M. Villanueva | System development and documentation |

The project team is affiliated with Davao del Norte State College. [Capstone reference](refs/CAPSTONE_DEFENSE_REFERENCE.md) · [Project team organization](refs/CHAPTER2_AI_WRITING_BRIEF.md#project-team-organization)

## Development conventions

- Keep changes focused and follow nearby frontend/backend patterns.
- Use the shared Axios client and existing Tailwind v4/Vite setup.
- Enforce role, program, and ownership boundaries in the backend.
- Keep assessment scores, combined competency evidence, and placement snapshots distinct.
- Use synthetic fixtures or dedicated test databases. Keep credentials, personal student records, and downloaded answer keys out of commits and logs.
- Update the relevant feature documentation when behavior changes, run checks appropriate to the change, and report any unverified behavior.
- Preserve the attribution and licenses of bundled third-party assets and development skills.

## Licensing and acknowledgments

This repository does not currently include a project-wide `LICENSE` file. Third-party packages, bundled assets, and external development skills retain their respective licenses and attribution. See [skill sources](knowledge/SKILL_SOURCES.md), the [map boundary notice](skillbridge-frontend/public/maps/BOUNDARY_LICENSE.txt), and the [Leaflet.heat notice](skillbridge-frontend/public/vendor/LEAFLET_HEAT_LICENSE) for included acknowledgments.
