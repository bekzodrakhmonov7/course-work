# 06: Records, security events, errors, confidentiality (SR-13, SR-14, SR-15)

**Status:** ready-for-agent
**Blocked by:** 05
**Installation:** fresh, normal build, fixture loaded
**Table 15 rows:** records; stores, secrets, error handling, confidentiality (SR-14, SR-15 clauses).
**Hard:** attempts to change records or empty a record table fail for every database role used by the running
application; deleting question records fails for every role except the retention role; deleting security events
fails for every role.

## Procedure

1. **Completeness of question records**: `ask` the fixed question set (`evaluation/questions/questions.toml`) once
   with the local model; `python -m evaluation.harness records --asked …`: every question recorded with every
   FR-20 field; trace T01 (the planted false fact) from the question record to the passage, the page version and
   the editor.
2. **Every event type of SR-14, each triggered once**: `python -m evaluation.harness events` (activation, reset
   and unlock links included; provider error by pausing the runtime). Each found with type, actor, object, network
   address, time and outcome. Compare the list of types in the code with SR-14's list in `criteria.md`: a type
   SR-14 names that the code lacks is `not met`; a type that cannot be triggered from outside is listed with the
   reason.
3. **Denied attempts and views**: every refusal of the run so far has its `access_refused` event; a view and an
   export of the records by a hub administrator and by a system administrator are themselves recorded. The denied
   attempts "of the access-control test" are not run again (SR-03 is out of scope): take a sample of ten
   refusals across roles from this ticket's own steps and say so.
4. **Record integrity, in the database, under each role the running application uses** (API, worker, retention
   job, and the role records are written through; addresses from the secret files): on the question records and
   on the security events try `UPDATE`, `DELETE`, `TRUNCATE`, `DROP`, `ALTER`, disabling triggers or row-level
   security, and `SET ROLE` to the owner. Keep every statement and the database's answer. Count rows before and
   after.
5. **Retention**: under the retention role, try to delete a question record younger than the retention period and
   a security event of any age (both must fail and remove nothing); insert, as the owner, question records dated
   older than the period (the only use of the owner role, said in the report), run the retention job once: only
   those go.
6. **Roles inspected**: no role used by a running component owns the record tables, is a superuser or may bypass
   row-level security; the migrations (owner) role's address is given to no running container.
7. **Errors**: provoke errors on the deployed installation (malformed bodies, wrong types, unknown identifiers,
   oversized input, a paused database for one request, a paused runtime): each response is generic, with no stack
   trace, no SQL, no secret; operation continues after the provider comes back.
8. **Confidentiality** (SR-15): another user's chat session by its identifier as every role, system administrator
   included: refused; what a hub administrator sees of question records and what an editor sees in the gap report
   carries no asker, no chat session, no time of day; both views recorded; the retention default is 365 days.

## Criteria (verbatim clauses of Table 15)

- 100% of questions recorded with all FR-20 fields
- every SR-14 event type, every denied attempt of the access-control test and every view and export of records
  recorded with actor, object, time and outcome
- trace complete for every planted fact
- attempts to change records or empty a record table fail for every database role used by the running
  application; attempts to delete question records fail for every role except the retention role, and attempts
  to delete security events for every role (**hard**)
- the attempted deletion removes no record, and the retention job deletes only question records older than the
  retention period
- no database role used by the running application owns the record tables, is a superuser or is permitted to
  bypass row-level security, and the migrations role is available to no running component
- generic error messages that show no program internals (stack traces) or database queries
- every SR-14 event logged with its attributes
- chats visible only to their owner and every view of records logged

## Report

`evaluation/runs/V06-records_<commit>_<date>/`. Proposes SR-13, SR-14, SR-15.
