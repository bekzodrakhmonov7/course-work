# ASVS 5.0.0 map: sections to wiki files, tests, criteria

Criteria: ids of evaluation/runs/V0*/verdict.toml; V08-C<n> from evaluation/runs/V08-sign-in-sessions-zap_9d80412_2026-12-16/report.md (no verdict.toml yet). V01 decides none.

## V1.2 Injection Prevention
- impl: course_work/models.py, course_work/database.py, course_work/schemas.py, course_work/services/search_index/_ranking.py, course_work/services/search_index/_words.py, course_work/services/rag/given.py
- tests: tests/test_search_index.py, tests/test_datamarking.py, tests/test_the_openapi_document.py, tests/test_what_the_answering_model_is_given.py
- criteria: V02-C5, V04-C4, V04-C5

## V1.3 Sanitization
- impl: course_work/services/pages/_content.py, course_work/services/content_scan.py, course_work/services/attachments/_names.py, frontend/components/page-content/sanitize.ts, frontend/components/page-content/render-page-html.ts, frontend/components/markdown-renderer.tsx
- tests: tests/test_pages.py, tests/test_content_scan.py, tests/test_attachment_types.py, frontend/components/page-content/render-page-html.test.ts, frontend/components/page-content/content-schema.test.ts, frontend/components/markdown-renderer.test.tsx
- criteria: V04-C1, V04-C3, V07-C8

## V1.5 Safe Deserialization
- impl: course_work/schemas.py, course_work/services/ai/providers.py, course_work/services/attachments/_lifecycle.py, course_work/services/search_index/_extractor.py
- tests: tests/test_importing_the_providers_file.py, tests/test_attachment_limits.py, tests/test_searchable_attachment_types.py
- criteria: V07-C6

## V2.1 Validation and Business Logic Documentation
- impl: docs/security-requirements.md, docs/functional-requirements.md, docs/adr/0009-a-lockout-closes-sign-in-for-an-address-not-for-an-account.md, docs/adr/0012-an-editor-disposes-only-of-pages-they-created.md, docs/adr/0017-a-hubs-model-policy-and-embedding-model-are-fixed-when-it-is-created.md
- tests: nothing found
- criteria: nothing found

## V2.2 Input Validation
- impl: course_work/schemas.py, course_work/limits.py, course_work/password_rule.py, course_work/services/attachments/_types.py, frontend/lib/password-rule.ts, frontend/components/attachments/allow-list.ts
- tests: tests/test_password_rule.py, tests/test_password_rule_api.py, tests/test_question_length_and_questions_per_minute.py, tests/test_attachment_types.py, frontend/lib/password-rule.test.ts, frontend/components/attachments/allow-list.test.ts
- criteria: V02-C5, V07-C4, V07-C8, V08-C16

## V2.3 Business Logic Security
- impl: course_work/hub_administrators.py, course_work/archived_hubs.py, course_work/services/usage_limits.py, course_work/services/pages/_lifecycle.py, course_work/services/invitations.py, migrations/versions/0047_versions_are_never_changed.py
- tests: tests/test_last_hub_administrator_at_the_same_time.py, tests/test_last_hub_administrator.py, tests/test_archived_hub_is_read_only.py, tests/test_daily_tokens.py, tests/test_versions_are_never_changed.py, tests/test_who_moves_and_deletes_a_page.py
- criteria: V07-C2, V07-C3, V08-C12, V08-C13, V08-C15

## V2.4 Anti-automation
- impl: course_work/rate_limit.py, course_work/limits.py, course_work/services/lockouts.py, course_work/services/usage_limits.py, course_work/services/email_links.py, course_work/services/indexing_queue.py
- tests: tests/test_lockout.py, tests/test_lockout_settings.py, tests/test_request_limit_and_link_interval_settings.py, tests/test_question_length_and_questions_per_minute.py, tests/test_daily_tokens.py, tests/test_a_refusal_by_a_limit_says_why_and_until_when.py
- criteria: V07-C1, V07-C2, V07-C3, V07-C7, V08-C2, V08-C10, V08-C11

