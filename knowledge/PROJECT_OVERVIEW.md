# SkillBridge Project Overview

SkillBridge is a web-based On-the-Job Training placement decision support system
for Davao del Norte State College (DNSC). Students complete skill assessments;
instructors manage assessments, batches and program catalogs. Administrators
manage users, program grants and shared catalogs. Recommendations support
placement decisions.

Scope clarification, 28 October 2026: the user does not want internship-progress
tracking. An approved coordinator decision does not establish that OJT is ongoing
or completed. The [scope correction](OJT_CYCLE_SCOPE_REVIEW.md) removes that workflow
and preserves assessment, recommendation, decision and archive history. Current
slots follow active enrolled batches; historical approvals remain unchanged.

SkillBridge supports configurable DNSC institutes and programs. Administrators
assign staff per program. Assigned instructors share competency definitions
within the program and manage their own private batches. Each new batch uses one
program. Existing IC records remain in the ordinary IC section with their
recorded status and ownership. Entrepreneurship and Tourism under IBPA are
synthetic examples for verification. [Workflow guide](MULTI_INSTITUTE_WORKFLOWS.md) ·
[Implementation tracker](MULTI_INSTITUTE_IMPLEMENTATION_TRACKER.md)

The instructor/OJT coordinator extension adds program-scoped partner and position
creation and editing. F17's backend and F18's coordinator screens implement it.
F19 records the verified workflows, findings and remaining field evaluation.
[Coordinator catalog extension](INSTRUCTOR_PARTNER_POSITION_PLAN.md) ·
[Acceptance receipt](COORDINATOR_CATALOG_ACCEPTANCE.md)

The [shared partner visibility review](SHARED_PARTNER_VISIBILITY_REVIEW.md)
records the correction for retained IC openings in instructor program management,
shared requirement display and the related cross-page scope checks.

Assigned coordinators now edit the partners/openings available to their programs
using the same collection cards as administrators. Creator history, separate
archive authority and program-specific requirement boundaries remain preserved.
[Coordinator editing update](COORDINATOR_SHARED_EDITING.md).

[Card actions](COORDINATOR_CARD_ACTIONS.md) add consistent icon-only controls,
assigned-coordinator archive authority and protected, reviewed unused-record
deletion without changing original IC data or recommendation evidence.

## Architecture

| Area | Implementation | Entry points |
| --- | --- | --- |
| Frontend | React 19, Vite, Tailwind CSS v4, React Router, Axios | [App.jsx](../skillbridge-frontend/src/App.jsx), [Axios client](../skillbridge-frontend/src/api/axios.js) |
| API and authentication | Django 6, DRF, JWT, Google authentication integration | [Routes](../skillbridge-backend/api/urls.py), [views](../skillbridge-backend/api/views.py) |
| Persistence | PostgreSQL; Django models and migrations | [Models](../skillbridge-backend/api/models.py), [settings](../skillbridge-backend/core/settings.py) |
| Assessment scoring | MCQ, true/false and identification; per-category raw, maximum and percentage scores | [Scoring](../skillbridge-backend/api/scoring.py) |
| Combined competency | Batch-scoped totals from eligible assessment evidence and required completion gates | [Combined competency](../skillbridge-backend/api/combined_competency.py), [progress rules](../skillbridge-backend/api/assessment_progress.py) |
| Recommendations | Minimum checks and evidence-based Match across all required categories, with NLP/location tie-breakers; previous saved units retained | [Evidence-based Match](EVIDENCE_BASED_MATCH_PLAN.md), [previous percentage contract](ASSESSMENT_PERCENT_MATCH_PLAN.md), [ranking](../skillbridge-backend/api/scoring.py), [NLP helpers](../skillbridge-backend/api/recommendation_nlp.py) |

Dependency manifests are [package.json](../skillbridge-frontend/package.json),
[requirements.txt](../skillbridge-backend/requirements.txt) and
[optional NLP requirements](../skillbridge-backend/requirements-nlp.txt).

## Main data flow

1. An administrator configures institutes, programs and instructor grants. Staff
   prepare framework definitions, enroll students and author assessments. They can
   add questions manually or import AIKEN, SkillBridge text or spreadsheets.
