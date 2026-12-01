# SBERT MiniLM comparison and spaCy Small retirement

## Changes

- [x] Keep spaCy Medium as the default live recommendation preprocessor. Retain Stanza as a selectable alternative.
- [x] Compare Medium, Stanza and MiniLM on the same synthetic evidence and eligible positions. Keep the 100-case dataset, assessment order, location support and five-minute worker limit per model.
- [x] Use position-specific assessment text for MiniLM. Give zero NLP support to roles without positive relevant evidence. Report the pinned MiniLM revision with the metrics.
- [x] Retire the Small dependency and replace its fallback with Medium when Stanza fails. Use deterministic preprocessing if Medium also fails. Keep comparison runs strict so a failed model has no borrowed metrics.
- [x] Use migration `0045` to switch an active Small configuration to Medium. The migration updates that setting and Django's model choices. Saved results keep their recorded model IDs. Existing Medium and Stanza settings are preserved. If Small was active, the existing freshness checks require refreshing those recommendations before reuse.
- [x] Read model names for the existing comparison table from the comparison API. Keep the live settings list limited to models that can serve live recommendations.
- [x] Install pinned MiniLM resources at build time alongside Stanza. The comparison worker loads model files locally. The older synchronous reference evaluations continue to use the supported TF-IDF preprocessors.

## Verification and release

- [x] Check installed package compatibility and provision and verify all three model runtimes locally. Run Django system and migration checks, then verify the setting migration against older Small, Medium and Stanza values in a disposable database. Pass the 128 targeted backend tests and the frontend lint and build.
- [x] Run both the localhost API and the background-worker path on the 100 synthetic cases with all three real models. Verify the default and saved recommendations after each run.
- [x] Recheck PostgreSQL authorization with a UUID for the comparison job route. The 930-test run reported three errors from the old integer fixture. Those same errors reproduced on the unchanged code. The 49-test PostgreSQL rerun passed after correcting the fixture.
- [x] Verify that a browser runs all 100 cases through localhost and through the background worker, then shows metrics for all three models. The browser fixture had forced debug mode even for the worker test. Correcting the fixture let it exercise the queued path and poll the finished result. Neither comparison wrote saved assessment or placement evidence.
- [x] Apply `0045` to the shared SkillBridge Supabase database. Verify that Django recorded exactly one application of the migration and that spaCy Medium is still the active model. Verified on 30 November 2026.
- [ ] Verify the Linux/Railway staging build on the intended worker size. Confirm the web API queues the run, a worker completes it with the expected model IDs, and health and assessment submission remain responsive. Check actual run time and memory before releasing.
- [ ] Verify the active model and comparison results after the application deployment. If a previous worker completed a comparison with Small during rollout, rerun it on the updated worker for the MiniLM results.

The earlier isolated four-student run reproduced the same top three recommendations for Medium and MiniLM in all four cases. No case had a tie for first place by assessment criteria. That result supports evaluating MiniLM as a comparison option while keeping Medium as the default.