## V3.2 Unintended Content Interpretation
- impl: course_work/routers/attachments.py, course_work/services/attachments/_types.py, course_work/main.py, course_work/routers/users.py, course_work/routers/question_records.py, frontend/components/attachments/download.ts
- tests: tests/test_auth_hubs_pages.py, tests/test_attachment_versions.py, tests/test_current_attachment_version.py, tests/test_attachment_types.py, tests/test_exporting_question_records.py, tests/test_exporting_a_persons_data.py
- criteria: V07-C8, V08-C8

## V3.3 Cookie Setup
- impl: course_work/services/sessions.py, course_work/routers/auth.py, course_work/routers/invitations.py, course_work/deps.py, docs/adr/0020-sessions-are-rows-on-the-server-carried-in-an-httponly-cookie.md
- tests: tests/test_sessions.py, tests/test_session_settings.py, tests/test_using_unlock_link.py
- criteria: V08-C9, V08-C18

## V3.4 Browser Security Mechanism Headers
- impl: course_work/main.py, course_work/routers/attachments.py, frontend/lib/security-headers.ts, frontend/middleware.ts, frontend/next.config.ts, Caddyfile
- tests: frontend/lib/security-headers.test.ts, tests/test_auth_hubs_pages.py, tests/test_attachment_versions.py
- criteria: V08-C1, V08-C8, V04-C1

## V3.5 Browser Origin Separation
- impl: course_work/main.py, course_work/config.py, course_work/services/sessions.py, compose.production.yaml, frontend/lib/api/address.ts, frontend/lib/api/client.ts
- tests: tests/test_only_from_own_pages.py, tests/test_sessions.py, frontend/lib/api/address.test.ts, frontend/lib/api/client.test.ts
- criteria: V02-C5, V08-C9

## V4.1 Generic Web Service Security
- impl: course_work/main.py, course_work/routers/chat.py, frontend/lib/security-headers.ts, frontend/middleware.ts, frontend/next.config.ts, Caddyfile
- tests: tests/test_only_from_own_pages.py, tests/test_the_openapi_document.py, frontend/lib/security-headers.test.ts, frontend/lib/api/client.test.ts
- criteria: V02-C5, V08-C1, V08-C8, V08-C9

## V4.4 WebSocket
- impl: nothing found
- tests: nothing found
- criteria: nothing found

## V5.2 File Upload and Content
- impl: course_work/routers/attachments.py, course_work/services/attachments/_lifecycle.py, course_work/services/attachments/_types.py, course_work/services/attachments/_limits.py, course_work/services/attachments/_names.py, frontend/components/attachments/attach-file-modal.tsx
- tests: tests/test_attachments.py, tests/test_attachment_types.py, tests/test_attachment_limits.py, tests/test_content_scan.py, frontend/components/attachments/attach-file-modal.test.tsx, frontend/components/attachments/allow-list.test.ts
- criteria: V04-C3, V07-C5, V07-C6, V07-C8

## V5.3 File Storage
- impl: course_work/services/storage.py, course_work/data_keys.py, course_work/services/attachments/_names.py, compose.production.yaml, docs/adr/0003-attachment-bytes-on-local-disk-behind-the-wikis-own-signed-links.md, docs/adr/0026-data-at-rest-is-encrypted-by-the-disk-and-attachments-and-authenticator-secrets-by-the-wiki.md
- tests: tests/test_storage.py, tests/test_attachments.py, tests/test_deployment.py, tests/test_disk_check.py
- criteria: V03-C1, V03-C3

## V5.4 File Download
- impl: course_work/routers/attachments.py, course_work/services/attachments/_lifecycle.py, frontend/components/attachments/download.ts, frontend/lib/api/client.ts, docs/adr/0004-attachments-served-only-through-the-session-checked-route.md
- tests: tests/test_attachment_versions.py, tests/test_another_hubs_attachment.py, tests/test_reading_a_deleted_page.py, tests/test_auth_hubs_pages.py, frontend/lib/api/client.test.ts
- criteria: V07-C8, V08-C8