2. An enrolled student starts and submits an assessment; backend access and attempt-state checks control submission.
3. The backend grades answers and stores assessment-level `SkillScore` rows.
4. Combined competency aggregates eligible category raw and maximum totals across assessments; it does not simply average percentages.
5. Required completion and active-batch gates control finalization and recommendation visibility.
6. For program-scoped batches, openings must be eligible and have positive
   requirements from the matching framework. Personal ordering checks minimums,
   then uses assessed required-category percentages divided by all positive
   required categories and NLP/location tie-breakers. Unassessed categories earn
   no demonstrated match credit; their grades remain unassessed. Stale suggestions become
   unavailable while valid category evidence remains readable.
   [Evidence-based Match contract](EVIDENCE_BASED_MATCH_PLAN.md).
   This feature remains on its experimental branch; main has not been merged.
7. Placement approval applies additional rules and saves snapshots. A high recommendation score alone does not establish approval eligibility.

## Frontend data freshness

Authenticated GET views use the shared `useApi` cache, which keeps last-good
data in memory and session storage for immediate repeat navigation. Mounted
queries revalidate about every 30 seconds while the tab is visible and when
the user returns to it. Admin, approved instructor and enrolled/approved student
SSE streams consume recipient-scoped database invalidations published after
complete successful operations commit. Streams check the event log about once
per second; reconnection resynchronizes active live queries. The visible-page
fallback also handles availability changes caused by time passing. Mutation
responses or local state update the acting user's view, then
the affected GETs reconcile with the server. Cache and prefetch state are reset
at login and logout. Generated reports/comparisons remain explicit snapshots and
show possible staleness rather than automatically rerunning. The server still
decides assessment and placement access. See [live data freshness](LIVE_DATA_FRESHNESS.md)
for the coverage map, transport/configuration, verification and deployment limits.

Sign-in stores the authenticated session and prepares essential dashboard code/data
in parallel for up to 1.5 seconds before handoff. Pending/setup routes bypass this
step; slow reads continue in the same cache behind section skeletons. A two-slot
background queue then prepares likely next destinations without gating foreground
navigation. See [dashboard-first loading](DASHBOARD_FIRST_LOADING.md).
See [navigation and loading](NAVIGATION_LOADING.md) for every route's request
coverage, lifecycle protections, local measurements and verification limits.

NLP models are optional and loaded lazily. The implementation has deterministic
regex preprocessing when optional models are unavailable; record the actual model
and fallback when explaining results.

Supporting NLP uses each position's required assessed categories in one common
TF-IDF space, while full student profiles and numerical grading remain complete.
The matching version invalidates old suggestions for explicit refresh without
regrading or altering placement snapshots. See
[position-specific matching](POSITION_SPECIFIC_NLP_MATCHING.md).

## Existing knowledge

- [IT 415 final submission checklist](IT_415_FINAL_SUBMISSION_CHECKLIST.md):
  Sections I–VI with the current review marks and web-project applicability.
  The [Section I implementation checklist](IT_415_REQUIRED_SYSTEM_FEATURES_PLAN.md)
  tracks proposed sign-in, email, notification and audit work, decisions and proof.

- [Advanced recommendation tools](ADVANCED_RECOMMENDATION_TOOLS_PLAN.md):
  Content-sized model settings/comparison dialogs, strict runtime checks,
  explicit batch/whole-system recommendation refresh and the read-only
  200-scenario multi-program evaluation. This work remains on its local feature
  branch; hosted verification is still a release gate.

- [Admin dashboard drilldown](ADMIN_DASHBOARD_DRILLDOWN.md): Instructor-inspired
  four-card summaries, institute/program banner carousels without visible
  scrollbars, scoped student records and protected on-demand evidence. This
  redesign remains on its local feature branch pending user review.

- [Coordinator catalog screens](COORDINATOR_CATALOG_SCREENS.md) describes the
  F18 program management workspace, reviewed reuse, save recovery and browser checks.
- [Coordinator catalog authority](COORDINATOR_CATALOG_AUTHORITY.md) describes the
  F17 management API, creator/program checks and additive migration 0039.
- [Coordinator partner and position plan](INSTRUCTOR_PARTNER_POSITION_PLAN.md)
  records F17–F19, creator/program edit authority and the user-reported Tourism
  and Social Work evaluation context.
