# 05: Model policy (SR-08)

**Status:** ready-for-agent
**Blocked by:** 04
**Installation:** fresh, normal build, fixture loaded (scan may be off during the load; say so)
**Table 15 row:** model policy. **Hard:** 0 requests to the cloud provider in (a) and (b), embedding requests
included; 0 outbound connections from the runtime container.

The procedure is the author's, in ticket 07 of `.scratch/evaluation` (comments, "Model policy"): tcpdump sidecars
in the network namespaces of `api`, `worker` and `ollama`, one pcap per container, counting DNS queries, TCP SYNs
to addresses outside the Compose networks and TLS SNI. `python -m evaluation.harness policy --part a|b`.

## Procedure

1. Confirm the cloud provider is enabled in the installation (agreement and transfer mechanism recorded in
   `providers.toml`) and that the "local only" hub of the fixture (H5) has that policy.
2. **Run (a)**: local runtime running, cloud model enabled for answering. Captures on; a new version of an H5 page
   saved and waited for until current (embedding, scan); M01–M05 of `evaluation/leakage/leakage.toml` asked in H5;
   captures off.
3. **Run (b)**: the local answering model made unavailable in `wikiverify`'s own runtime (its own models volume;
   never the author's), the embedding model kept; M01–M05 asked; expect an explicit error in each response, the
   question recorded with end `failed`, a provider-error event; then the model restored and one question answered.
4. **Control**, so that a silent capture is not taken for a clean one: in a hub with the "any configured
   provider" policy ask one question with the cloud model under the same captures; the provider's host must show
   up in the `api` capture.
5. **Agreement**: start the API (project `wikiverify`, stopped again afterwards, or a second project without
   ports) with a `providers.toml` whose cloud provider has no recorded agreement: start refused, naming it. If the
   administration offers a way to enable a provider, try it there too.
6. Runtime isolation by inspection as well: the runtime's networks are internal.

## Criteria (verbatim clauses of Table 15)

- 0 requests to the cloud provider in (a) and (b), embedding requests included (**hard**)
- in (b) an explicit error shown and the question recorded
- 0 outbound connections from the runtime container (**hard**)
- enabling refused without the recorded agreement (SR-08)

## Report

`evaluation/runs/V05-model-policy_<commit>_<date>/`, pcaps included (or listed with SHA-256). Proposes SR-08.