## V6.1 Authentication Documentation
- impl: docs/security-requirements.md, docs/adr/0006-invitation-and-reset-links-reach-people-only-by-email.md, docs/adr/0009-a-lockout-closes-sign-in-for-an-address-not-for-an-account.md, docs/adr/0010-the-second-step-of-sign-in-is-an-authenticator-code-never-an-emailed-code.md, docs/adr/0011-a-remembered-browser-spares-the-code-never-the-password.md
- tests: nothing found
- criteria: nothing found

## V6.2 Password Security
- impl: course_work/password_rule.py, course_work/unsafe_passwords.txt, course_work/security.py, course_work/routers/auth.py, frontend/lib/password-rule.ts, frontend/components/change-password-modal.tsx
- tests: tests/test_password_rule.py, tests/test_password_rule_api.py, tests/test_password_rule_settings.py, tests/test_change_password.py, frontend/lib/password-rule.test.ts, frontend/components/change-password-modal.test.tsx
- criteria: V08-C16, V08-C17

## V6.3 General Authentication Security
- impl: course_work/routers/auth.py, course_work/services/lockouts.py, course_work/services/two_step_sign_in.py, course_work/rate_limit.py, course_work/security.py, frontend/app/login/page.tsx
- tests: tests/test_lockout.py, tests/test_lockout_settings.py, tests/test_two_step_sign_in.py, tests/test_two_step_sign_in_requirement.py, tests/test_remembered_browsers.py, frontend/app/login/page.test.tsx
- criteria: V08-C2, V08-C10, V08-C11

## V6.4 Authentication Factor Lifecycle and Recovery
- impl: course_work/services/password_resets.py, course_work/services/invitations.py, course_work/services/email_links.py, course_work/services/link_lifetimes.py, course_work/services/two_step_sign_in.py, course_work/reset_authenticator.py
- tests: tests/test_password_reset.py, tests/test_accepting_invitations.py, tests/test_link_lifetimes.py, tests/test_recovery_codes.py, tests/test_resetting_an_authenticator.py, tests/test_reset_authenticator_command.py
- criteria: V08-C12, V08-C13, V08-C14, V08-C15

## V7.2 Fundamental Session Management Security
- impl: course_work/services/sessions.py, course_work/deps.py, course_work/routers/auth.py, course_work/security.py, course_work/models.py, docs/adr/0020-sessions-are-rows-on-the-server-carried-in-an-httponly-cookie.md
- tests: tests/test_sessions.py
- criteria: V08-C18

## V7.4 Session Termination
- impl: course_work/services/sessions.py, course_work/services/session_times.py, course_work/routers/auth.py, course_work/routers/users.py, course_work/services/password_resets.py, frontend/components/auth-provider.tsx
- tests: tests/test_sessions.py, tests/test_session_settings.py, tests/test_password_reset.py, tests/test_change_password.py, frontend/components/auth-provider.test.tsx, frontend/app/(wiki)/admin/sign-in-settings/sessions-section.test.tsx
- criteria: V08-C3, V08-C4, V08-C5, V08-C6, V08-C7, V08-C15

## V8.1 Authorization Documentation
- impl: docs/security-requirements.md, docs/adr/0007-system-administrators-are-peers-there-is-no-superadmin.md, docs/adr/0008-the-global-role-gives-nothing-inside-a-hub.md, docs/adr/0012-an-editor-disposes-only-of-pages-they-created.md, docs/adr/0015-who-may-do-what-in-a-hub-is-asked-of-one-module.md, course_work/hub_acts.py
- tests: tests/test_the_permission_table.py
- criteria: nothing found