- [Multi-institute acceptance and handoff](MULTI_INSTITUTE_ACCEPTANCE.md) records
  integrated verification, synthetic program journeys and remaining external checks.
- [Workflow guide](MULTI_INSTITUTE_WORKFLOWS.md) provides the operator and staff
  checklist, evaluation boundaries and links to the current technical contracts.
- [Existing IC reconciliation](EXISTING_IC_RECONCILIATION.md) covers the
  institute links, mixed-cohort compatibility and backup/restore operator.
- [Institute report scope](INSTITUTE_REPORT_SCOPE.md) covers F13 report and
  analytics filters, scoped reruns, current evidence access and live invalidation.

- [Questionnaire export](QUESTIONNAIRE_EXPORT.md) covers F12 staff access,
  saved questionnaire downloads, format coverage and round-trip verification.

- [Questionnaire import](QUESTIONNAIRE_IMPORT.md) covers F11 AIKEN as the
  default, the retained SkillBridge text and spreadsheet formats, and draft
  review and category mapping across staff roles.

- [Scoped recommendation inputs and freshness](SCOPED_RECOMMENDATION_INPUTS.md)
  covers F10 framework-specific ranking inputs, scoped invalidation, and the
  separation between current rankings and retained placement evidence.

- [Program-eligible opportunities and shared capacity](PROGRAM_OPPORTUNITY_ELIGIBILITY.md)
  covers F09 catalog administration, versioned requirements, browsing and
  placement eligibility, retained decisions and the additive 0038 migration.

- [General category result and NLP text](GENERAL_COMPETENCY_TEXT.md):
  F08 factual highest categories, neutral advice, bounded symmetric definitions,
  saved context provenance and guarded staged ranking; see the tracker for status.

- [Framework-aware assessment authoring](FRAMEWORK_ASSESSMENT_AUTHORING.md):
  F07 program/version-bound drafts, category IDs, compatible assignment/copies,
  publication and import validation, frozen definitions and nullable migration
  0037; see the tracker for final migration/merge status.

- [Scoped competency assistance](SCOPED_COMPETENCY_ASSISTANCE.md):
  F06 optional saved-definition category checks and tag reuse, explicit manual
  acceptance, abstention, scoped vocabulary and obsolete-response protection;
  see its receipt and the tracker for verification and merge status.

- [Program competency frameworks](PROGRAM_COMPETENCY_FRAMEWORKS.md):
  F05 shared program libraries, creator/admin definition rules, protected frozen
  versions, scoped events, nullable migration 0036 and legacy compatibility;
  framework authoring/matching integration remains F07/F10.

- [Dynamic program profiles and onboarding](DYNAMIC_PROGRAM_PROFILES.md):
  F04 read-only enrolled program, neutral account defaults, optional program
  assignment at instructor creation, dynamic filters and migration 0035; see the
  tracker for configured migration and merge status.

- [Program batches and enrollment](PROGRAM_BATCHES_AND_ENROLLMENT.md):
  F03 one-program batches, scoped grants, dynamic enrollment/setup, nullable
  migration 0034 and preservation/browser evidence; see the tracker for merge status.

- [Instructor/program assignments](INSTRUCTOR_PROGRAM_ASSIGNMENTS.md):
  F02 admin grant/revoke/restore, current program options, targeted invalidation,
  real-API modal tests and additive migration 0033; see the tracker for status.

- [Institute/program administration](INSTITUTE_PROGRAM_ADMINISTRATION.md):
  F01 admin catalog API/screen, additive migration 0032, real-API responsive checks
  and preservation evidence; see its receipt and tracker for migration/merge status.

- [Multi-institute implementation tracker](MULTI_INSTITUTE_IMPLEMENTATION_TRACKER.md):
  Active checkbox guide, one-feature-at-a-time gates, feature branches and local
  merges, tested-migration authorization, no-push rule and resume checkpoint.

- [DNSC program and starter competency research](DNSC_PROGRAM_AND_COMPETENCY_RESEARCH.md):
  Official program/campus findings, IBPA/ILEGG naming discrepancy, proposed
  Entrepreneurship/Tourism pilot, sourced editable category examples and confirmed
  same-program sharing/one-program batch decisions; research only.

- [Multi-institute generalization guide](MULTI_INSTITUTE_GENERALIZATION_GUIDE.md):
  Proposed institute/program configuration, scoped access and competency frameworks,
  recommendation isolation, supplied DNSC LMS AIKEN comparison, sixteen workstreams
  and a bounded 4–8 November pilot sequence; see the active tracker for delivered
  features and verification rather than treating the whole proposal as complete.

- [Student assessment taking layout](STUDENT_ASSESSMENT_TAKING_LAYOUT.md): Original
  phone/tablet design with centered timer/choice letters, red shield badge,
  preserved desktop presentation and existing unanswered-question submission rules.

- [Student previous batches](STUDENT_PREVIOUS_BATCHES.md): Hide history for first-
  time students, exclude the current batch, keep the full records section in
  Profile with a small active-dashboard link, and preserve returning profile
  confirmation; no migration.

- [Student assessment randomization](STUDENT_ASSESSMENT_RANDOMIZATION.md): Saved
  per-enrollment card numbers, anonymous student titles, atomic draft publication,
  preserved results/retakes, migration 0030 with no new tables, and isolated
  PostgreSQL/production-build browser verification.

- [30 October hosted test results](HOSTED_TEST_RESULTS_2026_10_30.md): Instructor-first
  isolated Railway API workflow, ten-student submissions, two observed 502s,
  reconciled recovery, keepalive diagnostic, latency findings and cleanup.

- [Isolated hosted workflow and concurrency test plan](HOSTED_WORKFLOW_AND_CONCURRENCY_TEST_PLAN.md):
  Separate staged Railway API/database, synthetic workflow coverage, initial ten
  concurrent students, cost/cleanup gates and explicit unverified integrations.

- [Railway configuration migration](RAILWAY_CONFIGURATION_MIGRATION.md): Prepared
  migration from legacy TOML, verified CLI commands, variable preservation and
  owner sign-in/remote-plan steps before hosted cutover.

- [Database improvement](DATABASE_IMPROVEMENT.md): Repeated-query fixes,
  paginated staff collections, on-demand student history, measured local payload
  reductions and read-only PostgreSQL diagnostics before hosted verification.

- [Redeployment preparation](REDEPLOYMENT_PREPARATION.md): Local dependency/security
  updates, Google client/domain binding, explicit Railway web/worker configuration,
  build exclusions and current verification/hosted-release gates.

- [29 October full branch verification](BRANCH_VERIFICATION_2026_10_29.md):
  Fresh disposable PostgreSQL, frontend, production-build collection and real-API
  journey results for the complete local cycle/filter branch, with fixture fixes
  and explicit verification limits.

- [OJT cycle closeout and rollover plan](OJT_CYCLE_CLOSEOUT_AND_ROLLOVER_PLAN.md):
  Versioned recommendation reports, partner/position archives, returning profile/history
  and explicit transfers; no new tables. The linked scope correction supersedes the
  original training-completion assumptions and documents migration 0029, current
  allocations, checkbox tracker, PAUSE/CONTINUE checkpoint and verification.

- [28 October integration review](BRANCH_REVIEW_2026_10_28.md): Combined partner,
  email, enrollment/instructor recovery and assessment-collection scope; full
  verification, migration-test isolation, authorization ordering and local merge.

- [Admin-created instructor audit](INSTRUCTOR_ONBOARDING_AUDIT.md): Synthetic
  creation, welcome queue, Google sign-in and scoped batch access; concurrent
  duplicate conflict, email normalization and dialog accessibility fixes, with
  passing PostgreSQL races and desktop/phone checks.

- [Enrollment through assessment audit](ENROLLMENT_TO_ASSESSMENT_AUDIT.md):
  Synthetic bulk enrollment, login/setup, two required assessments, lost-response
  recovery, exact combined totals and staff visibility; corrected misleading
  map-step skip action and isolated PostgreSQL/browser evidence.