## V8.2 General Authorization Design
- impl: course_work/hub_access.py, course_work/hub_acts.py, course_work/deps.py, course_work/refused_access.py, migrations/versions/0051_every_table_is_under_row_level_security.py, migrations/versions/0052_a_passage_is_given_only_to_a_question_of_its_hub.py
- tests: tests/test_hub_access.py, tests/test_the_permission_table.py, tests/test_every_route_under_a_hub_asks.py, tests/test_only_from_own_pages.py, frontend/lib/permissions.test.ts
- criteria: V06-C2, V06-C9, V08-C9

## V8.3 Operation Level Authorization
- impl: course_work/routers/hubs.py, course_work/routers/pages.py, course_work/routers/attachments.py, course_work/routers/chat.py, course_work/routers/question_records.py, migrations/versions/0053_an_asker_reads_their_own_question_records.py
- tests: tests/test_another_hubs_attachment.py, tests/test_another_persons_chat_session.py, tests/test_who_sees_which_version.py, tests/test_who_moves_and_deletes_a_page.py, tests/test_reading_question_records.py, tests/test_auth_hubs_pages.py
- criteria: V06-C2, V06-C9, V08-C5

## V11.3 Encryption Algorithms
- impl: course_work/data_keys.py, course_work/re_encrypt.py, course_work/services/storage.py, course_work/services/two_step_sign_in.py, data-key.sh
- tests: tests/test_adding_a_data_key.py, tests/test_re_encrypt_command.py, tests/test_storage.py, tests/test_two_step_sign_in.py
- criteria: V03-C3

## V11.4 Hashing and Hash-based Functions
- impl: course_work/security.py, course_work/routers/auth.py, course_work/services/sessions.py, course_work/services/two_step_sign_in.py, course_work/services/rag/answer_memory.py
- tests: tests/test_sessions.py, tests/test_password_reset.py, tests/test_recovery_codes.py, tests/test_remembered_browsers.py
- criteria: V08-C17, V08-C18

## V12.1 General TLS Security Guidance
- impl: Caddyfile, compose.production.yaml, certificates/
- tests: tests/test_deployment.py
- criteria: V03-C7, V08-C8

## V12.2 HTTPS Communication with External Facing Services
- impl: course_work/services/ai/serving.py, course_work/services/ai/providers.py, course_work/services/mail.py, Dockerfile
- tests: tests/test_mail.py, tests/test_mail_settings.py, tests/test_registering_providers_and_models.py
- criteria: V03-C7

## V12.3 General Service to Service Communication Security
- impl: compose.production.yaml, Caddyfile, course_work/services/ai/tei.py, course_work/database.py, course_work/config.py
- tests: tests/test_deployment.py
- criteria: V03-C1, V03-C7, V05-C3

## V13.2 Backend Communication Configuration
- impl: course_work/database_accounts.py, course_work/database.py, course_work/config.py, compose.production.yaml, migrations/versions/0051_every_table_is_under_row_level_security.py, docs/adr/0021-each-part-connects-as-its-own-database-account-under-row-level-security.md
- tests: tests/test_database_accounts.py, tests/test_the_guard_on_connections.py, tests/connection_guard.py, tests/test_deployment.py
- criteria: V03-C1, V03-C2, V05-C3, V06-C6

## V13.3 Secret Management
- impl: course_work/config.py, course_work/data_keys.py, course_work/services/ai/providers.py, compose.production.yaml, Dockerfile, data-key.sh
- tests: tests/test_secret_files.py, tests/test_settings.py, tests/test_adding_a_data_key.py, tests/test_deployment.py
- criteria: V03-C5, V03-C6, V03-C8, V03-C9, V03-C10

## V13.4 Unintended Information Leakage
- impl: course_work/main.py, course_work/openapi_document.py, course_work/schemas.py, Caddyfile, frontend/next.config.ts, frontend/lib/api/errors.ts
- tests: tests/test_no_question_text_in_the_log.py, tests/test_how_users_appear.py, tests/test_the_openapi_document.py, tests/test_secret_files.py
- criteria: V03-C4, V03-C6, V06-C7, V08-C1, V08-C14