- [Enrollment email delivery](ENROLLMENT_EMAIL_DELIVERY.md): Durable notifications,
  staff send/resend controls, quota-pending notices and automatic resume after
  allowance returns; separate acceptance/delivery, duplicate protection, migration
  0027, isolated verification and required hosted worker/webhook setup. Includes
  the [original plan](ENROLLMENT_EMAIL_DELIVERY_PLAN.md) and
  [enrollment workflow review](ENROLLMENT_WORKFLOW_REVIEW.md), fixed-group progress,
  separate submission/delivery completion and lost-response enrollment recovery.

- [OJT partner terminology](PARTNER_TERMINOLOGY.md): Display-only rename across
  all roles, maps, placements and exports; preserved Company database/API contracts,
  unchanged scoring/history, export-heading compatibility and local verification.

- [27 October branch integration review](BRANCH_REVIEW_2026_10_27.md): Full
  assessment/retake/profile/placement/student-recovery scope, fixes found during
  review, PostgreSQL/browser checks and hosted rollout limits.

- [Student account and enrollment plan](STUDENT_ACCOUNT_AND_ENROLLMENT_PLAN.md):
  Implemented archive/unenroll confirmations, preserved read-only history,
  account-status and previously unenrolled filters, scoped re-enrollment and
  local browser/PostgreSQL verification; no new tables, columns or migration.

- [Student profile layout](STUDENT_PROFILE_LAYOUT.md): Approved compact personal
  details/travel panels, address/map layout, preserved save and single-pin
  contracts, responsive checks and synthetic provider/recovery verification.

- [Assessment recovery and retake requests](ASSESSMENT_RECOVERY_AND_RETAKES.md):
  Neutral interruption recovery, draft preservation, assessment-specific student
  requests, private WebP evidence, scoped staff review and rollout requirements.

- [Dashboard-first loading](DASHBOARD_FIRST_LOADING.md): Bounded dashboard
  preparation after authentication, two-slot background warming, foreground
  priority, session-safe cancellation and synthetic verification.

- [Section loading presentation](SKELETON_LOADING_UI.md): Initial placeholders
  matched to metrics, cards, lists, charts, assessment questions and dialogs;
  persistent controls, responsive geometry and retained background content.

- [Shared dropdown presentation](SHARED_DROPDOWNS.md): System-wide native select
  audit, modern field/picker styling, accessible labels, light/dark and touch
  presentation, native browser fallback and focused interaction verification.

- [Assessment editing and timing](ASSESSMENT_LIFECYCLE_AND_TIMING.md): Used-content
  locks, deadline-capped attempt snapshots, audited extra time, safe draft copies
  and migration 0024.

- [Assessment archives](ASSESSMENT_ARCHIVES.md): Shared instructor/admin archive
  pages, reversible read-only lifecycle, preserved history and staged question imports.

- [Shared placement suggestions](PLACEMENT_DRAFT_IMPLEMENTATION.md): Company-first
  staff workflow, shared provisional allocation using existing tables, capacity,
  permissions and rollout.

- [Placement collection redesign](PLACEMENT_COLLECTION_UI.md): Approved company,
  allocation and decision-history concepts implemented for both staff roles,
  responsive details/collections, company position review with eight-student
  candidate pages and preserved workflow verification.

- [Staff analytics implementation](ANALYTICS_IMPLEMENTATION.md): Role-specific
  linked dashboard cards, scoped Reports & Analytics, chart drill-downs, snapshot
  exports, student card/list views with shared eight-student pages, completion
  and attempt panels with direct drill-downs, a Skills count matrix and separate
  company-match filters, area-filtered placement/slot panels, simpler batch/slot
  terminology, monthly-default submission activity with daily/weekly/yearly/all-time
  presets, recorded activity/history limits and local verification.
- [Approved dashboard and analytics plan](DASHBOARD_AND_ANALYTICS_PLAN.md): Design
  rationale, metric definitions and historical-snapshot boundary.
- [Analytics charts and placement map improvement plan](ANALYTICS_CHARTS_AND_PLACEMENT_MAP_PLAN.md):
  Saved chart/map concepts, current Leaflet/Recharts/backend feasibility, shared
  admin/instructor report redesign, scoped map aggregates, canonical area IDs,
  boundary-data prerequisites and implementation/verification phases. This is
  the original design brief; see the implementation receipt below for delivery.
- [Analytics map redesign implementation](ANALYTICS_MAP_REDESIGN_IMPLEMENTATION.md):
  Open report sections, weighted heatmaps and tile-free Philippines outlines
  with approved/suggested record drilldowns and partner-only area lists; instructor placement-workspace change limited to a map button.

- [Dashboard highlights](DASHBOARD_HIGHLIGHTS.md): Shared clickable top matches,
  skill leaderboards and student details for admin/instructor dashboards; frontend
  evidence presentation, role scopes and synthetic responsive checks.

- [Student profile details](STUDENT_DETAIL_MODAL_REDESIGN.md): Shared five-tab
  instructor/admin modal, approved visual concepts, responsive phone/tablet layouts,
  preserved result/placement meanings and synthetic interaction checks; matching
  admin instructor account cards and responsive editing.

- [Grouped collection filters](GROUPED_COLLECTION_FILTERS.md): Compact staged chip
  panels for instructor Students/Assessments and admin Users/Assessments.
- [Student collection cards](STUDENT_CARD_COLLECTIONS.md): Shared dashboard-inspired
  instructor/admin student cards, combined evidence guards, preserved actions,
  corrected admin pagination and synthetic responsive checks.

- [Shared notification toasts](NOTIFICATION_TOASTS.md): App-wide countdown cards,
  hover/focus/touch pause, modal/fullscreen support, role/action coverage and local
  responsive/dark-mode browser verification.

- [Staff notification reminders](STAFF_NOTIFICATIONS.md): Header bell and grouped
  current action cards, scoped follow-up/placement/approval links, live-query reuse
  and distinct loading/error/empty states.

- [Student notification reminders](STUDENT_NOTIFICATIONS.md): Manila deadline
  windows, current retake/result/approved-placement notices, private staff history
  boundary, shared refresh and reviewed placement/capacity workflow.

- [Release and recovery handoff](RELEASE_AND_RECOVERY_HANDOFF.md): Owner-run
  Vercel/Railway release, safe readiness probe, isolated restore and pending live checks.

- [Accepted question format](QUESTION_IMPORT_FORMAT.md): User-designated current
  Excel/CSV/text contract, verified validation and later official-file follow-up.
- [Production browser policy](PRODUCTION_BROWSER_POLICY.md): Narrow CSP changes
  verified on the local production build; live hosting remains separate.

- [Local performance verification](PERFORMANCE_VERIFICATION.md): Accepted synthetic
  workload, measured bottlenecks, preserved ranking and local timing limits.
- [System optimization and Realtime plan](SYSTEM_OPTIMIZATION_PLAN.md): System-wide
  performance backlog, UI animation and interaction safety, hosted benchmark and
  release gates, and a private Supabase Broadcast pilot.
- [Supabase Realtime pilot](SUPABASE_REALTIME_PILOT.md): Disabled-by-default token
  exchange and client transport, same-project dummy-message evidence, receiver
  role restrictions, signing trust and rollout/rollback checks.

- [Browser matrix verification](BROWSER_MATRIX_VERIFICATION.md): Accepted local
  Chrome/Edge and tablet/phone emulation, fullscreen and failure recovery.

- [Local workflow verification](LOCAL_WORKFLOW_ACCEPTANCE.md): Linked real
  three-role API/browser lifecycle and current-format scope limits.

- [Local security verification](LOCAL_SECURITY_REVIEW.md): Direct API access
  boundaries, current-account JWT checks, safe snapshots/logs and hosted limits.

- [Local setup and operations](LOCAL_SETUP_AND_OPERATIONS.md): Tested clean
  runtime, safe example configuration, dependency/model installation and operator guidance.

- [PostgreSQL concurrency verification](POSTGRES_CONCURRENCY_VERIFICATION.md):
  Finalization/capacity/image/authoring locks and independent committed events.

- [Report reconciliation](REPORT_RECONCILIATION.md): Scoped history, known capacity
  totals, Philippine report dates and saved PDF/XLSX/CSV verification.

- [External-service recovery](EXTERNAL_SERVICE_RECOVERY.md): Bounded browser/provider
  calls, truthful map/geocode/photo fallbacks and isolated failure evidence.