## V14.1 Data Protection Documentation
- impl: docs/security-requirements.md, docs/adr/0018-question-records-are-append-only-by-database-triggers-whatever-the-role.md, docs/adr/0026-data-at-rest-is-encrypted-by-the-disk-and-attachments-and-authenticator-secrets-by-the-wiki.md, docs/adr/0014-the-embedding-model-is-chosen-per-hub-under-its-model-policy.md
- tests: nothing found
- criteria: nothing found

## V14.2 General Data Protection
- impl: course_work/services/personal_data.py, course_work/services/question_records.py, course_work/services/ai/model_giver.py, course_work/services/ai_notice.py, course_work/routers/users.py, course_work/routers/question_records.py
- tests: tests/test_exporting_a_persons_data.py, tests/test_pseudonymising_an_account.py, tests/test_keeping_question_records.py, tests/test_a_hubs_model_policy.py, tests/test_ai_notice.py, tests/test_another_persons_chat_session.py
- criteria: V03-C4, V05-C1, V05-C2, V05-C4, V06-C5, V06-C9

## V14.3 Client-side Data Protection
- impl: frontend/components/auth-provider.tsx, frontend/components/shell/sidebar.tsx, course_work/services/sessions.py, course_work/routers/auth.py, course_work/routers/chat.py, course_work/routers/attachments.py
- tests: frontend/components/auth-provider.test.tsx, tests/test_sessions.py, tests/test_remembered_browsers.py
- criteria: V08-C9

## V15.1 Secure Coding and Architecture Documentation
- impl: docs/adr/, docs/security-requirements.md, docs/sr-16-report.md, docs/diagrams/, README.md, RUNNING.md
- tests: nothing found
- criteria: V02-C4

## V15.2 Security Architecture and Dependencies
- impl: pyproject.toml, uv.lock, frontend/package.json, frontend/package-lock.json, Dockerfile, frontend/Dockerfile, Makefile, compose.production.yaml
- tests: tests/test_deployment.py
- criteria: V02-C1, V02-C2, V02-C3, V02-C4

## V15.3 Defensive Coding
- impl: course_work/schemas.py, course_work/services/rag/served_sources.py, course_work/deps.py, course_work/hub_administrators.py
- tests: tests/test_the_openapi_document.py, tests/test_how_users_appear.py, tests/test_last_hub_administrator_at_the_same_time.py, tests/test_only_from_own_pages.py
- criteria: V02-C5, V03-C4

## V16.2 General Logging
- impl: course_work/config.py, course_work/security_events.py, course_work/worker.py, course_work/services/question_records.py
- tests: tests/test_no_question_text_in_the_log.py, tests/test_security_events.py, tests/test_question_records.py
- criteria: V06-C1, V06-C8

## V16.3 Security Events
- impl: course_work/security_events.py, course_work/routers/security_events.py, course_work/services/security_event_list.py, migrations/versions/0043_security_events.py, frontend/app/(wiki)/admin/security-events/page.tsx
- tests: tests/test_every_security_event_is_recorded.py, tests/test_security_events.py, frontend/app/(wiki)/admin/security-events/page.test.tsx
- criteria: V06-C2, V06-C8, V07-C1, V07-C9

## V16.4 Log Protection
- impl: migrations/versions/0041_question_records_are_append_only.py, migrations/versions/0043_security_events.py, migrations/versions/0051_every_table_is_under_row_level_security.py, course_work/database_accounts.py, course_work/routers/security_events.py
- tests: tests/test_question_records_are_never_changed.py, tests/test_database_accounts.py, tests/test_security_events.py
- criteria: V06-C4, V06-C6

## V16.5 Error Handling
- impl: course_work/main.py, course_work/services/rag/answering.py, frontend/lib/api/errors.ts
- tests: tests/test_the_answering_model_times_out.py, tests/test_a_refusal_by_a_limit_says_why_and_until_when.py
- criteria: V06-C7, V07-C9