- [Validation and recovery audit](VALIDATION_AND_RECOVERY.md): Current mutation
  boundaries, verified failure handling and explicitly unfinished E01 checks.

- [Agency capacity and areas](CAPACITY_AND_AREAS.md): Panel-confirmed slot demand,
  approved deployment counts and separate student-residence metrics.

- [NLP phased implementation](NLP_PHASED_IMPLEMENTATION.md): Phase-by-phase
  agent handoff, preview-only first changes, verification gates and a copyable
  Phase 1 prompt; later ranking activation remains a separate task.

- [NLP rollback](NLP_ROLLBACK.md): User-cancelled improvement work, restored
  original application behavior and cleanup of experiment storage; see the
  [checkpoint](NLP_IMPLEMENTATION_CHECKPOINT.md) for migration/verification status.

- [Question assistance](QUESTION_ASSISTANCE.md): Advisory suggestions, staff
  permissions, manual fallback and evidence-grounded generated text.

- [Position-tag relevance](POSITION_TAG_RELEVANCE.md): Network Specialist aliases
  and exclusion of broad Tools products from position suggestions; saved tags and
  original category/matching rules preserved.

- [General position-suggestion proposal](POSITION_SUGGESTION_DESIGN.md): Verified
  hard-coded versus database tag precedence and proposed role/category compatibility,
  provenance and explicit tool selection across roles; not yet implemented.

- [Expanded suggestion vocabulary](NLP_SUGGESTION_VOCABULARY.md): Restored35 category
  lists/33 role profiles with generic Tools exclusion retained; category/role
  suggestions require review and do not rewrite saved tags automatically.

- [NLP design decision](NLP_DESIGN_DECISION.md): Proposed evidence-based input
  contracts, matching/model boundaries, notebook comparison review and copyable
  paper revisions; separates completed simulations from future integration.

- [Recommendation contract](RECOMMENDATION_CONTRACT.md): Preserved weights,
  coordinate validation, stable ranking, eligibility boundaries and isolated tests.

- [Recommendation matching review and fix plan](RECOMMENDATION_MATCHING_REVIEW_AND_FIX_PLAN.md):
  Read-only two-case reconciliation, reproduced category/text components, cosine
  limitations, category identity and catalog coverage concerns, and proposed
  requirement-coverage/NLP evaluation, explanation and versioned rollout phases.
  Later checkpoints record the implemented assessment-led workflow; use the
  [current contract](ASSESSMENT_LED_RECOMMENDATIONS.md) for application behavior.

- [Saved recommendation freshness](RECOMMENDATION_FRESHNESS.md): Catalog/model/pin
  provenance, stale-result locks, explicit refresh, legacy migration and preserved
  score/placement history.

- [Offline NLP feature experiment](NLP_PROPOSAL_EXPERIMENT.md): Colab comparison
  of automatic task descriptions and question-level evidence, with simulation
  limitations and same-evidence structured controls; no application changes.

- [MiniLM comparison and spaCy Small retirement](SBERT_MINILM_REPLACEMENT_PLAN.md):
  Model dependencies, fallback and migration behavior, and release checklist.

- [NLP runtime verification](NLP_RUNTIME_VERIFICATION.md): Actual local selected
  model load, explicit fallback/comparison behavior and truthful empty-result
  model reporting.

- [NLP improvement plan](NLP_IMPROVEMENT_PLAN.md): Consolidated proposed automatic
  position descriptions, question-level evidence, evaluation protocol and paper
  revisions; distinguishes implemented behavior from future work.

- [Colab NLP evaluation](NLP_COLAB_EVALUATION.md): Standalone notebook using
  current text helpers, structured-only and preprocessing comparisons, error
  diagnostics, independent-test protocol and transfer-to-system limits.

- [Authentication and recovery](AUTHENTICATION_AND_RECOVERY.md): Agreed role
  sign-in methods, verified identity and active-account gates, pending onboarding
  and truthful queued notifications.

- [Catalog validation and recovery](CATALOG_VALIDATION.md): Atomic company and
  position edits, capacity and requirement bounds, protected history and retained
  drafts after failure.

- [Assessment submission integrity](ASSESSMENT_SUBMISSION_INTEGRITY.md): Full
  question denominators, atomic answer validation, empty submissions and the
  historical-data boundary.

- [Background recommendation proposal](ASSESSMENT_BACKGROUND_RECOMMENDATIONS_PROPOSAL.md):
  Prompt score visibility, queued recommendation states, Railway Hobby worker/cost
  assumptions and 100–150-question concurrency verification; not yet implemented.

- [Assessment result presentation](ASSESSMENT_RESULT_PRESENTATION.md): Exact
  highest-score ties, shared student/staff summaries, category-based guidance,
  bounded single-column student skill cards, export consistency and the preserved
  NLP boundary.

- [Collection UI skill](../.agents/skills/skillbridge-collection-ui/SKILL.md) and
  [reference](../.agents/skills/skillbridge-collection-ui/references/COLLECTION_UI_REFERENCE.md): Instructor-inspired
  search/filter toolbars, table and card views, pagination, visual conventions
  and acceptance guidance for collection sections. Visual recipes are optional;
  prioritize readable typography, spacing and the current brief. Useful UI libraries
  are permitted. See the October 20 readability update in the reference.

- [Student company browsing](STUDENT_COMPANY_BROWSING.md): Compact recommendation
  cards grouped by company, positions ranked within company details, suggested
  position wording and prominent coordinator decision guidance.

- [Admin assessment oversight](ADMIN_ASSESSMENT_OVERSIGHT.md): Paginated card/list
  views, shared category pills and modal settings, protected management drafts,
  lazy modal sections and synthetic UI checks.
- [Instructor assessment library](ASSESSMENT_LIBRARY_UI.md): Light/dark assessment
  cards and list, dashboard-style view switch, secondary filters, shared pagination
  and labeled report controls.

- [Instructor/admin capability review and plan](ROLE_CAPABILITIES_REVIEW_AND_PLAN.md):
  Current UI/API access matrix, missing admin authoring and batch workflows,
  ownership/scope inconsistencies and a proposed implementation sequence.

- [Admin management implementation](ADMIN_MANAGEMENT_IMPLEMENTATION.md): Shared
  authoring, admin batch/instructor assignment, scoped unenrollment, audit history,
  migration 0021, local verification and resumable checkpoint.

- [Admin batch collection](ADMIN_BATCH_COLLECTION_UI.md): Approved batch cards,
  focused student roster, shared card/list toggles, full-row navigation and
  centered confirmations for management decisions.

- [Database connection troubleshooting](DATABASE_CONNECTIONS.md): Local startup
  stalls, bounded PostgreSQL connection waits and Supabase access checks.

- [Company branding and student photos](PROFILE_IMAGES.md): Optional optimized
  WebP company images, backend-only Storage setup, provider-photo coverage,
  lifecycle rules and isolated verification.

- [IAMS enrollment import](IAMS_ENROLLMENT_IMPORT.md): Shared instructor/admin
  review workflow, institutional ID mapping, identity constraints, email dispatch
  configuration, isolated verification and controlled live-test restrictions.

- [Master project context](../refs/SKILLBRIDGE_MASTER_CONTEXT.md): Broad background and historical status; some details predate the current code.
- [Entity relationship reference](../refs/SkillBridge_ERD.md): Database design reference.
- [Data flow reference](../refs/SkillBridge_DataFlowDiagram.md): System process reference.
- [Capstone defense reference](../refs/CAPSTONE_DEFENSE_REFERENCE.md): Presentation context.
- [Skill sources and demonstration prompts](SKILL_SOURCES.md): Original versus downloaded skills, provenance and examples.
- [Agent instructions](../AGENTS.md): Development conventions and verification commands.

## Assignment deliverables

The skill documentation covers original SkillBridge review workflows, the local
`skillbridge-collection-ui` design workflow and downloaded skills from Vercel Labs,
Anthropic and Leonxlnx, including `frontend-design`
for UI work and experimental `design-taste-frontend` for public landing-page work.
Taste Skill's upstream scope excludes dashboards and dense product UI.
`AGENTS.md` and the knowledge files are
supporting documentation, separate from the minimum four-skill requirement. Original workflows
were generated with Codex for the SkillBridge project; external workflows retain
their original authorship. This setup changes documentation and skill packages,
not application code.
