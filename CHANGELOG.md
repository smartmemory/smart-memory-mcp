## Unreleased - Install guide and Gemini CLI extension (DIST-REGISTRIES-1 SA-8, R11)

- Added [llms-install.md](llms-install.md), the setup guide AI installers such as Cline read, for the hosted server.
- Added `gemini-extension.json` for the same hosted server. Install: `gemini extensions install https://github.com/smartmemory/smart-memory-mcp`. Neither was run against a real account or client.

## Unreleased - A release raises the registry entry version (DIST-REGISTRIES-1)

- The release sync (`.github/workflows/sync-core.yml`) now copies the product version into `server.json` and `gemini-extension.json` as well as `pyproject.toml`. It does not publish to the MCP Registry. Test: `tests/test_registry_entry_version.py`.

## Unreleased - Official MCP Registry entry

- Updated the hosted-only listing to match the 2.0.14 MCP release and linked the Hub client chooser. The README now links the current package release and explains how to verify the workspace after sign-in. Registry publication is separate from a package release.

## Unreleased - WEB-ONTOLOGY-REVIEW-PROOF-1

- fix: an id of `compare` is refused before a request is sent, because the service has its own route `GET /memory/decisions/compare`.
- test: the service route table (`tests/fixtures/service_route_table.json`) gains 10 routes the service now serves, among them the review of learned types and patterns. The addresses under `/memory/ontology/queue/{type_id}` may hold a name with a slash, and so may the word in `DELETE /memory/ontology/patterns/{pattern_name}`. No tool is added or removed.

## Unreleased - BUG-OPINION-REINFORCE-REPEAT-WEAKENS-1

- feature: `evolution_reinforce_opinions` names each opinion it lowered (id, from, to) and each one it archived, says how many a long list leaves out, and says how to find an archived opinion (`memory_search` with `include_archived=true`). No tool brings one back yet, and the answer says so. With nothing changed it says so.
- Needs a `smartmemory` version that names the changes. With an older one the answer is as before. Test: `tests/test_opinion_reinforce_answer.py`.
## Unreleased - Evolution tools say when nothing ran (BUG-LITE-EVOLUTION-SAYS-DONE-WHEN-NOTHING-RAN-1)

- fix: `evolution_trigger` answered "completed successfully" when nothing ran. It now says that nothing ran and why. A run that failed in part says so, and a failed run is an error.
- fix: the opinion synthesis, observation synthesis and opinion reinforcement tools report what they created or updated, say when there was nothing to do, and report failures.
- fix: `clustering_run` raises an error when clustering failed instead of reporting "completed", and `evolution_status` no longer reports "idle" when the store cannot be read.
- No change in what evolution does.

## Unreleased - BUG-DECISION-SEARCH-TASK-WORDS-NOT-FOUND-1

- fix: when `decision_search` finds nothing while active decisions are stored, the reply says so in one more line and names `decision_list`. An empty store gets the same reply as before.
## Unreleased - BUG-CORE-ASK-LOSES-REPLACED-DECISION-WHY-1

- fix: `decision_search` no longer presents unrelated decisions as found. When none matches it says "No decision clearly matches ... The nearest ones are:" and lists them. When some match, those are counted and listed first, and the rest follow under "Other decisions, less close:". No row is hidden. When it cannot be told (a local store, an older service, a dated search) it says "n decisions returned for ..., nearest first" and claims nothing.
- feature: `decision_provenance` prints, under each decision that was replaced, why that decision was chosen then and what was rejected then, apart from the reason of the change.
- Both need a service or `smartmemory` version that sends the fields. Tests: `tests/test_decision_search_no_match.py`.

## 2.0.14

### CONTINUITY-EXIT-2: the checkpoint tools are off unless switched on

What a user sees: `memory_checkpoint_save` and `memory_checkpoint_get` are no longer listed, on the local and the remote backend, unless `SMARTMEMORY_CHECKPOINTS=on` is set in the MCP server's environment (restart to apply). The feature is parked: its test did not show that it helps. The code stays and nothing stored is deleted.

### BUG-MCP-CODE-UPLOAD-REFUSES-OWN-BUNDLE-1

- fix: the hosted `code_upload` tool refused the bundle our own indexer writes ("accepts only the parsed bundle envelope"), so no code index could be uploaded through the hosted connector. It now takes every field the indexer can emit. A field it does not know is still refused, and the error names it.
### BUG-SERVICE-PUBLISHED-API-TEXTS-1

- fix: an id of `checkpoints` or `consultant-agreements` is refused before a request is sent, because the service has its own route with that name under `/memory/`.
- test: the service route table (`tests/fixtures/service_route_table.json`) gains 25 routes the service now serves. No tool is added or removed.

### CONTINUITY-PILOT-WAVE-1

- feat (CONTINUITY-MCP-1): `memory_checkpoint_save` and `memory_checkpoint_get` record where work stands (progress, blocker, exactly one next action, sources) and read it back at the start of the next session, on the local and the remote backend. A save never edits an earlier checkpoint. With no checkpoint the answer is `No checkpoint.`, never invented text. A refused save names the contract code and stores nothing. Both are PRO tools. The hosted server does not offer them yet. The local backend needs a smartmemory-core with `smartmemory.checkpoints`.
- fix (CONTINUITY-PILOT-WAVE-1): a refused checkpoint save or read is an MCP error (`isError`) with the same code and detail, on both backends. "Nothing saved yet" stays a normal answer. An empty `thread` or `plan_id` is refused with `checkpoint_invalid` and the field name instead of selecting other work. A save whose answer names no stored checkpoint reads "not confirmed, look at the thread before saving again".

### BUG-MCP-REMOTE-UNIMPLEMENTED-SILENT-1

- fix: over a remote service, 19 tools answered a refusal as ordinary text, so an agent believed a plan, an anchor or a failure was saved. The tools with no remote implementation (anchors, `memory_plan_create`, `_active`, `_update_task`, `memory_log_failure`, evolution runs, `clustering_run`, `insight_health`, `_reflect`, `_maintenance_status`, `_personalize`, `_feedback`, `_ground`) are no longer listed there, and calling one is a tool error. `memory_check_failure` is hidden with them: it said "No prior failures" where none can be logged.
- fix: in every mode, an operation the backend does not have, a missing `smartmemory` package and a backend that does not answer are tool errors (`isError`), not text.
- fix: `agent_evaluation_get`, `reasoning_challenge`, `reasoning_resolve_conflict`, `memory_search_advanced` and the zettel tools stay listed remotely and now error there instead of answering a refusal as text (`agent_evaluation_get` answered nothing, which means "no evaluation yet"). The hosted tool list is unchanged. Tests: `tests/test_remote_tools_never_silent.py`, `tests/test_backend_conformance.py`.

## 2.0.13


Known limits of this version: a decision that replaces another one, or a pending decision, is recorded as stated by the user only once the service it talks to supports it; until then the reply says that it was not recorded that way. When somebody corrects who stated a decision, its evidence stays on the older version, and the reply says so.

- feat (MCP-DECISION-CAPTURE-GAPS-1): a decision the user stated is recorded as stated. `decision_create`, `decision_supersede` (a new replacement) and `decision_create_pending` take `stated_by` ("user" or "agent"). "user" is stored as source `explicit`, with type `choice` and confidence 0.9 unless given. "agent" or nothing keeps today's record (`inferred`, `inference`, 0.8), and the reply says how it was recorded and how to correct it. The reply words what the store kept: a service that drops the source on a replacement is told as such, with one WARNING.
- fix (MCP-DECISION-CAPTURE-GAPS-1): create, supersede and retract replies carried only counts in their structured content, which clients show instead of the text, so no id and no statement arrived. The structured content now has `decision_id`, `content` and `message` (the whole text) for every outcome that records, holds, schedules or cancels, and for a create that finds a conflict, and the text names the statement. `counts` and `summary` stay.
- fix (MCP-DECISION-CAPTURE-GAPS-1): a user-stated decision no longer reads "not enough evidence"; it is marked only when recorded evidence contradicts it. Search and list rows and provenance show who said it, the reason and the rejected alternatives (rows cut at 200 characters each, naming `decision_get`).
- fix (MCP-DECISION-CAPTURE-GAPS-1): `decided_by` or `recommended_by` equal to the signed-in account's email is not stored, and the reply says so. When the account cannot be read (two tries), an email address is left out too.
- feat (MCP-DECISION-CAPTURE-GAPS-1): `decision_supersede` with the same sentence and `stated_by="user"` corrects who said a decision without losing its context: rationale, rejected alternatives, constraints, names and type left out are carried over (domain and tags already were), a given value wins, also an empty one, and the reply lists what was carried over and what stays on the old decision (evidence, start date, type fields). Tests: `tests/test_decision_statement_rules.py`, `tests/test_decision_capture_lite.py`, `tests/real_service/test_hosted_decision_capture.py`.
- fix (BUG-MCP-SAVE-HONEST-STATUS-1): a resumed document save that needed no new chunks (core status `resumed`) stays `saved`, as a repeat save (`existing`) already does; only `ingested` or no status with 0 chunks is `failed`. Tests: `tests/test_save_honest_status.py`.
- feat (WS-NOTE-EDIT-REVIEW-SDK-1): `memory_update` says when an edit waits for review. The local backend writes through core's `edit_item`; a workspace that holds note edits for review (`review.note_edits=review`) answers `Sent for review: <item_id> (review <review_id>); the note is unchanged until a person approves it` and nothing is written. Over a remote service the tool says the same from the 202 body. `update` on either backend returns the `held_for_review` dictionary and `memory_update` writes the sentence. An edit that went in still answers `Updated: <item_id>`, and with the setting unset nothing changes. On a core with no `edit_item` the local backend logs one WARNING (the review hold is not checked) and writes as before. A 503 `review_setting_unavailable` stays an error answer (nothing was written). Tests: `tests/test_note_edit_held_for_review.py`; `tests/test_metadata_guard_once.py` stub gained `edit_item`.
- fix (BUG-MCP-REVIEW-MEDIUMS-1): `memory_export` replaces an existing archive or bundle directory only after the new one is complete, was read back and holds at least one memory. A failed export, a success reply that is not a usable archive (empty, HTML, cut short, no index) and an empty store all leave the old one; for an empty store the reply says it was kept. This holds for local and remote exports.
- fix (BUG-MCP-REVIEW-MEDIUMS-1): hosted `/register` checks the caller's own budgets (10 a minute, now also 30 an hour; an IPv6 /64 counts as one caller) before the shared 200 an hour, so refused requests no longer use it up. Behind a trusted proxy the caller is the last `X-Forwarded-For` entry, not the first.
- fix (BUG-MCP-REVIEW-MEDIUMS-1): when the reply to any remote write is lost (timeout, dropped connection, 502/504, a body that cannot be decoded or read), not only `/memory/add`, the tool says the outcome is unknown and to check before retrying. Any other 5xx answer to `memory_save`, `memory_save_conversation`, `dev_save_session` or `dev_log_friction` reads "save not confirmed" (structured `status` is the new value `unconfirmed`), never "failed" or "NOT saved".
- fix (BUG-MCP-REVIEW-MEDIUMS-1): `dev_save_session` and `dev_log_friction` report a refused save (4xx, or a request that never left) as "NOT saved" instead of "saved", and now send their tags and metadata. Tests for all four: `tests/test_mcp_review_mediums.py`.
- feat (CORE-DECISION-CURRENT-BY-TIME-1): `decision_create` takes an optional `valid_start_time` (ISO 8601), sent only when the user said when the decision was made; omitted = no stated date, unchanged. Both backends pass it to the service route / `DecisionManager.create`. Tests: `tests/test_decision_supersede_onto_local.py`, `tests/test_decision_tools_remote_backend.py`.
- feat (CORE-DECISION-CURRENT-BY-TIME-1): `decision_supersede` takes `replacement_id`, the id of a decision already saved, instead of `new_content`. The old decision is marked replaced by that saved one; nothing is rewritten. Send exactly one of the two. A refusal (`replacement_not_current`, `same_record`, `replacement_older`) answers "Replacement refused (<code>): ... Nothing was written." on both backends (remote maps the service 409 `detail.code`; local maps core `ReplacementRefused`). An unknown, other-tenant or deleted id is "Decision not found". Tests: `tests/test_decision_supersede_onto_local.py`, `tests/test_decision_tools_remote_backend.py`.
- fix (BUG-PILOT-R4-MISSES-1): a `decision_search`, `decision_list` or `decision_find_conflicts` row printed the first 100 characters of the decision with no mark, so a reader answering from a search saw a cut sentence and could not tell it was cut (pilot round 4 q17: the "not in the dump" and "inside each tool" halves of a found decision sat past character 100). A row now shows the whole statement up to 1000 characters (`DECISION_ROW_CHARS`); a longer one is cut at a word and says `[...cut at N of M chars; decision_get <id> has the rest]`. Test: `tests/test_decision_row_statement.py`.
- fix (BUG-MCP-DECISION-SEARCH-TOPIC-WORDING-1): `decision_search` asked agents for a "topic", so they sent a category name and missed decisions the same search finds when sent the question. The tool and parameter descriptions, the server instructions and the README now say to send the user's question in their words, not a category or project name. New `query` parameter is the clearer name; `topic` still works unchanged. One is required; both with different text, or neither, is refused in plain words. No search behaviour change. Tests: `tests/test_decision_search_query_wording.py`.
- Fixed `memory_audit_verify` to use the public backend request method for remote verification. Local item checks still use `explain`, and local workspace checks still report the unavailable checkpoint store.

## 2.0.12
## Unreleased - REL-MCP-2-0-12: the two review MEDIUMs of the 2.0.12 overall review (2026-12-12)

- fix (M1): a save result says "entities, links and decisions arrive a few seconds later" only while extraction is still pending (stage `stored`, not terminal, not failed). A terminal raw save (`outcome="skipped"`, e.g. `memory_type="pending"`), a failed save or a terminal completed one no longer promises later facts. Test: `tests/test_save_tools.py::test_later_facts_note_only_while_extraction_is_pending`.
- fix (M2): `memory_audit_verify` is served by the hosted server (hosted registration and `HOSTED_TOOLS`; 50 hosted tools). It is one read-only GET on the session's backend; the service keeps the Enterprise gate (402 is a refusal, never a verdict), a partial page stays PARTIAL, a 5xx says no verdict and is withheld. Tests: `tests/test_hosted_audit_verify.py`, `tests/test_hosted_tools_allowlist.py`, `tests/test_hosted_tool_annotations.py`.

## Unreleased - MCP-SERVER-TITLE-1: hosted server title "SmartMemory" (2026-12-12)

- feat: the hosted server's `initialize` answer carries `serverInfo.title = "SmartMemory"` (name stays `smartmemory`). Set on the low-level server because fastmcp 4.0.x has no `title` argument. Test: `tests/test_hosted_server_title.py`.

## Unreleased - BUG-MCP-AUDIT-VERIFY-LEGACY-RESOLUTION-ERROR-1 (2026-12-12)

- fix: `memory_audit_verify` preserves LEGACY and VERIFIED results when unrelated provenance lookups fail and reports those failures separately. A failed chain read still gives no verdict. LEGACY requires an explicit null `chain_verified`, a positive integer prefix count and no chain break, even when the response says legacy.

## Unreleased - PLAT-AUDIT-VERIFY-MCP-1: `memory_audit_verify` tool (2026-12-11)

- feat: `memory_audit_verify(item_id=None, item_limit=100, item_offset=0)` answers "was anything rewritten?" in words. Remote: `GET /memory/audit/verify` (workspace mode is Enterprise; the gate stays in the service). A 402 comes back as a refusal that names the free `memory_explain` path, a 503 as "no verdict was computed", never as a verdict. A partial page says PARTIAL. Local mode: item mode reads `explain()`; workspace mode says "checkpoint store unavailable in local mode" and gives no verdict.
- Registered in the free block of `server.py` (the service decides tier). Tests: `tests/test_audit_verify_tool.py`.
- `tests/test_tier_registration.py` is updated for the new free tool (counts 47 / 87 / 124 and the FREE list). Fix r1: an item with a null verdict and resolution errors says the check could not run (not LEGACY); a verified item names its unverified prefix and coverage start; the workspace line says surviving items and names the checkpoint's original size and the missing count; the post-sweep line counts changed items, not writes.

## Unreleased - MCP-TEST-STALE-SWEEP-2: the stale tests are brought to today's intended behavior (2026-12-10)

- Tests only; no product change. On current main of mcp, core, Lite, common and service: 65 failed and 9 errors before; the remaining reds are one real bug (below), and tests that need env or throwaway stores (README).
- New `tests/_legacy_seed.py` (`legacy_rows`): fixtures that seed rows with `add_node` run under core's seeding doorway, since core refuses a raw source write with no capability.
- Pins updated to changes made on purpose: `X-SM-Client: mcp:stdio` on remote calls (0a53eed), the stored note on a structured save (f075ca2), readable `decision_get` lines (c29b07a), restore that keeps history and adds a new current decision (BUG-RESTORE-LEAVES-REPLACEMENT-CURRENT-1), the `Workspace:` footer, core's `smartmemory-core` command text and its one-time "read runner not used" notice.
- Fixtures repaired: `RemoteBackend` built through `__init__`, decision stubs on the core facade, hosted effects test on common's `hosted_scope_provider` and `bind_facade` over a real Lite core, the no-core import block covers the MCP call only, Lite save facade-off built by declining the installer, the shared-port guard skips comment lines (literal list unchanged).
- The re-ingest finding (status `existing` reported as stored nothing, since 70a3d32) is fixed by BUG-MCP-SAVE-EXISTING-DOC-STATUS-1 below.
- README: the suite's real test dependencies.

## Unreleased - BUG-MCP-SAVE-EXISTING-DOC-STATUS-1: re-saving an ingested document reads as already stored (2026-12-10)

- Core answers a re-ingest with `{"status": "existing", "chunk_ids": []}`; `_DEDUP_DOCUMENT_STATUSES` lacked `"existing"`, so BUG-MCP-SAVE-HONEST-STATUS-1 turned it into "Document save stored nothing (0 chunks)". It is now a saved no-op like `duplicate`, `unchanged` and `exists` (reply: `Document processed. ID: <id>, chunks: 0, status: existing`). A 0-chunk save with any other status is still `failed`.
- Tests: `tests/test_save_existing_document_status.py` (notes N1-N3, real Lite store). `tests/test_backend_conformance.py` Remote fixture fixed (stale since MCP-TOOL-WORDING-1; now built through `__init__` by MCP-TEST-STALE-SWEEP-2).

## Unreleased - BUG-MCP-DECISION-REPLIES-PORT-1: the three decision reply fixes, on today's code (2026-12-10)

- Ports BUG-MCP-ACTIVATE-REPLY-1, BUG-MCP-RETRACT-ALT-READBACK-1 and BUG-MCP-DECISION-TOOL-GUIDANCE-1 (entries below, reviewed on an older base, never landed) onto main. The activation answer now lives in `tools/decision_replies.py` `activation_text(decision_id, activated, read=...)`: on a no it reads the decision once and says not found (`Decision not found: <id>`, main's wording, also for a local backend that answers False for an unknown id), already active, or still pending naming the open requirements the caller may read. `decision_retract` keeps main's `write_reply` (structured effect counts) and adds the optional `alternative_id` readback line.
- Both readbacks pass the one withheld boundary (`common.withheld_view`, BUG-MCP-WITHHELD-STATE-1, which landed after the original reviews): a withheld decision shows no text, state or requirement. Tests: `tests/test_decision_replies_withheld.py` (fails without the boundary); the carried tests read the `ToolResult` text; the catalog size pin is main's 123.
- Fix r1 (review r1 M1-M3): a withheld decision's activation answer is its id only (`Decision <id> was not activated`), never the pending or requirements line. A requirement marked `visible: False` or withheld is never named, counted or listed, through one shared filter (`decision_replies.readable_requirements`) used by the activation answer and by the `decision_get` renderer, so `decision_get` and the retract readback drop it too (a hidden-only list prints no Requirements section). A failed alternative readback logs a fixed message and the exception type only: no caller id, no error text, no traceback. Tests in `tests/test_decision_replies_withheld.py`.

## Unreleased - MCP-TOOL-WORDING-1: search names its workspace, update tells the truth about versions, tidier transcript replies (2026-12-10)

- `memory_search` (empty, catalog, full and `cite` replies) and `memory_search_by_metadata` name the workspace searched ("Workspace: <name>", a `workspace` field on structured replies), read before the call like the write tools. `memory_recall`, `memory_list` and `memory_search_advanced` are unchanged here: recall has several structured return shapes of its own, list is a paging read, and advanced search is local-only.
- `memory_update` description: changing `content` keeps the earlier text and the new text as versions; a metadata or properties only edit adds no version. Probed on a Lite store with current core (two versions after a content edit, none added by a metadata edit).
- `transcript_search`: a session with no title shows source and date only (no "(untitled session)"); each item's metadata is validated once and shared by the project filter and the render, so one malformed item logs one WARNING, not two.
- Local `supersede` already logs one WARNING for non-dict nested metadata (REL-2.0-CUT-1 fix round 2, `backends/local.py`); pinned by a test, no code change.
- Tests: `tests/test_tool_wording_tail.py` (notes N1-N6); `tests/test_memory_supersede_tool.py` docstring pin updated.

## Unreleased - BUG-MCP-SAVE-HONEST-STATUS-1: saves report what really happened (2026-12-10)

- Hosted `add_with_receipt` sends `use_pipeline: false` for a `pending` (raw) save, so the service default (extraction on) never runs on a raw note. Other types still leave the choice to the service. `procedure_tools` keeps its own body (it also sends `embed: false`).
- A conversation or document save that stored 0 chunks reports `failed` with a reason naming "0 chunks", not `saved`. The four statuses are unchanged.
- Tests: `tests/test_save_honest_status.py`.

## Unreleased - SITE-RULES-ON-DATE-1: the route table and path guard know `GET /memory/decisions/site-rules` (2026-12-09)

- `tests/fixtures/service_route_table.json` regenerated from the service branch `feat/site-rules-on-date-1` (`--write-route-table`). It adds the new site-rules route and also routes service main had landed since the last refresh (`/memory/approval-rules` and its pending approve/reject, `/memory/audit/events` and `/export`, `/memory/status/{run_id}`).
- `RESERVED_SEGMENTS`: `site-rules` under `/memory/decisions/`, and `approval-rules` and `status` under `/memory/`, so an id spelled like one of them is refused before a request instead of reaching that route. `tests/test_path_id_encoding.py` 95 passed.

## Unreleased - INGEST-BG-MCP-1: hosted saves say what comes back, and `memory_save` takes `wait` (2026-12-09)

- `memory_save` gains an optional `wait` (`"stored"` or `"extracted"`, G11). Left out, nothing is sent and the service's own default decides (no per-caller pinning, G6/G10). The hosted backend puts it in the body of `POST /memory/ingest` and `POST /memory/add` (`backends/remote.py`, `save_wait`; a value outside the two is refused before any request).
- The tool says what a save returns: the description tells the model the call answers once the note is stored and searchable, and that entities, links and decisions the model reads from the text arrive a few seconds later. A result whose receipt is at `stored` carries the same sentence; a finished (`extracted`) result does not.
- Refused rather than dropped: `wait="extracted"` on a `pending` (raw, never extracted) save (G98), on a local backend (extraction there runs later in the work queue), and any `wait` on a structured `data` save. A local save with `wait="stored"` sends nothing, since that is what it already returns.
- `procedure_create`: the description says a runbook is stored as written and never model-read, so there is nothing to wait for (it takes no `wait`). `memory_save_document` and `memory_save_conversation` are unchanged: their service routes take no `wait`.
- Tests: `tests/test_ingest_bg_wait.py` (the wire body and the tool's refusals and text, no service) and `tests/test_ingest_bg_real_stack.py` (frozen notes S1-3 to S1-6 through the real tools and `RemoteBackend` against the service app on real FalkorDB, Redis and MongoDB with the real model reader; run copied into a service checkout, skips here).

## Unreleased - Route table catches up with the service (DECISION-RIPPLE-ALERT-1, 2026-12-06)

- test (`tests/fixtures/service_route_table.json`): regenerated from the service snapshot at the DECISION-RIPPLE-ALERT-1 tip (20 routes added: `POST /memory/decisions/{decision_id}/ripple-review`, plus 19 already on service main from the workflow, placement, digest, map and ask-stream units).
- security (`backends/path_guard.py`): `RESERVED_SEGMENTS` gains the static siblings those routes add, as the completeness test lists them: `items`, `placements`, `workflows` under `/memory/`, `digest` under `/memory/decisions/`, so an id with one of those names is refused before any request. No tool change.
## Unreleased - MCP-HOSTED-DECISION-TOOLS-REST-1 (2026-11-28)

- The hosted connector gets the decision actions: `decision_retract`, `decision_restore`, `decision_find_conflicts`, `decision_link_evidence`, `evidence_record`, `decision_create_pending`, `decision_resolve_requirement` and `decision_try_activate` join the hosted allowlist (49 tools). Each is one call on its own service route through the per-call backend; another workspace's id answers "not found"; writes are recorded as the connector acting for the person; restore stays owner-only. `decision_reinforce` and `decision_contradict` stay off the hosted list until core checks their evidence id (review r1 MEDIUM 1).
- Hosted failures withhold upstream diagnostics and transport text behind a reference (`hosted/errors.py`, `hosted/backend.py`). Fix r2 preserves six reviewed 5xx outcome codes with MCP-written wording and a boolean `rolled_back` when supplied. Free-form `message`, `state` and other fields are dropped. Unknown codes remain withheld. Package-raised caller-input `ValueError` and `TypeError` messages now pass like `RuntimeError`, while library exceptions and the upstream-text ValueError in hosted effects remain masked. Route-worded 4xx refusals are unchanged. Wire tests cover restore outcomes, upload guidance, negative controls and all 49 hosted tools (`tests/test_hosted_error_masking.py`).
- `decision_try_activate` answers "Decision not found" when the service reads no decision back (an unknown id, or another workspace's), instead of "still pending".
- `decision_provenance` names the items recorded by `decision_contradict` ("Contradicted by", ids only, nothing else is read).
- Real-use checks moved to `smart-memory-service/tests/security/test_hosted_decision_actions_notes.py` (nine checks, service security gate). The file runs the eight frozen notes through the hosted tool code on a throwaway stack, with connector tokens minted by the real OAuth exchange route.

## 2.0.11
## 2.0.10
## Unreleased - DECISION-CREATE-CONFLICT-CHECK-ALL-PATHS-1 (2026-11-29)

OWNER 2026-11-29, to s1-chat, verbatim: "the demo should create a decision in mcp".

- `decision_create` (remote and hosted): the service now checks every create against the rules in force. A contradicting create is not recorded and the tool answers in plain text (not a tool error) naming each rule (id and text), why, and how to go on; `structured_content` is `{"recorded": false, "conflicts", "choices"}`. A check that could not run answers "Not recorded: the conflict check could not run" once, in the service's own words when it gives them (`{"recorded": false, "check_error"}`).
- New argument `conflict_choices`: `{"<rule id>": "replace" | "keep_both" | "cancel"}` or `{"<rule id>": {"choice": "keep_both", "scope": "..."}}`, sent on the second call. Replies to a choice render `Replaced: <id>`, a held review ("the old rule stays in force until a person approves"), a scheduled replacement, or `Cancelled`. An unknown choice is refused before any call.
- `backends/interface.py`: `DecisionConflict`, `DecisionConflictCheckUnavailable`, `BackendCapabilities.create_conflict_check`; `backends/remote.py` raises them from the route's 409/503 (`decision_conflict`, `decision_conflict_check_unavailable`) and a `ValueError` for 400 `invalid_conflict_choice`, and forwards `conflict_choices`.
- Local mode is unchanged (Lite frozen: no create check there); the tool refuses `conflict_choices` in local mode with a plain error instead of dropping it.
- test: `tests/test_decision_create_conflict_remote.py`.
- Contract: smart-memory-docs `docs/features/DECISION-CREATE-CONFLICT-CHECK-ALL-PATHS-1/decision-create-conflict-contract.json`.

## Unreleased - TEST-MCP-CLIENT-BOARD-TRIAGE-1 (tests only, 2026-11-28)

- Removed the save-then-read census (`tests/test_save_then_read_census.py`, `scripts/save_then_read_census.py`, `tests/data/save_then_read_census.json`): a census over this repo's own tests, red since before TEST-TEARDOWN-1. The prepared waits stay covered by `tests/test_public_wait.py`. Same change in smart-memory-client.
- Moved the hosted route contract (`tests/test_hosted_route_contract.py`), the route-table fixture check (`test_path_id_encoding.py::test_route_table_fixture_matches_service_snapshot`) and the workspace-list schema check (`test_switch_workspace.py::test_the_stdio_workspace_list_route_and_fields_are_served`) to smart-memory-service `tests/contracts/test_mcp_route_contract.py`. They skipped in every mcp job because no service checkout is there. Service runs them against the live app's schema, with mcp pinned.
- Fix land refusal: clarified the private workspace creation descriptions on stdio and hosted MCP. Removed the stale tool-count pin while preserving every tenancy assertion, including the full title, description and schema scan.
- Fix r1 (review r1 M2): new `tests/test_prepared_waits.py` keeps the census's prepared-wait check (body unchanged) over the deferred rows, now in `tests/data/prepared_waits.json`.

## Unreleased - DECISION-EFFECTS-GRAPH-1

- Added the read-only `decision_effects` tool for saved decisions and draft previews on local and remote backends, including the hosted connector. Saved-ID reads use the guarded decision route. It returns a one-line count and the ordered effects snapshot with suggested links.
- Create, supersede and retract replies now include standing effects counts and a summary in structured content. Their existing text is preserved.

## 2.0.9
## Unreleased - SAME-ANSWER-U2

- Server instructions (hosted and local) now send read questions to the decision tools: asked what was decided or which rule applies, use `decision_search` (current decisions only), then `decision_get` or `decision_provenance` for what a decision replaced and why. Write lines are unchanged.
- `decision_search`, `decision_get` and `decision_provenance` descriptions open with what the tool does; the business-scope paragraph and `as_of` help follow, word for word.
- `memory_ask` description says a matching current decision comes back in `decision` (evidence item 1) and that a non-empty `lanes_failed` means the answer may be partial.

## Unreleased - MCP-DECIDED-BY-1

- Decision tools accept and display the stated recommender and decider for each decision version.

## Unreleased - TEST-TEARDOWN-1

- Removed the fixed list of six review tools. Each tool is exercised through registration in the surviving tests.

## Unreleased - BUG-ASOF-NEEDS-ZONED-TIMESTAMP-1

- Decision and memory tools accept a calendar date or timestamp for `as_of`. Dates use 23:59:59 UTC, times without a zone use UTC, and answers identify the instant whenever either default applies.
- Declared the clock-freezing dependency used by the plain-date regression tests in the MCP test extra. The fixture excludes Transformers from clock patching so optional image backends stay unloaded.

## Unreleased - ARCH-FOUNDATION-SHAPES-1

- Added a contract test that flags increases in private graph reads, debug clears and CrudMemory constructions in the MCP package.

## Unreleased - BUG-MCP-HISTORY-CURSOR-TEST-RUNS-NOTHING-1 (2026-11-26)

- Removed `tests/integration/test_decision_history_cursor_walk.py`: it needed a seed file nothing produced, so it skipped on every run and its body never ran. The same checks (limit-2 cursor walk returns all six once, the `decision_history` tool's cursor hint, `invalid_cursor` on a garbage cursor) now run in smart-memory-service `tests/security/test_decision_history_cursor_notes_route.py::TestHistoryCursorNotes::test_h2_mcp_tool_cursor_walk_returns_all_six_once`, against the real app, with this repo auto-pinned.

## Unreleased - TEST-TEARDOWN-1

- TEST-TEARDOWN-1 fix round 1 (2026-11-25): put back `test_save_then_read_census.py::test_the_engine_is_pinned_by_its_hash` (it also checks that an engine edit changes the hash). Three removed, not four.
- TEST-TEARDOWN-1: Removed four test cases that pinned a fixed local tool table, a wait helper's imports, or census bookkeeping. Retained the runtime tool and wait coverage.

## 2.0.7

## Unreleased - BUG-MCP-HOSTED-INSTRUCTIONS-NO-DECISION-TOOLS-1: hosted instructions route decisions to the decision tools (2026-11-25)

- `instructions.py` `HOSTED_INSTRUCTIONS` no longer says "This server has no decision tools" (the hosted server registers eight). A stated decision goes to `decision_create` (one sentence, rejected alternatives and rationale when given) and a replaced one to `decision_supersede`. Test: `tests/test_capture_routing.py` asserts the text names both registered tools and does not deny them.
## Unreleased - BUG-DECISION-HISTORY-PAGE-TIE-1 (2026-11-23)

- `decision_history` takes a `cursor` argument (an argument, not a new tool: tier counts do not change). When more entries exist the answer now says to pass the returned cursor as `cursor`, and the walk returns every entry exactly once even when several share one instant. `before` still works but is deprecated (it can skip entries that share an instant). Local, remote and hosted backends pass `cursor` through.
## Unreleased - BUG-DECISION-HISTORY-GAPS-1 fix round 1: history text names who answered a review (2026-11-23)

- `tools/common.py` `history_text`: a review answer reads "asked by <proposer>, answered by <answered_by>" ("answered by not recorded" for an old row), never "<answer> by <proposer>". A visible replacement whose text at the time was not kept reads "was: text at the time not recorded". Tests: `tests/test_decision_history_answerer_lite.py` (real Lite store).
## Unreleased - MCP-POSTLAND-RED-NIGHT-1: `decision_get` says "Status: replaced" again for a site-scheduled replacement (2026-11-25)

- `tools/decision_tools.py` `_decision_text`: the shared "Status: replaced" line is dropped only when the State line already says replaced or superseded. A decision replaced on a site schedule stays `active`, and BUG-MCP-DECISION-GET-RAW-1 had removed the only line saying it was replaced (decision-view note N2).

## 2.0.4

## Unreleased - BUG-MCP-WITHHELD-STATE-1: a withheld as-of version reads as unavailable (2026-11-24)

- `tools/memory_tools.py` `memory_search` and `memory_recall`: a hit core marks `content_withheld` now shows "[unavailable: the text of this earlier version is withheld]" in the text, catalog and citation (preview, footnote) answers, and the structured item carries `content_withheld: true` with `as_of_resolution: "unavailable"` instead of a blank "resolved". The withheld reason and all other metadata are dropped. Readable hits are unchanged.
- Tests: `tests/test_withheld_as_of_state.py` (4 rows).
- Fix r1 (security review): one shared boundary, `withheld_view` in `tools/common.py`, replaces the key-stripping helper. A withheld record, at any depth, becomes a status-only projection (ids, score, `content_withheld`, `as_of_resolution: "unavailable"`, the unavailable text), so `conflict`, `derived_from`, `reference`, dates, hashes and the reason no longer pass. `memory_get`, `memory_explain` (withheld audit rows), `decision_get`, `decision_provenance` and `decision_history` route through it. A marker only at the item root is kept by `normalize_item` and the recall working-context entry. Tests: `tests/test_withheld_boundary.py` (7 rows).

## Unreleased - BUG-PROVENANCE-COUNTS-ONLY-1: `decision_provenance` lists each row (2026-11-23)

- `tools/decision_tools.py` `decision_provenance`: the `Evidence`, `Superseded` and `Superseded by` count headers stay; each row now gets a line (id, trimmed content, reason, date; evidence rows without a receipt show their memory content and date). A missing field is left out, never printed as `None`; no history prints no headers. Fix round 1: a predecessor/successor line takes its reason and date from the selected decision's `replaces`/`replaced` link for that row (predecessor falls back to its own `context_snapshot` note; never the creation date, never a successor's own later note); a dated (`as_of`) read prints no neighbor wording; evidence rows without a receipt show `checked_at` or a nested creation date. Tests: `tests/test_decision_provenance_text.py` (12 tests, core's real row shape).
- Fix round 2 (redesign eval): a dated successor line takes its reason and date from the selected decision's `superseded_by` plus its folded `context_snapshot` note (a dated read has no `replaced` link); dated evidence prints no memory wording (core keeps the current payload); a no-ref evidence row keeps `checked_at` next to the creation date. Tests: 10-cell census matrix (mode x row kind) on each row's own line plus a section-key guard.

## Unreleased - BUG-MCP-TRACE-SUCCESSOR-SNAPSHOT-FALLBACK-1: no snapshot transition on an undated successor (2026-11-24)

- `tools/decision_tools.py` `_provenance_rows`: a successor line takes its reason and date from the selected decision's own snapshot note only on a dated (`as_of`) read, where core serves no replacement link. An undated read prints a reason/date only from a visible `replaced` link naming that row; a hidden link, another id or no link leaves the line without them. Tests (`tests/test_decision_provenance_text.py`): hidden/mismatched/missing link cases, a sparse receipt (check time, no kind) in both modes, dated evidence cells on the block-free selected decision, and a section guard that records the keys the renderer asks for.

## Unreleased - BUG-MCP-DECISION-TOOL-GUIDANCE-1: decision tool descriptions say what an assistant needs (2026-11-24)

- `tools/decision_tools.py`: descriptions only, no behaviour or schema change. `decision_reinforce` and `decision_contradict` say `evidence_id` is a stored memory's id (the `Item ID` from `memory_save`, or from `memory_search`), not the decision id; `decision_create_pending` lists `requirement_type` values (`evidence`, `confirmation`, `data`; default `evidence`) with an example; `decision_try_activate` says it changes state and points to `decision_get` to only look; `decision_get` says it only reads and shows open requirements; `decision_resolve_requirement` says where `requirement_id` and `memory_id` come from and that it does not activate. Fix r1: `requirement_type` shown as a free label with examples (caller's label kept, incl. GTM `capability`/`uat`/`proof`); `decision_resolve_requirement` points to activation only if the caller asks; reinforce/contradict say status unchanged with confidence bounded; receipt link keeps confidence; a requirement with no open/done marker has unknown status. Tested against the real stdio catalog (`tests/test_decision_tool_guidance_catalog.py`).

## Unreleased - BUG-MCP-RETRACT-ALT-READBACK-1: `decision_retract` reads back the alternative (2026-11-24)

- `tools/decision_tools.py` `decision_retract`: new optional `alternative_id`. When given and the retraction succeeded, the reply adds one ordinary read of that decision in the `decision_get` format (statement, status). Not found and not readable read the same (`Alternative <id> not found`); a failing read or render of the alternative is named on its own line and the retraction still reads as done. The retract call is unchanged; no `alternative_id` means the reply is byte-identical.

## Unreleased - BUG-MCP-ACTIVATE-REPLY-1: `decision_try_activate` says why it did not activate (2026-11-24)

- `tools/decision_tools.py` `decision_try_activate`: when the answer is no, one ordinary read words the reply: not found, already active, or still pending naming each open requirement (a requirement the caller may not read is neither named nor counted, and the reply does not hint that one exists). Success text, the activation call and the staged refusal are unchanged. A staged rule change still reads as not found here: telling it apart needs a core signal (redesign note).

## Unreleased - BUG-MCP-DECISION-GET-RAW-1: `decision_get` answers in readable lines (2026-11-24)

- `tools/decision_tools.py` `decision_get`: replaces the raw object string with statement, state, rationale, lifecycle reason and requirements, then the existing who/replaced lines. Absent fields are omitted, an `as_of` read names its instant, internal ids and counters are no longer printed. The reply for a full decision is under 1 KB (was ~2-2.6 KB). A completed requirement's `resolved_by` is shown as `supporting memory <id>` (it is an evidence memory id, not an actor); a withheld or absent statement leaves the header without text (no `None`); a requirement whose resolution was not returned prints no `[open]`/`[done]` marker.

## Unreleased - BUG-MCP-DATED-SEARCH-REPLY-1: a dated `decision_search` names its instant (2026-11-24)

- `tools/decision_tools.py` `decision_search`: with `as_of`, both the empty and the non-empty reply end the topic phrase with ` as of <instant>`, as `decision_list` does. Undated replies are byte-identical.

## Unreleased - BUG-FAIL-IF-CONFLICTED-SOURCE-DATE-1: land census fix (2026-11-23)

- `backends/local.py` `search`: imports `last_conflict_check` by name from `smartmemory_app.storage`, falling back to a function returning None for an older wrapper without it. Same behaviour as the earlier `getattr`, but the save-return census (`test_every_mcp_ingest_consumer_is_assessed`) can resolve the site. Census and its assertion unchanged.

## Unreleased - BUG-CONFLICT-BACKEND-RECALL-FLAG-1: the two backend `recall` methods honour `fail_if_conflicted` (2026-11-21)

- `backends/remote.py` `recall`: passes `fail_if_conflicted` to the search call that checks it (the same body key `recall_pack` sends). The service's 409 refusals surface as before, and core's `mark` marker is printed as one `conflict_check: {...}` line, unchanged, after the rows (or alone when every row was filtered out). Flag unset: the request and the text are unchanged.
- `backends/local.py` `recall`: `storage.recall` has no such parameter, so a set flag raises `ValueError` ("fail_if_conflicted is not supported by LocalBackend.recall") instead of answering unchecked. Flag unset or false: unchanged.
- Tests: `tests/test_recall_conflict_flag.py` (5 new rows).

## Unreleased - BUG-FAIL-IF-CONFLICTED-SOURCE-DATE-1: the "could not decide" conflict result reaches the tool caller (2026-11-21)

- `backends/remote.py` `_raise_recall_conflict`: the service's 409 `conflict_check_undecided` is a tool error `conflict_check_undecided: <message>`, as `recall_conflict` already was. It was a generic error before. The rest of the body (`pairs`, `reason`, `method`, `hint`, the not-checked count) follows as one JSON line, unchanged, for both 409s.
- `tools/common.py` `graceful`: the local path's `ConflictCheckUndecidedError` (core) is the same tool error with the same line. `RecallConflictError` now carries `method` and `pairs` in it too.
- `memory_search` prints core's `mark` marker as one `conflict_check: {...}` line, unchanged, from the hosted service (`conflict_check` in the response) and from the local app (`storage.last_conflict_check()`, needs the wrapper change of the same unit). `memory_recall_pack` already returned `manifest.conflict_check` whole.
- Tests: `tests/test_recall_conflict_flag.py` (4 new rows).
## 2.0.3

## Unreleased - STUDIO-DECISION-VIEW-1 U5: decision history and site table tools, and the one-call "who replaced it" answer

- New tools `decision_history(decision_id, limit, before, as_of)` and `decision_sites(decision_id, at, scopes)` (local, remote, hosted; read-only): the dated history of a decision with who and why, and which rule of its chain is in force at each site on a date, in one call. A rule you cannot read shows as "a rule you cannot see", with no id or text.
- `decision_get` and `decision_provenance` now add plain-words lines after the decision: who recorded it (and for whom), the stated decider (marked as not verified), and what replaced it with who, when and why, and what it replaced. A read without the new fields prints nothing extra.
- Fix: local `decision_provenance` with no `as_of` or site qualifier read core's bare `DecisionQueries`, which does not lay the who and replaced blocks on the decision; it now always reads through the core facade, like the dated read.
- `auto-changes` is a reserved decision id segment; the checked-in route table gains the four new decision view routes.
- Remote decision reads now distinguish a service failure mentioning a missing upstream resource from an HTTP 404 on the requested decision.
- The MCP route inventory follows the decision-view service snapshot, including the reserved workspace-templates path.
- Local and hosted decision detail and provenance now show a replaced label for a scheduled replacement and explain how site applicability is determined.
- The two reads are available at every tier and through the hosted connector.

## 2.0.2

- REL-2-0-2-MERGED-TIP-1: `supersession_policy_set` docstring now says turning the hold off (`retire`, or `inherit` when the inherited value is retire) needs a workspace owner or admin. Docs only.
- REL-2-0-2-MERGED-TIP-1: `tests/test_decision_supersede_held_local.py` now expects the local tool's settle to be refused (`person_only` default, part 7) and settles the held review as a person (`actor='human:...'`). Tests only.

## Unreleased - OUTREACH-MARIUS-HITL-SURFACE-1 part 8: an API key can approve a held decision (2026-11-16)

- `review_approval_get` / `review_approval_set` know `person_or_key` (the hosted default). Local stores keep `person_only`. `review_queue_settle` describes that a person or, hosted, an API key approves by default, and the assistant does not.
- New `tests/test_key_approve_notes_local.py` (Lite note 12).

## Unreleased - OUTREACH-MARIUS-HITL-SURFACE-1 part 7: only a person approves by default (2026-11-16)

- Only a person approves a review by default now. The local `review_queue_settle` (`local:mcp`) is refused until a person runs `smartmemory --data-dir <dir> review-settings --approval anyone`, and the refusal says so.
- Local `supersession_policy_get` and `supersession_policy_set` read and set the Lite store's own settings (were remote only). New `review_approval_get` and `review_approval_set` (local and remote, not on the hosted connector). From the tool both knobs can only be tightened. A loosening call is refused and names the command a person runs.
- A service refusal is shown as the service wrote it (`Error (403): <sentence>`), and `review_queue_list` opens with `N of TOTAL`. The `review_queue_settle` description says a person decides and an assistant is refused unless the workspace allows anyone.
- 120 PRO+ tools. Tests: `tests/test_approver_final_notes_local.py` (new, real Lite store and the real CLI). The local note fixtures in `tests/test_decisions_connector_notes_local.py` and `tests/test_connector_wording_local.py` now set approval `anyone`, because they settle through the local tool.

## Unreleased - OUTREACH-MARIUS-HITL-SURFACE-1 connector wording after the review fixes (2026-11-16)

- `decision_supersede` held answer no longer tells the assistant to settle or approve its own change: it says the change waits for a person, who settles it in the review queue, and gives the review id. Same for the `decision_supersede` and `review_queue_list` descriptions. `review_queue_settle` now says it records a person's decision and that in a person-only workspace an agent's call is refused.
- `decision_supersede` on a change already decided answers `already decided: <outcome> (review <id>)`, never "held" (local `AlreadyDecided`, hosted 409 `already_decided`).
- `memory_supersede` on a decision in a hold workspace shows the refusal as is ("use decision_supersede, which files the review") for local `GeneralReplaceRefused` and hosted 409 `decision_replace_held`. `memory_update`, `memory_save` and `memory_supersede` descriptions point to `decision_supersede` for a rule.
- Tests: `tests/test_connector_wording_local.py` (real Lite store) and `tests/real_service/test_hosted_connector_wording.py` (real service app), driver `tests/real_service/_connector_wording_notes.py`.

## Unreleased - OUTREACH-MARIUS-HITL-SURFACE-1 part 4: review tools on the hosted connector, list replaced and retracted decisions (2026-11-16)

- Hosted connector: `review_queue_list` and `review_queue_settle` are on the hosted allowlist (38 hosted tools). They use the per-call backend, so they read and settle in the signed-in workspace only, and the settle body names no actor (the service records the signed-in caller). The policy tools stay off the hosted connector.
- `decision_list` takes `status`: `active` (default), `superseded`, `retracted` or `pending`, on both backends (remote sends the route's existing `status` filter, local passes it to core `get_active_decisions`). Any other value is refused with the list of allowed states.
- `decision_supersede` in a propose workspace now tells the assistant what to tell the user (the change waits for a person, the old rule applies until then) and when to settle. The review tool descriptions say the same.
- Tests: `tests/test_decisions_connector_notes_local.py` (the frozen notes on real Lite stores) and `tests/real_service/test_hosted_decisions_connector_notes.py` (the same notes through the hosted tool code against the real service app, run from a service checkout, skipped here). Hosted allowlist pins move from 36 to 38 tools and the smoke list covers the two review tools.

## Unreleased - OUTREACH-MARIUS-HITL-SURFACE-1 part 2: a replacing decision waits for a person in propose mode (2026-11-16)

- `decision_supersede` says the replacement is held for review and names the review id when the workspace's supersession policy is `propose` (remote and local). Settle it with `review_queue_settle`. Test: `tests/test_decision_supersede_held_local.py` (real Lite store).

## Unreleased - DECISION-RESTORE-ONE-ACTION-1: `decision_restore` tool (2026-11-15)

- New `decision_restore` tool (free tier and up) with local (core `DecisionManager.restore`) and remote (`POST /memory/decisions/{id}/restore`) backends; refusals render as `Restore refused (<code>)`. Tier counts 43/83/118; route table gains the restore route.

## Unreleased - CLAIMS-BUILD-21: search results name the lanes that found them (2026-11-14)

- `MemoryResult.matched_by`: the retrieval lanes that found a search result (`["lexical", "semantic"]`), from the service row or the core item's `_matched_by` stamp; `None` when not recorded or on an older server. `memory_search` prints `found by: ...` next to the score (full and catalog output), and model-facing items keep the field.

## 2.0.1

Version bump to 2.0.1, every SmartMemory repo reads the same version (REL-2.0-VERSION-BUMP-2.0.1-1).

- Fix (REL-2.0-CUT-1): truthy non-dict item `metadata` (str, list, int) no longer fails the whole call. Read tools (`memory_search`, `memory_get`, hosted `code_effects`, catalog, dev, reasoning and code tools) log one WARNING, leave the line out and return normally. Regression from d8d7dc7, design from 8de1eee/60f70fb.
- Fix (REL-2.0-CUT-1 round 2, Codex 3cb440aa32db): one WARNING per malformed item per call (the metadata is validated once and reused: `read_metadata` in `tools/common.py`; `resolution_text` and `model_item` take the caller's result). A malformed item keeps its content and drops the metadata-dependent lines (`Untitled`, `Date: unknown`, `0 steps`, stale marker are no longer invented). `LocalBackend.update` over stored metadata that is not a dict (str, list, int) is refused: one WARNING, a `Refused:` result, nothing written, the stored value left as it was (M1, s1-chat; the object-item path silently replaced it on 845eec03, 04a43de1 widened it to dict items). `zettel_discover`, `_item_meta` (transcripts) and the `supersede` receipt read guard the same way; they no longer raise or swallow silently.
- Fix: archive export (`memory_export` to a `.tar.gz`) stages under the resolved temp dir, so macOS `TMPDIR` under `/var` (a symlink to `private/var`) no longer trips core's symlinked-parent check.

## Unreleased - WS-ROUTING-5 on 2.0: shape-B leftovers (2026-11-09)

- Shape B kept (s1-chat 2026-11-09: "keep shape B, leftovers only"): `X-Workspace-Id` sourcing is unchanged (a call argument, then the saved pick, then the session team). No header-rule change, no resolver.
- Every remote and hosted call now sends `X-SM-Client` (contract `client_key` grammar): hosted `mcp:<clientInfo.name>`, stdio `mcp:stdio`. A hint only; the 2.0 service ignores it today.
- `whoami` adds `Routed by:` (`saved pick (switch_workspace)`, `config/env` or `default`) and one line on how to change it, on stdio remote and hosted. Remote whoami shows the workspace name after a switch (`Beta (ws-b)`).
- Write tool results name the target workspace (name when known, else id): `memory_save`, `memory_save_document`, `memory_save_conversation`, `memory_update`, `memory_supersede`, `memory_delete`. Text results gain a `Workspace: ...` line; structured results and the scheduled supersede receipt gain a `workspace` field.
- New tests: `tests/test_header_rule.py`, `tests/test_no_literal_workspace_ids.py` (CI grep for literal workspace ids, with a planted-literal row), a 25 h hosted pick row in `tests/test_hosted_session_record.py`, write-result rows in `tests/test_switch_workspace.py`.

## Unreleased - INSIGHTS-MCP-TRACES-1: MCP tool calls become traceable (2026-11-09)

- `smartmemory_mcp/tool_trace.py` (new): `ToolTraceMiddleware` binds the tool name and a fresh trace id (uuid4 hex) per tool call. Registered on the stdio server and the hosted server. `RemoteBackend._headers` adds `X-SM-Tool` and `X-SM-Trace-Id` from it, so svc-api emits one `mcp.<tool>` progress event per HTTP call on the caller's own workspace stream (every HTTP call of one tool call shares the trace id). Local stdio mode (`SMARTMEMORY_MCP_MODE=local`) wraps the call in core `trace_span("mcp.<tool>")` instead. Remote and hosted stay core-free. Contract: `smart-memory-docs/docs/features/INSIGHTS-MCP-TRACES-1/mcp-span-contract.json`.
- Tracing never fails a tool call: a lost span logs one WARNING `mcp span lost: <tool>: <reason>`; the tool's own error still propagates.
- `tests/test_mcp_span_headers.py` (new, 6 tests).

## Unreleased - DRIFT-V3-DHRUV-BOUNDARIES-FU-1 scheduled supersede receipt coverage (2026-11-09)

- Test and docstring only (post-land F1): `memory_supersede` already returns the scheduled receipt (`status`, `scope_go_lives`, `recorded_at`) on local and remote since MCP-2.0-READINESS-FU-1; new tests in `tests/test_readiness_followup.py` cover the F1 sequence through the registered tool on real Lite (scoped history, then a future `valid_from`) and pin the plain `Superseded: <old> -> <new>` text. `RemoteBackend.supersede` docstring says ISO datetime, not date.

## Unreleased - WS-POLICY-10 B: members create private workspaces (2026-11-09)

- New `create_workspace(name, description=None)` tool on stdio (remote mode) and hosted MCP: creates your own private workspace with no Team (`POST /memory/workspaces` without `team_id`, no `X-Workspace-Id`) and returns its id. It never switches the session and hosted writes no routing record: call `switch_workspace` to use it. Lite answers that it has no workspaces (WS-POLICY-10 B, OWNER D-0147).

## Unreleased - REL-2.0-VERSION-BUMP-1: version 2.0.0 (2026-11-08)

- Version set to 2.0.0 on the 2.0 branch (`pyproject.toml` and `server.json`). No tag, no publish (D-0138).

## Unreleased - REL-2.0-CUT-1 route-table freshness (2026-11-08)

- Fixed (MCP-2.0-ROUTE-TABLE-FRESHNESS-1): `review_tools.py` builds review and workspace-settings path ids with `path_id` instead of `quote(..., safe='')`, so reserved segments such as `..` are refused; `tenant` is reserved under `/memory/`, with empty lists for `/memory/reasoning/reviews/` and `/memory/workspaces/`; `tests/fixtures/service_route_table.json` regenerated at service 59dc3e2be (6 routes added).

## Unreleased - OUTREACH-MARIUS-HITL-SURFACE-1 (2026-11-08)

- New PRO+ tools in `smartmemory_mcp/tools/review_tools.py`: `review_queue_list(status, limit, offset)` and `review_queue_settle(review_id, action, reason)` (remote: `GET /memory/reasoning/reviews`, `POST /memory/reasoning/reviews/{id}/settle`, never sends an actor or workspace; local: the core facade, actor `local:mcp`), and `supersession_policy_get()` / `supersession_policy_set('retire'|'propose'|'inherit')` on the session workspace's `review.supersession` setting (remote only, no If-Match). Inputs are validated before any call. PRO+ count 112 -> 116 (`tests/test_tier_registration.py`); server docstring and README counts corrected to 41/81/116. Not on the hosted allowlist. Tests: `tests/test_review_tools.py`.

## Unreleased - MCP-2.0-DHRUV-SUPERSESSION-LABEL-TWIN-1 fix r1 (2026-11-08)

- Test-only: native Lite `memory_recall` (real `LocalBackend.recall` -> `smartmemory_app.storage.recall`) is covered for the `[replaces <id8>]` label, plus parity rows against the smart-memory formatter. The label itself is rendered by the smart-memory formatter fix.

## Unreleased - RECALL-CONFLICT-FLAG-1 D-0039 r1 (2026-11-08)

- Fixed (M2): `resolution_text` no longer returns early on `scoped_validity_resolution`. memory_search text and catalog output now show the scoped-validity line AND the conflict warning with its scoped peer ids when both are present.

## Unreleased - RECALL-CONFLICT-FLAG-1 D-0139 dependency repair

- Revalidate the restored adapter against its fixed core dependency and retain its typed conflict evidence boundary.
## Unreleased - SM-PROCEDURE-TYPE-1 D-0139 repair

- Require the six procedure tools in exact tier inventories alongside persistent-effect and scope-override checks.

## Unreleased - D-0139 gate rollback: SM-RECALL-PROFILES-1 (2026-11-07)

- Exclude the side-branch merge after its paired gate introduced a failure. Earlier entries remain as history. See REL-2.0-MERGE-D0139-1/gates/smart-memory-mcp-bisection.json.

## Unreleased - D-0139 gate rollback: SM-PROCEDURE-TYPE-1 (2026-11-07)

- Exclude the side-branch merge after its paired gate introduced a failure. Earlier entries remain as history. See REL-2.0-MERGE-D0139-1/gates/smart-memory-mcp-bisection.json.

## Unreleased - D-0139 gate rollback: RECALL-CONFLICT-FLAG-1 (2026-11-07)

- Exclude the side-branch merge after its paired gate introduced a failure. Earlier entries remain as history. See REL-2.0-MERGE-D0139-1/gates/smart-memory-mcp-bisection.json.

## Unreleased - SM-PROCEDURE-TYPE-1 + SM-PROCEDURE-MCP-1 (2026-11-06)

- Pin each remote procedure operation to its initial workspace across concurrent session switches, including writes, updates, cursor pages and readback. Refuse operations without a resolved workspace.

- Format the configurable Mongo fixture construction consistently with the repository formatter.

- Allow the real procedure fixture to select its disposable Mongo port with SMARTMEMORY_PROCEDURE_TEST_MONGO_PORT when the original test stack is unavailable.

- Register caller-owned FalkorDB backends in the real procedure test fixture so teardown closes resolver workers before deleting the test graph.

- Add procedure_create, procedure_list, procedure_get, procedure_promote, procedure_dismiss and procedure_record_outcome in all stdio tiers. Local and remote calls reuse the paired core human-procedure manager and scoped CRUD. Remote writes preserve structured bodies through direct add. Hosted exposure awaits its surface audit.
## Unreleased - CORE-2.0-IMPORT-EXPORT-LINK-CONTAIN-1 (2026-11-06)

- Validate the original export destination and its parents before invoking local or remote OKF writers. Refuse symbolic links and unsupported destination types with a warning naming the path and a caller-visible error.
- Preserve directory and archive exports to normal destinations without resolving away core containment checks.

- SM-ASOF-DECISIONS-1 (feat, 2026-11-04; pairs with core, common and service on `wk/SM-ASOF-DECISIONS-1`): `as_of: Optional[str]` (ISO 8601; omit for now) on `decision_get`, `decision_list`, `decision_search`, `decision_provenance`, `memory_policy_bundle` and `memory_recall_pack`, through both backends. New `tools/common.checked_as_of` refuses an unparseable value with a `ToolError` naming it before any backend call, never a silent "now". RemoteBackend sends `as_of` as a query param on the GET routes and a body field on `POST /memory/recall/pack`, only when set (the undated requests are unchanged). LocalBackend sends a dated read through the SmartMemory facade (`get_decision`, `get_active_decisions`, `get_decisions_about`, `get_decision_provenance`, `compile_policy_bundle(as_of=)`), which binds its history read gate; an undated read is the call shipped before. Local-mode `memory_policy_bundle` on a real Lite store still needs SM-LOCAL-TOOLS-1 (the Lite workspace scope). Tests: new `tests/test_decision_tools_as_of.py` (remote request shapes with and without `as_of`, ToolError per tool, local routing through the facade, and the D1 -> D2 -> retract headline on a real Lite store through LocalBackend).

## Unreleased - RECALL-CONFLICT-FLAG-1 continuation

- Preserve conflict evidence across output modes and forward strict local, remote and hosted reads.


# Changelog

## Unreleased

- fix (BUG-LITE-DOCTOR-MISCOUNTS-WAITING-VECTORS-1): the transcript search tools can again tell you that your embedding settings do not match the transcript index when the index file has not been written yet (newer versions of the core library write it some time after the first save). Before, that check was silently skipped. It only reads the store. Tests: `tests/test_transcript_tools.py`.
- DHRUV-MCP-SUPERSESSION-LABEL-1: Search and recall text, including hosted results, now labels surfaced successors with `[replaces <first 8 of id>]` from top-level or metadata supersession markers.
- SM-RECALL-PROFILES-1 fix round 1: Rebase reader presets and their learned-tools dependency onto current 2.0. Preserve stdio workspace discovery and the memory_recall default of 10. Pin the combined FREE/PRO/PRO+ tool counts at 37/77/108.

- SM-RECALL-PROFILES-1 (G8): add brief, resume, review and pane recall-pack presets with ordered sections and default token budgets, explicit budget overrides, and existing loss diagnostics. Expand reader presets through the existing sections/caps wire shape for local, remote and hosted tools without requiring core in remote installs.


- SM-LEARNED-TOOLS-1 (G7, 2026-11-04; pairs with core, common, service, client, sdk-js and docs on `wk/SM-LEARNED-TOOLS-1`): **new tools `memory_learn(content, category?, incident_link?, learned_scope?)` and `memory_constrain(content, domain?, source?, expires_at?)` record a lesson and a hard limit, in local mode and on the hosted server.** Both are FREE tier like the decision tools and are on the hosted allowlist (hosted now advertises 28 tools; `memory_save`, `memory_update` and `memory_delete` were already hosted writes). `memory_recall_pack` accepts the two new opt-in sections `learned` and `constraints` (an expired constraint is left out). `LocalBackend.add_learning` / `add_constraint` run on `self._mem` (the real SmartMemory, never the wrapper); `RemoteBackend` posts to `POST /memory/learned` and `POST /memory/constraints`. Both backends take explicit fields only, so a root `scope` or `workspace_id` is a TypeError and never reaches a node. Tests: `tests/test_learned_tools.py` (real Lite store + remote body rows), hosted allowlist, annotation, tier and route-contract rows. Needs the service routes and core `learned_scope` from the same unit.
- MCP-CODE-DEAD-CODE-BACKEND-DISPATCH-1 (2026-11-06, Urgency: hygiene): `code_dead_code` now dispatches through `backend.code_dead_code` for local, remote and hosted backends. Remote request parameters and error text are preserved. An unsupported backend logs one WARNING and reports that dead-code analysis is unavailable. Conformance tests assert the backend method is reached and sends exactly one request.
- CORE-2.0-CODEINDEX-LINK-CONTAIN-1 (2026-11-06): confine the standalone Python indexer to the selected checkout,
  validate regular files at collection and read time, and bound source reads to 2 MiB. Escaping file or directory
  links, special files and oversized sources produce path-naming warnings and caller-visible errors. An incomplete
  checkout is refused before upload, retaining the prior index. In-root file links remain supported.

- MCP-2.0-STDIO-LIST-WORKSPACES-TWIN-1: restore read-only stdio `list_workspaces` in every tier, with the current workspace marked, actionable lookup failures and the same Lite refusal as main. Keep 2.0 workspace headers unchanged. Stdio FREE/PRO/PRO+ counts are 35/75/106.
- MCP-2.0-RECALL-TOPK-1 (2026-11-06; port of main c69ee3e, the missed hunk): stdio `memory_recall` defaults `top_k` to 10 (was 5), matching 1.x and the hosted tool. Test: `tests/test_get_working_context_standalone.py::test_memory_recall_default_top_k_is_10`.

- SM-POLICY-COMPILER-1 (G9): the existing memory_get_violation_patterns tool returns validated detection records and logs named coverage loss. Refuse hosted filesystem access and nonliteral rule prefixes.

- SM-RECALL-PROFILES-1 (G8): add brief, resume, review and pane recall-pack presets with ordered sections and default token budgets, explicit budget overrides, and existing loss diagnostics. Expand reader presets through the existing sections/caps wire shape for local, remote and hosted tools without requiring core in remote installs.

- MCP-2.0-READINESS-FU-1: preserve scheduled supersede receipts in local, remote and hosted modes, restore the published memory_ask tool through authenticated workspace routing, retain the full recall budget and content, and raise WriteOutcomeUnknown without retrying a lost add response. Hosted tool count is 35.

- DRIFT-V3-DHRUV-BOUNDARIES-1: use separate sentences for the customer-facing supersede effective-date guidance.

- DRIFT-V3-DHRUV-BOUNDARIES-1: port `memory_supersede` to local, remote and hosted tools with compensated `valid_from` forwarding. Explain dated replacement through `memory_save`, preserve `valid_at` resolution labels, and expose existing scoped search selectors on the hosted override. Reuse scoped-validity ISO datetime validation. PRO tools increase from 72 to 73, PRO_PLUS from 103 to 104, hosted from 27 to 28 (34 on 2.0 with SM-SCOPED-VALIDITY-1's six decision tools). After the 2.0 merge the hosted `memory_search` override declares `valid_at` and `business_scope` once, in the 2.0 position.
- SM-SCOPED-VALIDITY-1 fix R1 (2026-11-06): default local decision get/list use the admitted core facade, including sponsor selection when both qualifiers are omitted. The production hosted builder now advertises the six scoped decision tools and forwards `business_scope` and `valid_at` on search. Hosted identity, speculative-result exclusion and stdio tier registration remain pinned by tests.


- SM-SCOPED-VALIDITY-1 U12: add exact-site `business_scope` and business-time `valid_at` to memory search and decision reads in local, remote and hosted MCP modes. Forward `scope_go_lives` on decision creation and replacement, and `valid_from` on legacy replacement. Preserve independent transaction history, sponsor fallback, selected identity and resolution diagnostics. Validate shared wire inputs before backend resolution, refuse qualifiers on unsupported reads, surface typed schedule/history errors, and describe site-only replacements as scheduled amendments. Golden tests use registered tools with real Lite storage and an authenticated local service.

- MCP-2.0-HOSTED-LIST-WORKSPACES-TWIN-1: restore hosted `list_workspaces` and validate workspace switches against the caller-authenticated workspace listing, including independent shared workspaces.
- SM-PATTERN-CRUD-1 tier-pin fix round (2026-11-05; test pins only): the remote PRO and PRO_PLUS listing pins in `tests/test_tier_registration.py` are 72 and 103 on the stacked ASOF + EVIDENCE + PATTERN branch. The set difference from the EVIDENCE base is exactly `pattern_create`, `pattern_update`, `pattern_retire`, `pattern_seed`, registered in `pattern_tools.register` inside the PRO block (`server.py`), so PRO and PRO_PLUS only; FREE stays 33.
- OPS-SERVICE-PREPUSH-PER-LINE-TARGET-1 (mcp twin; tooling, 2026-11-04; s2-coord mixed push `main`+`2.0`) [review tier: small bounded tooling, batched post-land]: **the cross-repo pre-push hook checks each pushed line against its own target branch.** `main()` used to check every pushed sha against every target branch (a cross product), so a mixed `git push origin <sha>:refs/heads/main <sha2>:refs/heads/2.0` blocked the main sha on 39 symbols that exist only on the sibling's main. New `push_targets()` keeps the line-to-branch pairing and `main()` validates each branch with only its own shas; `target_branches()` stays as a thin wrapper. Fallbacks unchanged (no stdin, non-branch target, unresolvable sha). Two new mixed-push rows.

- OPS-SERVICE-PREPUSH-PUSHED-SHA-1 (tooling, 2026-11-04; s2-coord push_round round 10) [review tier: small bounded tooling, batched post-land]: **the cross-repo pre-push hook checks the commit being pushed, not HEAD, and finds the sibling repos from a linked worktree.** It diffs `<base>..<pushed local sha>` for every stdin line (union, deletes skipped), reads each file's imports at that sha (`git show`, not the working tree), and resolves `../smart-memory-common` and `../smart-memory-core` against the main checkout (`git rev-parse --git-common-dir`). No stdin, or a sha this repo cannot resolve, falls back to HEAD with a WARNING; a missing sibling names the full path tried. Fixes the false block on 39 common symbols when push_round pushed e35ffec2 from the shared checkout on main. mcp twin of the service change.
- SM-EVIDENCE-TYPE-1 (2026-11-04; pairs with core, common and service on `wk/SM-EVIDENCE-TYPE-1`; contract smart-memory-docs `docs/features/SM-EVIDENCE-TYPE-1/evidence-contract.json`): **two new FREE tools for checked Compose receipts.** `evidence_record(record)` stores one Compose `ev:` record as an `evidence` memory (idempotent on its id); `decision_link_evidence(decision_id, evidence_id)` links one (node id or `ev:` ref) to a live decision with no confidence change. LocalBackend calls the core facade on `_mem` (`add_evidence`, `link_decision_evidence`, `get_evidence`); RemoteBackend calls `POST /memory/evidence` and `POST /memory/decisions/{id}/evidence` (decision id through `path_id`). A store refusal (missing decision or evidence, wrong type, ended decision, malformed record) is `EvidenceRefused` in both modes and renders as `Evidence not linked: <cause>` / `Evidence not recorded: <cause>`; any other API error raises. `decision_provenance` lists each evidence receipt (ref, kind, check time). `evidence` reserved under `/memory/` in `path_guard`; route fixture gains the three service routes. Tier counts: FREE 33, PRO 68, PRO_PLUS 99. Tests: new `tests/test_evidence_tools.py` (real Lite store, remote request shapes), parity, free-tier, tier, path-id rows.
- SM-EVIDENCE-TYPE-1 (2026-11-04; pairs with core, common and service on `wk/SM-EVIDENCE-TYPE-1`; contract smart-memory-docs `docs/features/SM-EVIDENCE-TYPE-1/evidence-contract.json`): **two new FREE tools for checked Compose receipts.** `evidence_record(record)` stores one Compose `ev:` record as an `evidence` memory (idempotent on its id); `decision_link_evidence(decision_id, evidence_id)` links one (node id or `ev:` ref) to a live decision with no confidence change. LocalBackend calls the core facade on `_mem` (`add_evidence`, `link_decision_evidence`, `get_evidence`); RemoteBackend calls `POST /memory/evidence` and `POST /memory/decisions/{id}/evidence` (decision id through `path_id`). A store refusal (missing decision or evidence, wrong type, ended decision, malformed record) is `EvidenceRefused` in both modes and renders as `Evidence not linked: <cause>` / `Evidence not recorded: <cause>`; any other API error raises. `decision_provenance` lists each evidence receipt (ref, kind, check time). `evidence` reserved under `/memory/` in `path_guard`; route fixture gains the three service routes. Tier counts: FREE 33, PRO 68, PRO_PLUS 99. Tests: new `tests/test_evidence_tools.py` (real Lite store, remote request shapes), parity, free-tier, tier, path-id rows. Fix round (2026-11-05): the full `-n 4` run no longer fails ~136 tests with `HostedAuthError: no identity bound to this call`; `tests/test_hosted_session_record.py` built hosted servers through `test_hosted_tools_allowlist._Harness` without that file's autouse restore, so the process-wide hosted flag stayed on for the rest of the xdist worker (pre-existing, exposed when the two new test files reshuffled worker scheduling). `tests/conftest.py` now turns the flag off after every test and logs a WARNING naming the test that left it on; the stdio PRO+ listing pin in `tests/test_switch_workspace.py` is 99 (the two new tools).

- SM-LOCAL-TOOLS-1 (2026-11-04, owner D-0089, user-visible; needs core SM-LOCAL-TOOLS-1): **the fourteen tools MCP-LOCAL-BROKEN-TOOLS-1 hid in local mode work there again**, and `LOCAL_BROKEN_TOOLS` is `{}` (the hide mechanism stays for the next one). Pattern, plan, anchor and failure-journal tools (`pattern_list`, `pattern_query`, `memory_plan_active`, `memory_plan_create`, `memory_anchor_list`, `memory_anchor_check_drift`, `memory_log_failure` and their siblings) handed the MCP wrapper to core managers that need the real SmartMemory; new `LocalBackend.pattern_*`, `plan_*`, `anchor_*`, `log_failure`, `check_failure` build each manager on `self._mem` (the MCP-REMOTE-DECISIONS-1 seam), so a failure entry is stored as a MemoryItem, never re-wrapped as text. `RemoteBackend` keeps the three reads that reached the service (`pattern_get`, `plan_get`, `check_failure`) and refuses the rest by name ("Not available in remote mode. Use local backend.", as its writes already answered); a remote client for the service's pattern/plan/anchor/failure routes is a follow-up. Zettel tools use core's `ZettelMemory.for_memory(mem)` (they called a constructor that does not exist). `memory_search_advanced` runs through the facade's `similarity_graph_traversal` (it built the traversal outside the facade, so the vector store fell to the process-default FalkorDB backend and raised CORE-GRAPHCONFIG-1). `memory_policy_bundle` compiles for Lite's one workspace (`workspace_id="default"`, honoured by core only on an unscoped Lite store). `dev_load_context` treats a None rationale or title as empty. Tests: new `tests/test_local_tools_contract.py` (one test per tool through FastMCP on a real Lite store, plus mechanism tests that each manager gets `_mem`); `tests/test_local_broken_tools.py` flipped to the empty table and `tests/test_policy_bundle_tool.py` pins the `workspace_id="default"` call (assertions listed in the unit report).

- WEB-2.0-NDA-DOWNSTREAM-TESTS-1 (2026-11-04, owner D-0093, test fixture + path guard): **the service route table is regenerated against service 2.0 `c357367283cc`**, which drops the three removed `/memory/beta/nda/*` routes and adds nine routes the older snapshot (`bf6be16117f3`) missed: `/auth/impersonate/{end,exchange}`, `/memory/routing/session` (GET/PUT/DELETE), and four superadmin offboard-conflict / pending-clerk-delete routes. `routing` joins the `/memory/` reserved segments in `path_guard.py`, so an item id of `routing` is refused instead of reaching `/memory/routing/session` (fail-closed, found by `test_reserved_lists_cover_every_static_sibling_in_the_service`). Tests: `tests/test_path_id_encoding.py` 67 passed.
- SM-PATTERN-CRUD-1 (2026-11-04, OWNER D-0089, user-visible; stacked on SM-LOCAL-TOOLS-1, needs core and service SM-PATTERN-CRUD-1): **agents can write the adherence pattern catalog.** **KILLED (2026-11-04):** the "read-only over MCP, writes through REST" design (`tools/pattern_tools.py` docstring). New tools `pattern_create`, `pattern_update` (only title, content, severity, scope, examples, rationale; `version` goes up), `pattern_retire` (destructive annotation; a soft retract that keeps the node and its reason) and `pattern_seed(dir)` (one pattern per rule linked from `<dir>/MEMORY.md`, titles already in the catalog skipped). Provenance: `source` and `updated_by` are `mcp:<agent id>` or `mcp:local` in local mode, `mcp:remote` plus the server's `@rest:<user>` in remote mode. Remote mode now calls `/memory/patterns` for all seven tools (reads included, ids through `path_guard.path_id`) and never imports core; `pattern_seed` reads the MEMORY.md and only the in-dir linked `.md` files in this process (new `backends/pattern_seed_reader.py`, the same link rules and caps as core's `read_memory_dir`: no absolute link, no `..`, no symlink out, each refusal a WARNING naming the link) and POSTs text to `/memory/patterns/seed`, never a path. `pattern_update` takes `pattern_id` positional-only in every backend, so a `pattern_id` field is the protected-field error. None of the pattern tools is on the hosted allowlist (README). Tests: new `tests/test_pattern_write_tools.py`; `tests/test_local_broken_tools.py`, `tests/test_local_tools_contract.py` and `tests/test_hosted_tools_allowlist.py` updated where they pinned the remote pattern stubs.
- SM-PATTERN-CRUD-1 fix1 (2026-11-05; sec review F1 MEDIUM): `pattern_seed` refuses a MEMORY.md that is itself a symlink out of `dir` (local and remote; remote sends nothing) and returns `Refused: ... (outside_dir)`; the remote reader reads the index and linked files open-then-verify, so a symlink swapped after the check is refused; local seed stamps `updated_by = mcp:<agent>` like `pattern_create`.
- SM-PATTERN-CRUD-1 (2026-11-04, OWNER D-0089, user-visible; stacked on SM-LOCAL-TOOLS-1, needs core and service SM-PATTERN-CRUD-1): **agents can write the adherence pattern catalog.** **KILLED (2026-11-04):** the "read-only over MCP, writes through REST" design (`tools/pattern_tools.py` docstring). New tools `pattern_create`, `pattern_update` (only title, content, severity, scope, examples, rationale; `version` goes up), `pattern_retire` (destructive annotation; a soft retract that keeps the node and its reason) and `pattern_seed(dir)` (one pattern per rule linked from `<dir>/MEMORY.md`, titles already in the catalog skipped). Provenance: `source` and `updated_by` are `mcp:<agent id>` or `mcp:local` in local mode, `mcp:remote` plus the server's `@rest:<user>` in remote mode. Remote mode now calls `/memory/patterns` for all seven tools (reads included, ids through `path_guard.path_id`) and never imports core; `pattern_seed` reads the MEMORY.md and only the in-dir linked `.md` files in this process (new `backends/pattern_seed_reader.py`, the same link rules and caps as core's `read_memory_dir`: no absolute link, no `..`, no symlink out, each refusal a WARNING naming the link) and POSTs text to `/memory/patterns/seed`, never a path. `pattern_update` takes `pattern_id` positional-only in every backend, so a `pattern_id` field is the protected-field error. `path_guard.RESERVED_SEGMENTS` gains `/memory/patterns/` (`seed`), so a pattern id `seed` never reaches the seed route; `tests/test_path_id_encoding.py` gains the three pattern rows and `tests/fixtures/service_route_table.json` the `POST /memory/patterns/seed` row. None of the pattern tools is on the hosted allowlist (README). Tests: new `tests/test_pattern_write_tools.py`; `tests/test_local_broken_tools.py`, `tests/test_local_tools_contract.py` and `tests/test_hosted_tools_allowlist.py` updated where they pinned the remote pattern stubs.

- SM-LOCAL-TOOLS-1 (2026-11-04, owner D-0089, user-visible; needs core SM-LOCAL-TOOLS-1): **the fourteen tools MCP-LOCAL-BROKEN-TOOLS-1 hid in local mode work there again**, and `LOCAL_BROKEN_TOOLS` is `{}` (the hide mechanism stays for the next one). Pattern, plan, anchor and failure-journal tools (`pattern_list`, `pattern_query`, `memory_plan_active`, `memory_plan_create`, `memory_anchor_list`, `memory_anchor_check_drift`, `memory_log_failure` and their siblings) handed the MCP wrapper to core managers that need the real SmartMemory; new `LocalBackend.pattern_*`, `plan_*`, `anchor_*`, `log_failure`, `check_failure` build each manager on `self._mem` (the MCP-REMOTE-DECISIONS-1 seam), so a failure entry is stored as a MemoryItem, never re-wrapped as text. `RemoteBackend` keeps the three reads that reached the service (`pattern_get`, `plan_get`, `check_failure`) and refuses the rest by name ("Not available in remote mode. Use local backend.", as its writes already answered); a remote client for the service's pattern/plan/anchor/failure routes is a follow-up. Zettel tools use core's `ZettelMemory.for_memory(mem)` (they called a constructor that does not exist). `memory_search_advanced` runs through the facade's `similarity_graph_traversal` (it built the traversal outside the facade, so the vector store fell to the process-default FalkorDB backend and raised CORE-GRAPHCONFIG-1). `memory_policy_bundle` compiles for Lite's one workspace (`workspace_id="default"`, honoured by core only on an unscoped Lite store). `dev_load_context` treats a None rationale or title as empty. Tests: new `tests/test_local_tools_contract.py` (one test per tool through FastMCP on a real Lite store, plus mechanism tests that each manager gets `_mem`); `tests/test_local_broken_tools.py` flipped to the empty table (assertions listed in the unit report).

- SM-LEARNED-TOOLS-1 (G7, 2026-11-04; pairs with core, common, service, client, sdk-js and docs on `wk/SM-LEARNED-TOOLS-1`): **new tools `memory_learn(content, category?, incident_link?, learned_scope?)` and `memory_constrain(content, domain?, source?, expires_at?)` record a lesson and a hard limit, in local mode and on the hosted server.** Both are FREE tier like the decision tools and are on the hosted allowlist (hosted now advertises 28 tools; `memory_save`, `memory_update` and `memory_delete` were already hosted writes). `memory_recall_pack` accepts the two new opt-in sections `learned` and `constraints` (an expired constraint is left out). `LocalBackend.add_learning` / `add_constraint` run on `self._mem` (the real SmartMemory, never the wrapper); `RemoteBackend` posts to `POST /memory/learned` and `POST /memory/constraints`. Both backends take explicit fields only, so a root `scope` or `workspace_id` is a TypeError and never reaches a node. Tests: `tests/test_learned_tools.py` (real Lite store + remote body rows), hosted allowlist, annotation, tier and route-contract rows. Needs the service routes and core `learned_scope` from the same unit.
- FWD-MERGE-4 mcp (2026-11-04, owner D-0066; security-adjacent: hosted workspace routing): **main (frozen 2026-10-30) is merged into 2.0 whole**, 28 main-only commits since the 10-10 merge base. Kept as 2.0 has them (twins already on this line): the pre-push hook fixes, CI manual-only, the decision tools in FREE, the path-id guard and its route table (2.0 service snapshot), and the hosted saved workspace pick (SM20-WS-ROUTING-PARITY-1, owner shape B, over main's WS-ROUTING-4). New on 2.0: `switch_workspace` with `switch_team` as its deprecated alias (MCP-SWITCH-WORKSPACE-1 and its 7 follow-ups; tool counts FREE 31, PRO 66, PRO+ 97, hosted 26, measured), the REST-first default (MCP-PERF-1), the hosted first-run CLI hint and sign-in guidance on auth refusals (MCP-FIRST-RUN-HINT-1), the shared-DB test guard, the remote-only registry entry, and the routing instructions (MCP-CAPTURE-ROUTING-1, ported to `memory_save`: 2.0 has no `memory_ingest`/`memory_add`, so the instructions, `decision_create`'s docstring and `tests/test_capture_routing.py` name `memory_save`, and the `add_runs_extraction` flag that only fed the retired `memory_add` warning is gone). The hosted middleware keeps 2.0's fail-closed read of the saved pick and now exempts both `switch_workspace` and `switch_team` from it. **Not carried:** WS-ROUTING-5's header rule (`fcf61ad`), reverted on the merge input `e1115f4`, because owner shape B keeps it off 2.0 until a post-release port and 2.0 service/common have no resolver, `X-SM-Client` handling or `/memory/routing/explain`. README's hosted switch paragraph now says the pick survives a reconnect (it said "current session only"). Post-merge fixes: `export_okf` under a live pick sends the active workspace header again (the merge had dropped it, `test_portability` caught it); the switch tests write through `memory_save` and count 97/26 tools; the sweep drops its 6 hosted header-rule rows and the export-no-pick row (WS-ROUTING-5 is not on 2.0; MCP-2.0-SWITCH-WORKSPACE-NAMING-TWIN-1 restores them from main `d54734b`); the session-record refusal and exemption rows cover both switch tools.

- SVC-OKF-IMPORT-TAR-HEADER-BOMB-1 (c) (security, availability, 2026-11-03, twin of the smart-memory-service OKF import fix): **local OKF extraction (`memory_import` / `memory_export` of a `.tar.gz`) no longer holds a whole PAX or GNU long-name header in memory: a ~130 KB archive with a 128 MiB header made the process hold 512 MiB.** `_extract_bundle` streams the gunzipped archive twice (validate, then extract) through the same decoded byte budget as the service: 1 MiB of slack, one header block plus the padded data of each regular file, and each extension header. A header over 64 KiB, more than 4 chained extension headers, more than 8 global headers or 64 MiB of extension headers in total, and any GNU sparse member are refused with `ArchiveBudgetError` (a `ValueError`) from the 512-byte header. There is no cap on regular-file data (a local bundle may be any size). Members are validated as they stream, so the first unsupported member stops the read, and the member list is no longer kept. A corrupt or truncated gzip is a `tarfile.ReadError`. Tests: `tests/test_portability_tar_budget.py` (new; includes the parity row pinning the service values).

- MCP-2.0-LOGIN-KEY-PERSIST-1 (2026-11-03, security): **a failed `login` never replaces your stored API key.** `RemoteBackend.login` now returns a typed `LoginResult(ok, message)` (`ok` only after `/auth/me` answered 2xx) and the `login` tool stores the key only on `ok`. Before, the tool looked for "error" in the reply text, so a 401 whose body had no such word (and any non-2xx or network failure) overwrote the working key. `store_api_key`'s POSIX fallback now creates a temp file with `os.open(..., 0o600)` before writing and `os.replace`s it onto the key file, so the file is never wider than 0600 and a crash keeps the prior key. Tests: new `tests/test_login_key_persist.py` (5 rows).

- MCP-2.0-DECISION-TOOLS-FREE-PORT-1 (2026-10-31, user-visible): port of main `31fdb1e8` to 2.0. The 13 decision tools are registered in the FREE tier again, so a keyless local server lists and accepts them as 1.x does. Before, 2.0 `_register_tools` registered them only at `tier >= PRO`, although the entry below already described the change. Only the decision suite moved: every other PRO and PRO+ tool keeps its tier. On 2.0 FREE is 30 registered tools (was 17), PRO stays 65 and PRO+ stays 96. `memory_add` no longer exists on 2.0, so the stays-PRO row uses `memory_save_document`. Tests: `tests/test_decision_tools_free_tier.py` (new) and `tests/test_tier_registration.py` (FREE count and names).

- ci, CI-2.0-MANUAL-ONLY-SWEEP-1 (2.0 port of main GH-ACTIONS-MANUAL-1, owner policy 2026-10-29): the Actions workflow triggers on this line are `workflow_dispatch` only (no push or pull_request triggers). Workflow trigger blocks only, no job body change.

- SM20-WS-ROUTING-PARITY-1 fix r1+r2 (2026-10-31, user-visible): **a hosted call never silently runs in the wrong workspace: if your saved workspace pick cannot be read, the call is refused with a clear error instead of falling back to your default workspace, and a removed workspace no longer blocks `switch_team`.** Saved picks no longer expire (svc-api and common dropped the idle TTL, a 2.0 divergence from main Lever 3), so a 200 with `workspace_id: null` honestly means "never picked or cleared" and the call uses your default workspace (DEBUG log only, no WARNING). An unreachable svc-api, a non-200, a non-JSON body or a body that is not an object is refused with `could not read your saved workspace pick (<reason>); retry, or run switch_team.`, and no backend call is made. `switch_team` is the one exemption (`SWITCH_TOOL`): it skips the read, lists your workspaces with the bearer only (so a pick for a workspace you were removed from cannot 403 the listing), and saves the new pick. Writes still go through the server's membership check, unchanged.

- SM20-WS-ROUTING-PARITY-1 (2026-10-31, user-visible, shape B step 3 of 3): **a hosted `switch_team` / workspace switch now survives a reconnect and a restart of the hosted server.** The pick used to live in a per-process dict (`_session_teams`) in `hosted/middleware.py`, so a deploy sent the next write to the token's default workspace. Now `switch_team` saves it with `PUT /memory/routing/session {workspace_id, client_key}` (svc-api re-checks membership: a 403 or 409 is surfaced and nothing is stored) and every tool call reads it back with `GET /memory/routing/session?client_key=...` (bearer only) before the backend is built, then sends the pick as `X-Workspace-Id` as before. The client key is `mcp:<clientInfo.name>` (fallback `mcp:hosted`), so every session of the same person in the same MCP client shares the pick. A failed read (service down, 5xx, 404) logs a WARNING and uses the token's default workspace, never another one. `_session_teams` is removed. Deploy svc-api (with the routing routes) first. Tests: new `tests/test_hosted_session_record.py` (switch, restart with a new instance and session id, non-member refusal, read 503/404, bearer-only read, no dict left), `_hosted_fixtures.RoutingSessionStore`; `test_hosted_identity.py` and `test_hosted_tools_allowlist.py` run against that store (the per-session isolation test now asserts sharing across sessions of one caller and client).

- CORE-2.0-VISIBILITY-GATE-ALWAYS-ON-1 (tenancy, 2026-10-31, owner decision): the read visibility gate is always on. `LocalBackend.list_memories` always pages on core's frozen walk (the legacy `search("*")` window arm is deleted), `transcript_tools` no longer reads `sm2_search_visibility_gate` to decide the fetch-bound note, and `memory_tools._gate_on()` is replaced by `_core_marks()` (core importable). OFF-arm rows in `tests/test_gated_output_local_clients.py` and `tests/test_read_status_normalizers.py` are deleted (arm retired by owner decision). Needs the core `wk/CORE-2.0-VISIBILITY-GATE-ALWAYS-ON-1` change.
- MCP-2.0-PATH-ID-GUARD-PORT-1 (2026-10-31, security, Urgency: security): port of main's MCP-HOSTED-DECISION-TOOLS-1 fix rounds 1-2 (`60d023a`, `7d1dbee`) to 2.0. Every id a tool argument places in a request path (15 sites: `RemoteBackend` get/explain/update/delete and the nine decision methods, `agent_set_recall_profile`, `agent_get_recall_profile`) now passes through `path_id(value, under=<prefix>)` in `backends/path_guard.py`, which refuses (`ValueError`, no request sent) an id containing `/` or `\`, an empty id, `.`, `..`, control characters or a static route name at that position, and percent-encodes everything else as one segment. Before, `memory_delete("clear-all")` sent `DELETE /memory/clear-all` (wipes every memory the caller authored) and `teams/<id>` reached `DELETE /memory/teams/{team_id}`. `RESERVED_SEGMENTS` and `tests/fixtures/service_route_table.json` come from smart-memory-service origin/2.0 `bf6be16117f3` (`gen_route_table.py` in the unit folder). The test no longer auto-discovers a sibling service checkout (it may sit on another branch): the fixture is the table unless `SMARTMEMORY_SERVICE_CHECKOUT` names one. Tests: one row per request site, one row per tool with an id argument, every reserved segment at every site.
- MCP-LITE-BIND-BILLING-MODE-1 (2026-10-29, Urgency: user-visible): `main()` on the non-hosted (Lite) path now calls core `smartmemory.billing.mode.bind_local_mode_for_lite()` after the hosted return, so a keyless local server resolves `billing.mode=local` (an explicit `SMARTMEMORY_BILLING_MODE` is kept) instead of the `enforce` default that fails closed once BILL-6 meters LLM calls. The hosted branch is unchanged and stays `enforce`. Minimum core for the bind: core 2.0 (has `smartmemory.billing.mode`); an older core logs one WARNING ("core without smartmemory.billing; billing mode not bound for Lite") and the server starts without the bind. Test: `tests/test_lite_bind_billing_mode.py`, one table covering both core arms and the hosted arm.
- WRAPPER-2.0-RECEIPT-COLLAPSE-1 (2026-10-26, Urgency: user-visible): fix(save): `memory_save` on Lite now answers the real core save receipt (`receipt`, `summary`, and `status` from the receipt) for a text save. `LocalBackend.ingest_with_receipt` reads the wrapper's new receipt doorway `storage.ingest_with_receipt` instead of `storage.ingest`, whose legacy return reads a receipt as its id; a wrapper without the doorway answers the legacy arm with one WARNING. `LocalBackend.ingest` is unchanged. `memory_type="pending"` is stored as is and still has no receipt on Lite; the tool description now says `receipt` and `summary` are None then, never made up. Test: `tests/integration/test_receipt_doorway_lite.py`, one 4-row table on a real Lite store over the wrapper and the tool, with its save-then-read census dispositions (`local_inline`).
- REL-CALLERS-ORIGIN-TAGS-1 (2026-10-26): `LocalBackend.add` and `LocalBackend.ingest` (the `memory_save` paths) default the write origin to `mcp:memory_save` (was `mcp:memory_add` / `mcp:memory_ingest`). Core registers `mcp:memory_save*` at tier 2 first; the legacy tags stay registered for items already stored. A caller-supplied origin still wins. `tests/test_dist_lite_quiet_local_origin.py` updated.
- MCP-CODE-DEPS-REMOTE-CONFORMANCE-1 (2026-10-26, Urgency: user-visible): `RemoteBackend` (and so `HostedRemoteBackend`) now implements `code_dependencies`, delegating to `GET /memory/code/dependencies` with `entity_name`, `direction` and the `repo`, `file_path`, `item_id` selectors sent only when set, so `test_backend_conformance[RemoteBackend|HostedRemoteBackend]` is green again (it failed on `code_tools.py:549` since CODE-INDEXER-HARDEN-1 U5 added the tool call with only a local method). The `code_dependencies` tool now has one dispatch (`backend.code_dependencies`) instead of a duplicate inline REST arm, so the request the hosted tool sends is unchanged. A backend with no dependency analysis now logs one WARNING before returning "Dependency analysis is unavailable on this backend.". Tests: new `tests/test_remote_code_dependencies.py` (7 rows: 6 request rows across both remote classes, each through the tool and the direct method, and the unsupported-backend arm).
- DEPS-LATEST-2.0-1-py (2026-10-22): no exact pins and no lock or Dockerfile in this repo; `fastmcp>=4.0,<5` already admits the latest 4.1.3 (the `<5` major cap is deliberate) and `httpx>=0.27` admits 0.28.1, so nothing was bumped. Verified `tests/` on fastmcp 4.1.3 / starlette 1.9.0 against fastmcp 4.0.0 / starlette 0.52.1: the same 30 failures and 16 errors on both (spaCy model, `memory_service` and `smartmemory_app` not installed in the test venv), none new.

- OPS-PREPUSH-BASE-FROM-MERGEBASE-1 (user-visible, tooling, 2026-10-30): **the cross-repo pre-push hook no longer refuses a new `wk/*` branch cut from `2.0` for imports that already exist on 2.0.** The hook picked the comparison branch from the push target, so any target other than `2.0`/`main` fell back to `origin/main`. A target that is neither now resolves its base from the pushed commit: whichever of `origin/2.0` / `origin/main` is the nearest merge base (fewest commits the pushed commit carries beyond it, tie to `main`), compared against the same-named branch of each sibling (one WARNING fallback as before). Tags and an unreadable sha keep the old behaviour. Kill switch `PREPUSH_BASE_FROM_MERGEBASE=0`; `PREPUSH_TARGET_BRANCH=0` still works. Test: one new 10-row table in `test_pre_push_hook_target_branch.py`.

- OPS-PREPUSH-HOOK-WORKTREE-GITDIR-1 (user-visible, tooling, 2026-10-28): the cross-repo `scripts/hooks/pre-push` no longer falsely blocks a push from a linked git worktree. Git exports an absolute `GIT_DIR` into hooks, which sent every `git -C <sibling>` call at this repo, so every symbol was reported missing from the sibling. All git calls in the hook go through one `run()` that drops `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_COMMON_DIR` and the other repo-locating variables (the service copy already had this from an earlier fix; the MCP copy gains it here). The BLOCKED text no longer offers `git push --no-verify`: it says to verify the symbol is really missing from the sibling ref, and if it is there to report it to your lane lead and not bypass. Test: `tests/test_pre_push_hook_worktree_rows.py` (one ROWS table: worktree and main checkout, symbol present and absent, remedy text; red at base: 3 of 4 rows).

- MCP-SWITCH-WORKSPACE-NAMING-SWEEP-1 items 5 and 8 (security-adjacent, 2026-10-28): **a `switch_workspace` made while a successful `memory_migrate('local')` is exporting is no longer dropped without a word.** The migrate parks the workspace the export read from (that is where the data came from, so `memory_migrate('remote')` returns it there), but before this the switch's own reply said "Switched to workspace: Alpha (ws-a)" and the migrate reply never mentioned ws-a again. Now the reply adds `Your switch to ws-a during the export was not kept: the migrated memories came from ws-b. After memory_migrate('remote'), run switch_workspace('ws-a') to use it.` and one WARNING names both workspaces (also when there was no pick before the export). The failure paths were already covered by MCP-SWITCH-REVERT-LIVE-WS-1 and MCP-SWITCH-INFLIGHT-REBUILD-1. Item 5 (hosted Team-vs-workspace conflation) was fixed by WS-ROUTING-5 (`GET /memory/workspaces`, not `/memory/teams`), but no test served a Team that is not a workspace, so a regression would have passed. Tests: new `tests/test_switch_workspace_sweep.py`, one 12-row table: hosted and stdio switch by workspace id and name, a Team id or Team name refused, a non-member refused, the hosted listing shows workspaces only (fakes serve `/memory/teams` with a Team that is no workspace, and omit a shared workspace from it), and four migrate rows (switch then round trip keeps the switch, mid-export switch named on a move to local with and without a prior pick, round trip after it returns the data to its source). Mutants killed: re-reading Teams on hosted (5 rows) or stdio (11), dropping the parked-workspace restore (2), dropping the new notice (3).
- MCP-SWITCH-WORKSPACE-NAMING-SWEEP-1 fix round 1 (review M1, L1-L3, 2026-10-28): **`memory_migrate('local')` now pins its export to the workspace it parks.** `RemoteBackend.export_okf(archive_path, workspace_id=...)` sends `X-Workspace-Id` for that id, or no header when none was picked, so a `switch_workspace` that commits between the pick capture and the export's header build can no longer make the export read another workspace (the park, the notice and a later `memory_migrate('remote')` always agree on the source). The mid-export WARNING no longer logs workspace ids, the header-less notice says "the workspace the service routed the export to", and the stale live test `tests/integration/test_hosted_team_workspace_live.py` is rewritten against the workspace listing (it imported the removed `_list_team_ids`). New sweep row `migrate-switch-before-export-headers-then-local`.

- MCP-REGISTRY-REMOTE-ONLY-1 (user-visible, 2026-10-27; owner install paths locked 2026-10-22): **the official MCP registry entry (`server.json`) is remote-only.** It now lists one `remotes` entry (`streamable-http`, `https://mcp.smartmemory.ai/mcp`) and no `packages` block, so the registry points everyone at the hosted server instead of a pypi/stdio install. Version corrected from the stale 1.4.96 to 1.5.23 (`pyproject.toml`). README Quick start now leads with the hosted URL (`claude mcp add --transport http ...`), then the pip/local install. No other listing files exist in this repo. Publishing the entry to the registry is owner-only and not done here.

- WS-ROUTING-5 (security-tagged, user-visible, 2026-10-27; WS-ROUTING-1 header rule; folds in WS-ROUTING-4-FU-MCP-SESSION-REFRESH-1): **the MCP sends `X-Workspace-Id` only for a workspace you picked, and a hosted `switch_workspace` no longer lapses after 24 h of use.** Before, stdio copied the `/auth/me` default into the header and hosted echoed the session's workspace as the header, so every write was routed `call`, the server never refreshed the session pick, and 24 h after a switch writes went silently to the default workspace. Now: `X-SM-Client` (`mcp:<clientInfo.name>`, else `mcp:stdio`) is always sent; `X-Workspace-Id` only for a tool `workspace_id` argument (new, optional, on `memory_add` and `memory_ingest`; Lite refuses it), `SMARTMEMORY_WORKSPACE_ID` / `SMARTMEMORY_TEAM_ID` / the saved config team, a `login` team, or `switch_workspace` on stdio. Hosted holds no pick at all (the container env can never become one): svc-api applies the switch from the session lever and refreshes it on each write. The `/auth/me` default is display only (`default_team_id`; `active_workspace_id` displays the pick else the default, new `selected_workspace_id` is the pick). The MCP never turns the default, an explain answer or a cached value into a header: a header-less call the service cannot route (400 `missing_team_context`) is never retried and comes back as a tool error that says how to pick (`switch_workspace`, `list_workspaces`, or the `workspace_id` argument). The flag-off floor to the account default is the service's job (WS-ROUTING-5-PRE-1, which also makes the `user_only` write routes such as `/memory/add` resolve the session pick); this unit lands after it. There is no client-side floor stand-in (removed in fix round 1 after the security review found it wrote to the default when explain was unreadable or after a later server-side pick). Every write tool's result ends with `Workspace: <name> (<id>), routed by <lever>.`; `whoami` prints `Workspace:` and `Routed by:` with how to change it. Hosted `switch_workspace` and the new `list_workspaces` tool (stdio and hosted) read `GET /memory/workspaces`, not the caller's Teams (MCP-TOOL-SURFACE-1 section 2), and a hosted listing failure no longer shows the internal svc-api URL. `X-SM-Context` is not sent yet (WS-ROUTING-6). Tests: `tests/test_header_rule.py` (one row table per behavior, plus the 26 h continuous-use row, red on `11de00a`), `tests/test_no_literal_workspace_ids.py` (S3), and the resolver fake in `tests/_hosted_fixtures.py` (`RoutingSessionStore`: session TTL, refresh on write, floor flag, and `MCP_ROUTE_POLICY`, the real service policy of every route the MCP calls; its default models WS-ROUTING-5-PRE-1's target and `pre_landed=False` today's service). The review's three probes (unreadable explain, a server-side pick after a refusal, hosted explain reporting the session store unavailable) are rows in `test_header_rule.py`, red on the review's commit `b56958a`.

- WS-ROUTING-4 (user-visible, 2026-10-27; lever 3, WS-ROUTING-1 gap 6): **a hosted `switch_workspace` now survives a reconnect and a restart of the hosted server.** The switch used to live in a per-MCP-session dict (`_session_teams`) in `hosted/middleware.py`, so a new MCP session id or a new process lost it and the next write went to the account default. Now `switch_workspace`/`switch_team` save it with `PUT /memory/routing/session {workspace_id, client_key}` (svc-api re-checks membership: 403 not a member, 409 for a workspace-bound key, and nothing changes on a refusal) and every tool call reads it back with `GET /memory/routing/explain?client_key=...` (bearer only, no `X-Workspace-Id`) before the backend is built. The client key is `mcp:<clientInfo.name>` from the MCP `initialize` handshake (fallback `mcp:hosted`), so every session of the same person in the same MCP client shares the pick, and another person or another client never sees it. The read fails closed: a 5xx or transport error refuses the call with a WARNING instead of guessing the default, a 401 is Unauthorized, and a 404 (an svc-api older than WS-ROUTING-4) falls back to the default with a WARNING. Deploy svc-api first. Each hosted tool call now costs one extra svc-api round trip (no cache, so every process sees the same pick). `whoami` reports the routed workspace. Tests: new `tests/test_hosted_session_record.py` (reconnect, restart, no switch, 403, 409, explain 503/404/401, no workspace header on the read, no `_session_teams` left), `tests/test_hosted_identity.py` (the per-session isolation test now asserts same-caller-same-client sharing and other-caller isolation), and the hosted switch rows in `test_hosted_tools_allowlist.py` and `test_switch_workspace.py` run against an emulated `routing_sessions` store (`tests/_hosted_fixtures.RoutingSessionStore`).

- MCP-FIRST-RUN-HINT-1 (user-visible, 2026-10-26): **the hosted (remote) MCP server's first successful tool result in each session now carries one line, "`pip install smartmemory` for the sm CLI", and never again in that session.** It is an extra text block after the tool's own result, claimed after the tool succeeds (a first call that errors leaves it for the next), keyed by the MCP session id (no session id, no hint; the set is capped at 4096 sessions). It never mentions local mode. Auth refusals in the hosted middleware (no access token, a rejected or expired credential) now say what to do next: sign in with the client's OAuth prompt, or send a SmartMemory API key as `Authorization: Bearer <key>` created in the web app, instead of a bare `Unauthorized: ...`. All in `hosted/middleware.py`, no service-side change. Tests: `tests/test_hosted_first_run_hint.py` (8 rows: once per session, per-session, error-first, no session id, eviction bound, both auth messages, and a wire-level run over an API key and an OAuth session asserting no response text contains "local mode" or "--local").

- MCP-INSTALL-LOCAL-MODE-1 (user-visible, 2026-10-26; MCP-PERF-1 Question 1): **the "mode=local but REST" warning now says how to fix it.** MCP-PERF-1 made REST the default backend, so a Lite user whose entry lacks `SMARTMEMORY_MCP_MODE=local` gets REST and a WARNING instead of their local store. `smartmemory mcp install` (smartmemory wrapper, same unit) now writes `SMARTMEMORY_MCP_MODE=local` into the entry for a saved `mode=local` install, and the warning tells an existing user to re-run `sm mcp install <client>`. Land this with the wrapper change, before any release that carries MCP-PERF-1.

- MCP-TEST-SHARED-DB-GUARD-1 (data-continuity, 2026-10-26; MCP-PERF-1 land-report Finding 1): **the mcp test suite can no longer reach the shared FalkorDB 9010, Redis 9012 or Mongo 9013.** `test_hold_receipt.py`, `test_code_disambiguation.py` and `test_framework_semantics.py` hardcoded 9010 (the last honoured `FALKORDB_PORT` but defaulted to it), so a plain run wrote `test_*` graphs onto the dev graph. New `tests/_falkor.py` resolves `FALKORDB_*` then `GRAPH_DB_*`, defaulting to port 1 so FalkorDB rows skip; the three files use it. New `tests/conftest.py` exports the endpoint into both families (so product-built clients follow) and refuses a loopback socket connection to 9010/9012/9013 with one WARNING naming the port (`SMARTMEMORY_TEST_ALLOW_SHARED_DB=1` opts out). Test: `tests/test_shared_db_guard.py` (refuse rows, opt-in, remote host, private port, default port, no literal shared port under `tests/`, and a child pytest run of the three files that records every connect and sees none to a shared port).

- MCP-SWITCH-INFLIGHT-REBUILD-1 (data-continuity, 2026-10-25; MCP-SWITCH-FUS review M2 + L2): **a `switch_workspace` still looking up your workspaces when `memory_migrate` rebuilds the backend is now refused, not applied to the old backend.** Before, the switch took the process backend, waited on `GET /memory/workspaces`, and then wrote its workspace onto that object even though the migrate had replaced it. After a failed import the revert had already rebuilt on the previous workspace, so the next write went there while the switch's reply, arriving last, said "Switched to workspace: Alpha (ws-a). The next request uses it." The stdio switch now resolves first (`RemoteBackend.resolve_switch`) and commits under `dispatch.rebuild_lock` only while that object is still the process backend (`tools/common.commit_if_current`). Otherwise it replies `Workspace not switched: memory_migrate replaced the backend ...` and names the workspace in use. The revert reads the live workspace and rebuilds under the same lock, and its comment now says why nothing writes the old backend after the forward rebuild. L2: the forward rebuild (including a local-to-remote build carrying the parked workspace) now runs inside the revert `try`, so a build that raises reverts the config and the process mode. Tests: `tests/test_switch_workspace.py` REBUILD_ROWS gain the in-flight switch across a failed and a successful move (thread held on an Event inside the listing, no sleeps, bounded joins) and the forward-rebuild-raises row. A new bounded test races 4 switching threads against 4 migrations to check nothing deadlocks.

- MCP-WORKSPACE-ENV-PRECEDENCE-1 (user-visible, 2026-10-25; MCP-SWITCH-FUS review M1 + L1 + L3): **`SMARTMEMORY_WORKSPACE_ID` now wins over `SMARTMEMORY_TEAM_ID` on installs that have the `smartmemory` package too.** MCP-SWITCH-FALLBACK-ENV-HINT-1 changed the order only in `RemoteBackend`, but `build_backend` passed the smartmemory config's `team_id` first, and `load_config()` overlays `SMARTMEMORY_TEAM_ID` onto it, so on every `pip install smartmemory` the legacy variable still won with no warning. `build_backend` now applies the env rule before the config: `SMARTMEMORY_WORKSPACE_ID`, then `SMARTMEMORY_TEAM_ID`, then the saved config workspace, then the account default, with one WARNING when both variables differ. `switch_workspace(save_as_default=True)` and `memory_migrate` now save the config file layer only (`load_config(apply_env=False)`), so they no longer write the shell's `SMARTMEMORY_TEAM_ID` into the file as the saved default; a smartmemory without `apply_env` gets one WARNING. The save reply says when an env var will override the saved default in new sessions, and the package-absent hint no longer claims a saved config overrides both variables. Hosted `switch_workspace` now says why the listing failed (`read:teams` missing for an API-key caller, or the HTTP error), as stdio does; OAuth callers use an exchanged JWT that the service never scope-checks. Tests: the precedence table now goes through `build_backend` for both install shapes (bare mcp, real `smartmemory_app.config`), plus save-reply and hosted-refusal rows.

- MCP-SWITCH-FALLBACK-ENV-HINT-1 (user-visible, 2026-10-25; MCP-SWITCH-WORKSPACE-1 review M2): **`SMARTMEMORY_WORKSPACE_ID` now wins over the legacy `SMARTMEMORY_TEAM_ID`.** The save-default fallback told users to set `SMARTMEMORY_WORKSPACE_ID`, but `remote.py` read `SMARTMEMORY_TEAM_ID` first, so a user with the old variable set stayed on the old workspace without a warning. The new name now takes precedence, one WARNING names both when they differ, and the hint says the older name is overridden. (Only on installs without the `smartmemory` package, and the hint's last sentence was wrong: fixed by MCP-WORKSPACE-ENV-PRECEDENCE-1 above.) A test follows the hint literally against the precedence table. Users with only `SMARTMEMORY_TEAM_ID` set see no change.

- MCP-SWITCH-READ-TEAMS-REFUSAL-1 (user-visible, 2026-10-25; MCP-SWITCH-WORKSPACE-1 review M1): **`switch_workspace` now says why it cannot list your workspaces.** A key without the `read:teams` scope got `could not list your workspaces at <url>`, which read as an outage. The refusal now says the key lacks `read:teams` and to create one with Read teams enabled, and an outage names the HTTP status. The service still checks membership on every request, so no id is accepted unverified. README notes the scope. The docs page `mcp-integration.mdx` (smart-memory-docs) still needs the same sentence.

- MCP-SWITCH-REVERT-LIVE-WS-1 (security-adjacent, 2026-10-25; MCP-SWITCH-WORKSPACE-1 review-r2 M1 + L1): **a failed `memory_migrate` now reverts to the workspace the session is on at revert time.** Before, the revert carried the workspace captured before the export, so a `switch_workspace` made while the export ran was dropped and the next write went to the old workspace. The park after a successful remote-to-local move still keeps the pre-export workspace. The process-backend rebuild and the first build now hold one reentrant lock (`dispatch.rebuild_lock`), so a parallel tool call waits for the rebuild instead of building the configured default workspace in the gap.

- MCP-SWITCH-WORKSPACE-1 (owner P0, security-tagged, 2026-10-25): **`switch_workspace(workspace)` replaces `switch_team`, and the stdio server now switches live.** The tool takes a workspace id or name (id first, then a unique case-insensitive name) on stdio and hosted, and the next request sends the new `X-Workspace-Id` with no restart. Before, stdio `switch_team` on a remote backend was a stub that told the user to restart. Stdio remote resolves the name against `GET /memory/workspaces` (sent without `X-Workspace-Id`, so a stale selection cannot block switching away from it); hosted keeps its `/memory/teams` membership check. The service still enforces membership on every request. A refused switch (not a member, ambiguous name, listing failure) logs one WARNING and says which workspace is still in use. Stdio takes `save_as_default=False`: `True` writes the workspace to the CLI config. Local (Lite) mode accepts only `default`. `switch_team(team_id)` stays registered for one release as a deprecated alias (one WARNING per process, a notice in the result, never persists). `whoami` prints User, Tenant and Workspace on every backend, and `login` reports "Logged in as X, workspace: Y". No tool takes a tenant argument. Counts: stdio FREE 31, PRO 69, PRO+ 100 (was 30/68/99), hosted 28 (was 27). `list_workspaces` is deferred to WS-ROUTING-5. Tests: new `tests/test_switch_workspace.py` (backend x name/id/unknown rows, 403 after a switch, 503 on the listing, save_as_default, alias warning, whoami fields, the `/memory/workspaces` route against the service OpenAPI snapshot, a schema walk with no tenant parameter anywhere), plus the tier, hosted allowlist, annotation and route-contract counts.
- MCP-SWITCH-WORKSPACE-1 fix round 1 (security, review H1): **`memory_migrate` no longer drops a live `switch_workspace`.** Before, a failed migrate rebuilt the remote backend from the config, so the next write silently went to the configured default workspace. Now the live workspace is captured before any rebuild. Both revert paths (all items failed, import raised) carry it into the rebuilt `RemoteBackend` and say `Still on workspace: <id>.` Remote to local says the remote workspace is no longer active and logs one WARNING naming it; the next local to remote migrate in the process carries it back. Every move to remote names the workspace the import landed in. `dispatch.set_process_mode(mode, workspace_id=None)` and `build_backend(mode, team_id=None)` take the carried id. Tests: one table row per rebuild site in `tests/test_switch_workspace.py` (next write's `X-Workspace-Id` and the message text).

- MCP-PERF-1 (owner P1, 2026-10-24): **the MCP uses the REST backend by default.** `backends/dispatch.py` no longer picks `LocalBackend` because `smartmemory` is importable or because the CLI config says `mode = "local"`: the in-process store needs `SMARTMEMORY_MCP_MODE=local`. Measured before: each stdio session's first `memory_search` took 61 s and grew the process to 4.1 GB (embedding model, spaCy, reranker), and the boot warm-up alone added ~530 MB and ~10 CPU-s per session with a transcript store present. Now: `SMARTMEMORY_MCP_MODE` unset/`remote` gives `RemoteBackend` (URL from `SMARTMEMORY_API_URL`, else the CLI config's remote URL, else api.smartmemory.ai); `local` gives `LocalBackend`; any other value logs one WARNING and uses REST. At boot a background `GET <url>/health` logs one WARNING naming the URL when the service does not answer, and tool calls return the existing "API unreachable at <url>" error; there is no in-process fallback. The transcript-model warm-up runs only in local mode, and the transcript tools (local-only store) log a WARNING when they open it from a REST-mode process. `memory_migrate` now switches the process mode with the config and refuses a migration onto the backend it already runs on (before, with the new default, `migrate remote` would have copied remote onto itself). A configured install with no API key still gets an unauthenticated REST backend (tools/list works, `whoami` points at `login`); no package and no key still raises, now naming `SMARTMEMORY_MCP_MODE=local`. Tests: `tests/test_backend_dispatch.py` (rewritten: one row per mode x service state, a real loopback `/health` server, every REST row fails if the in-process store is touched), new `tests/test_rest_default_boot.py` (warm-up and probe per mode, transcript-store warning), `tests/test_portability.py` (migrate rows), `tests/test_local_backend_lazy.py` (opts into local).

- OPS-PREPUSH-HOOK-DYNAMIC-EXPORTS-1 (internal tooling, security-adjacent, 2026-10-22; LAND-GAP-1 land-report4 Q1): `scripts/hooks/pre-push` no longer calls an import missing when the sibling module exports the name without a plain top-level `def`. A name now counts as exported when the module binds it (def, class, assignment including tuple unpacking, `import x as y`, `from m import x` re-export), lists it in `__all__` (`=`, `+=`, `.extend`, `.append`), answers it from a module `__getattr__` that names it in a string literal (`name == "auth_provider"`, `name in (...)`, `name in _LAZY`, `_LAZY[name]`, `_LAZY.get(name)`: the common `service_common.auth.core.auth_provider` case that forced a `--no-verify` push), or star-imports it (`from .impl import *`, followed through the sibling, cycle-safe, underscore names excluded). A `__getattr__` with no literal names, or a star import the hook cannot resolve (stdlib, third party), accepts the name with one WARNING line saying so; a name nothing exports, a name outside a literal `__getattr__` or `__all__`, and a missing module are still refused. Tests: new `tests/test_pre_push_hook_dynamic_exports.py` (29 rows); the 37 existing hook cases pass unchanged. Same change as `smart-memory-service` `scripts/hooks/pre-push`; this copy also gains the nested-block lookup (try/if blocks) it lacked.
- OPS-PREPUSH-HOOK-TARGET-BRANCH-1 (internal tooling, security-adjacent, 2026-10-22; LAND-GAP-1 land-report3 Q2, FWD-MERGE-3): `scripts/hooks/pre-push` compares new cross-repo imports against the branch the push targets, not always `origin/main`. The hook reads the target from its stdin (`refs/heads/2.0` gives `origin/2.0` of this repo and of each sibling, `refs/heads/main` gives `origin/main`), so a service 2.0 push that uses a 2.0-only common symbol (`get_write_scope_provider`, common `service_common/auth/core.py:318`) no longer needs `--no-verify`. A non-branch target (tag, no stdin) or a sibling with no such branch falls back to `origin/main` with one WARNING, deletes check nothing, several refs in one push are each checked, and an unreachable sibling is still skipped with a notice. `PREPUSH_TARGET_BRANCH=0` restores the old always-`origin/main` behaviour. Tests: new `tests/test_pre_push_hook_target_branch.py` (17 cases: main, 2.0, unknown, tag, missing sibling branch, own-baseline, delete, multi-ref, kill switch, offline); the 20 existing hook cases pass unchanged. Same change as `smart-memory-service` `scripts/hooks/pre-push`.
- DEV-ONBOARD-FU-MCP-DECISION-TOOLS-FREE-1 (owner pick, option a): the 13 decision tools (`decision_create`, `_get`, `_list`, `_search`, `_supersede`, `_retract`, `_reinforce`, `_contradict`, `_provenance`, `_find_conflicts`, `_create_pending`, `_resolve_requirement`, `_try_activate`) are registered in the FREE tier, so a keyless local server lists and accepts them, matching the Python SDK where `add_decision` needs no key. Before, `_register_tools` registered them only at `tier >= PRO`, so a Claude Code or Codex user with no API key never saw them. Only the decision suite moved: every other PRO and PRO+ tool keeps its tier, and the hosted allowlist (`hosted/tools.py`, no decision tools) is unchanged. FREE is now 30 registered tools (was 17), PRO 68 and PRO+ 99 are unchanged totals. The local server instructions no longer say "when it is available" for `decision_create`. Tests: `tests/test_decision_tools_free_tier.py` (13 rows listed keyless, 13 rows called keyless through FastMCP, 4 rows proving other PRO tools stay PRO, a completeness guard), `tests/test_tier_registration.py` (FREE count and names).

- SM-MCP-FLAT-LAYOUT-1: `pyproject.toml` now declares the package explicitly (`[tool.setuptools.packages.find] include = ["smartmemory_mcp*"]`). Before, setuptools flat-layout auto-discovery ran on every build, so any stray top-level directory next to `smartmemory_mcp/` (an empty `scratch/` was enough) failed the build with `Multiple top-level packages discovered in a flat-layout` and `uv run smartmemory-mcp` exited before any MCP traffic, which Claude Code reports as CONNECTION_CLOSED. The built wheel is identical (same 58 files). Checked with an empty `scratch/`, `build/` and `scripts/` present.

## 1.5.23 — 2026-10-17

- MCP-HOSTED-DECISION-TOOLS-1 fix rounds 1-2 (security): every caller- or model-supplied id placed in a request path now passes through `path_id(value, under=<prefix>)` in `smartmemory_mcp/backends/path_guard.py`, which REFUSES (raises `ValueError`, no request sent) any id containing `/` or `\`, an empty id, `.`, `..`, control characters, and any id equal to a static route segment the service has under that prefix (`RESERVED_SEGMENTS`, derived from the service OpenAPI snapshot). Everything else is percent-encoded as one segment, so normal ids (uuid, `mem_...`, `dec_...`) go out unchanged. Before, all of these were reachable from a tool call: `decision_id="../../memory/clear?"` turned `POST /memory/decisions/{id}/conflicts` into `POST /memory/clear`; `memory_delete("clear-all")` (no tricks needed) sent `DELETE /memory/clear-all` and wiped the caller's memories; and because uvicorn decodes `%2F` to `/` before routing, an encoded id such as `memory_delete("api-keys/K1")` or `memory_delete("teams/T1")` still reached `DELETE /memory/api-keys/{key_id}` or `DELETE /memory/teams/{team_id}` after percent-encoding alone (fix round 1). All are refused now. Covers the 13 by-id sites in `RemoteBackend` (`get`, `explain`, `update`, `delete`, the 9 decision methods) and the two agent recall-profile tools. Tests: `tests/test_path_id_encoding.py` decodes each sent URL the way uvicorn does and matches it against the service route table (snapshot, or the checked-in `tests/fixtures/service_route_table.json`): every site x hostile id must be refused or reach only its own route; a completeness test fails when the service adds a sibling route the reserved list lacks; an AST guard fails when a new path-building site skips `path_id`.

## 1.5.22

- LOCAL-FROZEN-PAGE-1 (R11(d)): gate ON, local `list_memories` pages on core's frozen walk (`read_gated_roots_page`) instead of re-running the wildcard search per page, so membership and `total` are fixed at a walk's first page whatever is written or deleted between pages. `memory_list` keeps `limit`/`offset` (no cursor reaches a client): the backend remembers, per metadata filter, the cursor that continues each page it served, offset 0 starts a new walk, an offset with no page on record starts a walk and skips to it, and a rejected cursor logs one WARNING and restarts. The page carries the frozen total, so `memory_list` prints `Showing N of TOTAL`; the 200-row fetch window no longer applies ON. Rows carry core's `read_status` built from the stored node. A row still pending in the intake store is not a graph root, so it is not listed until it lands (merged pending listing is U5.8); search and get still return it. A core refusal is logged once by core and marked so the tool does not log it again. Gate OFF is unchanged.

- U5.21: `transcript_search` and the local `list_memories` read core's search coverage. Gate ON, a partial answer (scan budget spent, `complete` False, ...) adds "The search was partial (core reported: ...)" to the transcript answer, empty or not, and one WARNING to `list_memories`, instead of presenting a short page as all there is. An unreadable coverage is a typed refusal, never read as complete. Gate OFF text, results and logs are unchanged, and local `search` already passes the `read_status` carrier through (U5.22).
- U5.21 fix round 1: a partial answer with no visible row is no longer "No results found". `memory_search`, `memory_recall`, `memory_list`, `get_working_context` (new `partial_answer` key, only when partial), `dev_query_decisions`, `dev_load_context`, `code_search`, `reasoning_query_traces` and `evolution_status` read the completeness core's answer carries through the wrapper and `LocalBackend` normalizers (`partial_reasons`, `partial_note`, `none_found` in `backends/models.py`) and say "No visible X in the part core examined ... not proof that none exist". `memory_list` no longer logs a second WARNING for a core refusal that core already logged (it reads core's `refusal_logged` mark). Gate OFF text is unchanged.
- U5.21 fix round 2: `memory_list`'s failure handler reads core's refusal mark only with the gate ON; OFF it logs the base's line for every failure, marked or not (the fix-1 handler dropped it for a marked one). Local `list_memories` and `transcript_search` never use a row past their fetch (core's `gated_fetch_bound`), and a full list window carries `fetch_bound` when ON. The partial note now reads "The answer was partial (<reasons>), ...", since `fetch_bound` and the lost-lookup reasons are not core's.
- U5.21 fix round 3: `transcript_search` with a `project` filter and the gate ON decides its fetch-bound note from the rows fetched, before the project filter, so an empty or short filtered answer from a full fetch still says "Filtered from the top N semantic matches; a session ranked below that is not shown" (it was dropped when the filter left nothing). OFF is unchanged.

- U5.21 landing (tests only): the 21 save-seeding units of `tests/test_gated_output_local_clients.py` carry `local_inline` dispositions in the save-then-read census and the fixture is regenerated, so the U4.42 census guard passes on the merged tree.

- U4.42-FU-TOOLS (G56/G140, breaking, no aliases): the six ingest-shaped tools `memory_ingest`, `memory_add`, `memory_distill`, `memory_ingest_conversation`, `memory_ingest_structured` and `memory_ingest_document` are removed. `memory_save` (FREE: free text through the pipeline, `memory_type="pending"` stored raw, or a registered-schema record in `data`), `memory_save_document` and `memory_save_conversation` (PRO; one user/assistant turn pair is the old distill, anything else a transcript) replace them, with no extraction knob. Each returns a one-line summary plus structured content (`status` saved|held|queued|failed, the id, the save `receipt` or None, its `summary`), reading both the legacy id/dict and the save receipt. `backends/receipts.py` reads a service receipt per `SM2-SAVE-1/save-receipt-contract.json` (any 1.x, an unsupported major or an `admission_error` is a typed `WireSaveRefused`/`WireSaveRejected` with one WARNING); the service 2.0 receipt route is not live, so it is tested against contract fixtures and a fake. `*_with_receipt` doorways on the local and remote backends carry the save tools. Hosted advertises `memory_save` and `memory_save_conversation` (25 tools); `memory_save_document` stays local (path-taking). `links` on `memory_save` and `text` on `memory_save_document` are not accepted yet (no backend path).

- U49.A2 (tests only): `tests/public_wait.py` prepares explicit public waits for the local and remote backends' save-then-read suites (`await_public` with `observe_get`, reading the G43 `read_status` carrier through `backend.get`): a queued save still pending at the deadline is a visible `client_timed_out`, a failed or dead run is reported at the first read with no retry, a held run is `refused`, and a malformed carrier or an outage is a typed `PublicWaitRefused` with one WARNING. `scripts/save_then_read_census.py` derives the save vocabulary from the backend classes and the registered tools, and `tests/data/save_then_read_census.json` holds one disposition per saving test: mocked, local-inline, explicit-sync, or deferred (the three real-core hold tests, owned by C49-RW-HARNESS-1). A carrier with a missing or null `processing_stage` is refused, never read as `stored`. The 13 rows U4.42 will add are owned by U4.42 until its test file lands. The census refuses a deferral owner unless the whole string is a graph step id or a filed unit id (a prefix such as `NOT` in `NOT AN OWNER` no longer passes).

- U4.32: the local backend reads a core save return as a receipt or a legacy shape, with no switch. `LocalBackend.add` still returns the id string (or the held dict) and the `memory_add` text (`Item ID: <id>`, `Memory held: ...`) is unchanged. A save receipt (object or wire dict) reads as its subject id through the wrapper's `smartmemory_app.save_return`, never `str(receipt)`, and `add_with_receipt` returns a `SaveReturn(value, receipt, summary)` that keeps it. A rejected receipt is a typed `SaveRejected` and an unreadable one a `SaveReturnRefused`, each with one WARNING. A receipt with no wrapper reader installed is one WARNING and a `RuntimeError`, never an id. Legacy returns never import the wrapper, so a core without receipts is unchanged.

- U4.32 review fix: a save receipt that the installed wrapper cannot read now raises `SaveReturnUnavailable` (still a `RuntimeError`) with one WARNING, so callers can tell it from an unrelated runtime failure. No change on the legacy path.

- U4.32 review fix 2 (tests only): the census of `smartmemory_app.storage.ingest` callers resolves module aliases, fully dotted calls, package attribute chains and relative imports, and fails naming file:line on a reference it cannot follow (getattr, a dynamic import, the module passed on as a value).

- U4.32 review fix 3 (tests only, rule 4): the `storage.ingest` consumer census fails closed on the dynamic-import and module-registry surface. `importlib.import_module` and `__import__` are followed under any alias (`from x import y as z`, `import x as y`, `builtins`, as a call receiver) when the module name is a constant, and anything else raises AssertionError naming file:line: a name read at run time, a relative name, the loader or `importlib`/`sys`/`builtins` held as a value, `sys.modules` used other than by a constant key, a star import of those modules, or the module name as a bare string. The two packages keep copies of the helper, pinned to one hash.

- U5.22: `normalize_item`, the local `get`/`search`/`list_memories` paths, `get_working_context` items and the model-facing item allowlist keep core's response-only `read_status` (extraction state, stage, execution state, outcome, revision) when present, so a pending/receipt hit is not shown as stored. Absent on the legacy arm, so its output is unchanged. A present but unreadable `read_status` (not a dict, or no string `extraction_state`) is now a typed `MalformedReadStatusError` with one WARNING instead of being dropped; `normalize_item` checks it before core's `to_dict()` copies it, so a non-dict never escapes as a raw ValueError/TypeError. An absent carrier is unchanged.
- PREPUSH-SUBMODULE-1: the pre-push cross-repo import check no longer refuses `from pkg import name` when `name` is a submodule (`pkg/name.py`) or subpackage (`pkg/name/__init__.py`) that exists on the sibling's origin/main but is not bound in `pkg/__init__.py`, and a namespace package (no `__init__.py`) resolves the same way. A name found only in the sibling's working tree is still refused. Tests: `tests/test_pre_push_hook_submodule_imports.py` (12 rows, run through the hook's `main()` against a throwaway repo and a sibling clone).

- MCP-CAPTURE-ROUTING-1: both servers now send routing instructions at initialize (`smartmemory_mcp/instructions.py`): facts, events and dated statements go to `memory_ingest`. Locally, stated decisions go to `decision_create`. The hosted variant names no decision tool, because the hosted allowlist has none. `memory_add`'s description no longer says it skips the pipeline (false on remote/hosted, where `POST /memory/add` runs extraction). `memory_ingest` and `decision_create` now say when to use them. A `memory_add` on a backend whose `add()` skips extraction (`BackendCapabilities.add_runs_extraction`, False for `LocalBackend`, True for `RemoteBackend`) logs a WARNING naming what is lost (entities, dates, relations, Decision nodes). Tests: `tests/test_capture_routing.py`.

- PREPUSH-SUBMODULE-1: the pre-push cross-repo import check no longer refuses `from pkg import name` when `name` is a submodule (`pkg/name.py`), a subpackage (`pkg/name/__init__.py`) or a namespace directory that exists on the sibling's origin/main but is not bound in `pkg/__init__.py`. Resolution follows Python's import precedence per dotted component (regular package, then module file, then namespace directory): a file module never has children, so `pkg/plain.py` shadows `pkg/plain/child.py` and `from pkg.plain import child` is still refused (review round 1). A name found only in the sibling's working tree, index or local commits is still refused. Tests: `tests/test_pre_push_hook_submodule_imports.py` (20 rows, run through the hook's `main()` against a throwaway repo and a sibling clone).

- MCP-MEMGET-META-1 follow-up: the default `memory_get` output shows one `Created: <iso>` line (after `Type:`, before `Content:`) from the item's `created_at`, falling back to `metadata.created_at`. The value must parse as an ISO-8601 date or datetime (max 40 chars) and the parsed value is re-emitted, so free text cannot reach the output. An invalid value drops the line and logs a WARNING without the raw value. `include_metadata=True` is unchanged.

- MCP-MEMGET-META-1 (owner shape): `memory_get` now returns id, type and content plus at most one line counting conflicts (pointing at `memory_explain` and `memory_get(include_metadata=True)`); `include_metadata=True` is unchanged. The structured read tools (`memory_search`/`memory_recall` with `cite=True`, `get_working_context`, `read_around` items, hosted `code_effects`) return item fields with `metadata` emptied (`code_effects` keeps `effects_bundle`), and the catalog snippet no longer copies the metadata title. A malformed conflict count or non-dict recall metadata logs a WARNING instead of raising. The real A3 note drops from 34,163 to 5,358 characters. REST and SDKs are unchanged.
- MCP-LOCAL-BROKEN-TOOLS-1: local mode no longer advertises 14 tools that only error there (`memory_search_advanced`, `memory_policy_bundle`, `pattern_list`, `pattern_query`, `memory_plan_active`, `memory_plan_create`, `memory_log_failure`, `memory_anchor_list`, `memory_anchor_check_drift`, `dev_load_context`, `zettel_clusters`, `zettel_backlinks`, `zettel_connections`, `zettel_discover`). They use the existing capability gate (`TOOL_CAPABILITIES`, one capability per tool, declared unsupported by `LocalBackend`), so a direct call returns the usual "not supported by the active backend" error. The first listing logs one WARNING naming each hidden tool and its bug (`LOCAL_BROKEN_TOOLS` in `backends/interface.py`). Remote and hosted backends are unchanged. No tool code was removed: delete a tool's row to bring it back once its bug is fixed. `agent_evaluation_get` stays (its empty result is the documented cold-start `None`).
- Default `SMARTMEMORY_WEB_URL` is now https://www.smartmemory.ai (app.smartmemory.ai has no DNS). Filed as PLAT-APP-SUBDOMAIN-1.
- CODE-INDEXER-HARDEN-1 U6: `code_dead_code` takes opt-in `include_exported` and `production_only` (default false; a default call sends the same request and prints the same text). Remote and hosted send them to `GET /memory/code/dead-code` only when set, the local backend passes them to core `local_dead_code`. Release ordering: the options need a smartmemory-core and smart-memory-service release containing U6.
- `code_index` no longer turns the default into an explicit `["python", "typescript"]` request: it passes `languages=None`, so a TS/JS file that fails to extract is skipped with a warning instead of refusing the index (CODE-INDEXER-HARDEN-1 F32). Needs a smartmemory-core release that contains CODE-INDEXER-HARDEN-1 U3; against an older core the default indexes Python only.
- Release ordering: requires a smartmemory-core release containing CODE-INDEXER-HARDEN-1 U3. Against an older core it falls back to Python-only indexing. Do not release MCP before that core.
- CODE-INDEXER-HARDEN-1 F28: local `code_index` without `repo_name` keys the repo by the checkout's normalized git remote URL (or a path hash without a remote) instead of the directory basename, so two checkouts named `api` no longer replace each other. A name owned by another checkout is refused by core. Without smartmemory-core the tool asks for an explicit `repo_name`.
- CODE-INDEXER-HARDEN-1 U5 fix round 1: `RemoteBackend.ingest_code` (core installed) sends the dirty-aware `commit_hash` and `repo_identity` in its upload.
- U5 post-review fix round: Expose and forward file_path and item_id from code_dependencies to REST and local scoped graph resolution. Refuse exact-name/dotted-suffix ambiguity until a selector chooses the root. Real SQLite and FalkorDB tests cover each selector and both backend paths. The hosted filesystem parameter blacklist stays intact. An exact tool/parameter declaration identifies code_dependencies.file_path as a stored-field selector, with live-schema and hosted wire tests proving literal REST forwarding.

- U4.42: `LocalBackend` gains a dormant receipt save, with no switch and no tool calling it. `save_call(...)` builds one frozen call with a stable retry key (a supplied `idempotency_key` verbatim, or a minted `mcp:<uuid4 hex>`), an explicit `wait` and the registered `mcp.local` producer namespace; `submit_save(call)` sends it through `SmartMemory.save` and returns a `SaveReturn`, and `save(...)` does both. Re-submitting a call retries with the same key. It never falls back to `add` or `ingest`, and `supports("save")` is true for Local only (Remote and Hosted are unchanged). `ingest_structured` now reads a receipt as its subject id and `ingest_structured_with_receipt` keeps it; every legacy return is handed back as it was, and a rejected receipt is a typed error with one WARNING. A wrapper without the caller seam is one `SaveReturnUnavailable` with one WARNING.

- U4.42 review fix (round 2): `LocalBackend` tells a receipt from a legacy save return by the wrapper's one rule (subclasses, lookalikes and any mapping with `schema_version`, not just a `dict` or an exact class name), and a return that cannot be inspected is handed to the wrapper's reader, which refuses it. Still dormant: no tool calls the receipt save.
- U4.42 review fix: a wrapper `save_caller` module that lacks one of the names the local receipt save needs is now `SaveReturnUnavailable` with one WARNING (it was a bare `AttributeError`). Still dormant: no tool calls the receipt save, and the `memory_save*` tool names are owned by the follow-up unit U4.42-FU-TOOLS.
- U4.42 review fix (round 3): `LocalBackend` recognises a receipt before its shape (a receipt that also is a string or a mapping is still read as a receipt), and a save return that cannot be inspected is refused on the first failure with one WARNING instead of being inspected again and read as a legacy id. A failure core already logged adds no second WARNING. Still dormant.
- U4.42 land (tests only): the save-then-read census now holds dispositions for the 13 units in `tests/test_local_save_call.py` (8 `save_only` against a real Lite core with a recording manager, 5 `mocked_seam`), drops `OWNED_BY_U4_42`, names the `save_call` getattr probe in `DYNAMIC`, re-points three `NON_MEMORY` lines in `test_local_save_return_compat.py`, and adds `ingest_structured_with_receipt`, `save`, `save_call` and `submit_save` to the pinned save vocabulary.

## 1.5.21 — 2026-10-08

- Format three files that drifted from `ruff format` after 1.5.20 (no behavior change).

- CORE-HOLD-RECEIPT-1 round 2: Preserve held receipts in hosted adds and report memory, conversation, decision, pattern, session and friction holds with the policy reason.

- Carry shared code source-site counts through remote ingestion and show extraction status separately from resolved edges in code-index summaries.

- Format the integrated framework regression file to satisfy the Wave B lint gate.

- Integrated FRAMEWORK with Wave B, preserving scoped liveness and diagnostic evidence.

- FalkorDB dead-code test pins the R7 rule: members of a live class are not dead, members of an unreferenced class are (CODE-FRAMEWORK-SEMANTICS-1, R7-fw).

- FalkorDB local dead-code test pins that a function used only by value (REFERENCES) is not dead (CODE-FRAMEWORK-SEMANTICS-1, R6-fw).

- Framework test keeps its unknown registration in a separate file: since R5 an unknown registration excludes every function in its file from dead code (CODE-FRAMEWORK-SEMANTICS-1, R5-fw).

- Verify unknown framework callbacks remain excluded from local Lite and FalkorDB dead-code tools.

- Show only server-computed hosted code counts and outcomes after upload. Missing server diagnostics and lost transport report unknown (CODE-PARSE-DIAGNOSTICS-1).

- Preserve structured code-upload HTTP failure bodies, including server staging and cleanup failure outcomes. Report transport loss as unconfirmed (CODE-PARSE-DIAGNOSTICS-1).

- Code indexing and hosted uploads carry grammar diagnostics, file counts and explicit publication outcomes. Recoverable partials are visible and hard failures retain the prior index (CODE-PARSE-DIAGNOSTICS-1).
### Fixed

- CODE-EFFECTS-ENGINE-1 R-fx: Align uploaded-effects lookup JSON hashing with core for non-ASCII repository identifiers. Verify declared record conversion through scoped SQLite and HTTP.

- Add local Python code_effects scanning and an explicit hosted allowlisted reader for scoped uploaded effects snapshots (CODE-EFFECTS-ENGINE-1).
- Verify local MCP dead-code analysis against real scoped FalkorDB code publication, including component, hook and test reachability, with fixture graph cleanup (CODE-FRAMEWORK-SEMANTICS-1, R-fw-4).

- Analyze component and hook dead-code candidates in local Lite stores. Remote and hosted tools preserve callable kinds and use the service framework evidence (CODE-FRAMEWORK-SEMANTICS-1).

- Code indexing now delegates to ingest_code on every backend. Remote backends retain the existing bundle upload, limits and Python-only fallback warning.

- Code search output includes stored identity, source ranges and call resolution evidence for local and hosted backends (CODE-EDGE-CONFIDENCE-1).

- Retain the prior code index when bundled source collection or decoding fails, reporting the affected path before upload.

- CODE-INGEST-SURFACES-1 review fixes: retain prior local symbols on parse failure and support standalone remote indexing with the bundled Python parser. Warn when TS/JS indexing requires smartmemory-core.

- CODE-INGEST-SURFACES-1: local code_index delegates to core for Python, JavaScript, TypeScript, JSX and TSX. Hosted code_upload accepts bounded parsed bundles without reading server checkout paths.

- MAYA-WORK-1 team build (not deployed or accepted): decode hosted Team membership from the service team_id field, preserving per-session selection and local behavior.

## 1.5.20 — 2026-10-04

- Standalone Windows MCP selects the canonical credential file and lock without importing the wrapper. Legacy credentials are migration sources only, and a newer legacy write is preserved through protected migration.
- Windows fallback credentials use one shared implementation with wrapper setup and standalone MCP. Writers lock updates, verify a protected current-SID-only temporary file before secret bytes, and preserve the previous key on ACL failure. Wrapper installations migrate and remove the legacy MCP file once.

## 1.5.19 — 2026-10-03

### Fixed

- OKF archive imports and expanded remote exports reject Windows path escapes, device names, alternate data streams and case collisions before writing any member.
- Automatic lifecycle overrides replace existing session files on Windows, retry bounded sharing violations, preserve UTF-8 state and report persistence failures instead of claiming success.
- Local backend construction and PRO-tier tool listing defer memory and model initialization until the first storage operation, with locked, retryable initialization.
- `whoami` reports missing local models with the core `sm setup` instructions and logs a warning, instead of describing the failure as a missing login.

## 1.5.0 — 2026-09-27

### Fixed (2026-09-27) — release test harness drift

- Isolate tier registration checks from stored credentials and local database setup while listing through the real remote capability filter. Keep the documented FREE/PRO/PRO+ tool counts and membership assertions.
- Update the hosted search smoke input to the accepted semantic channel and allow the portability test registrar to accept tool metadata.

### Fixed (2026-09-17) — list and statistics failures no longer look like empty memory

- Remote statistics failures now raise through the MCP tool instead of letting a service error
  dictionary render as `Total memories: 0`; malformed statistics responses fail explicitly too.
- Remote list responses preserve the service-reported corpus total. The tool now distinguishes
  returned page size from total corpus size, labels totals unavailable for legacy bare-list
  responses, and does not call an empty page an empty corpus.
- Touched degradation and contract-error paths log warnings naming the data lost and the reason.

### Added (2026-09-12) — tool annotations on every MCP tool (directory submission blocker)

- All 106 `@mcp.tool` registrations now carry a `title` and an explicit `ToolAnnotations`
  (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`). Previously 26 did.
- Required by both the Anthropic Claude Connectors Directory and the OpenAI ChatGPT Apps
  directory: a reviewer rejects a submission before accepting it when tools lack annotations.
  See `smart-memory-docs/docs/features/PLAT-MCP-HOSTED-1/directory-submissions.md`.
- Classified from each tool's implementation, not its name. Notable calls: alias resolution and
  clustering merge existing graph entities, and decision supersede/retract change lifecycle
  state, so all are `destructiveHint=True`; export writes to a caller-selected path, so it is
  not read-only; `peer_chat` is read-only but `openWorldHint=True` because it synthesizes
  through a model.
- The two hosted wrapper registrations now declare annotations explicitly instead of forwarding
  an annotation object indirectly.
- Behaviour unchanged: only `title=`, `annotations=` and the `ToolAnnotations` imports were
  added. No tool was renamed and no signature changed.
- Flagged for human review as conservatively classified destructive: `memory_anchor_graduate`,
  `reasoning_resolve_conflict`, `evolution_trigger`.

### Changed: CORE-LEXICAL-INDEX-1 consumer cutover
- R-E4: Pin lexical HTTP contract v2 to exact 400/503 detail envelopes and verify consumer error fidelity.

- Use one `lexical` channel with default weight 0.8. Removed channel names fail validation, explicit zero is preserved, and unavailable required lexical search fails without partial success.
- Coordinated service, common, Python, JS, MCP and lite contracts cover migration and recovery. See [migration guidance](https://github.com/smartmemory/smart-memory-docs/blob/main/docs/features/CORE-LEXICAL-INDEX-1/migration.md) and the [canonical contract](https://github.com/smartmemory/smart-memory-docs/blob/main/docs/features/CORE-LEXICAL-INDEX-1/lexical-contract.json).
- Release remains pending maintainer review of measured write cost and final verification. No version bump.

### Fixed (2026-09-10) — decision supersession context and direction

- `decision_supersede` accepts optional replacement `rejected_alternatives`, `rationale`, and
  `constraints` in local and remote modes. The remote backend sends only fields explicitly supplied.
- Decision provenance renders the new directional `superseded_by` successor list while retaining
  the existing predecessor summary.

### Added (2026-09-10) — MCP-REMOTE-DECISIONS-1: decision tools work in remote mode

- All 13 decision tools (`decision_create`, `_get`, `_list`, `_search`, `_supersede`, `_retract`,
  `_reinforce`, `_contradict`, `_provenance`, `_find_conflicts`, `_create_pending`,
  `_resolve_requirement`, `_try_activate`) now forward to the service decision routes when the
  server runs against a hosted backend. They previously answered every remote caller with
  "remote decision support is not yet implemented", so an agent on the hosted product — the
  primary configuration — could not record a decision at all.
- Decision access is now a backend capability rather than a branch inside the tool:
  `LocalBackend` wraps the core managers over the real `SmartMemory`, `RemoteBackend` calls
  `/memory/decisions/*`, and both return the same `Decision.to_dict()` dict. The tools render
  once, so the text an agent sees is byte-identical in both modes (pinned by
  `tests/test_decision_tools_mode_parity.py`, which fails if a new decision tool arrives without
  a parity case).
- Failures surface loudly: an API error raises a `RuntimeError` naming the status and the route.
  A 500 on a list can never render as "No active decisions found", and a failed create can never
  render as a success. Only a genuine 404 on an addressed decision reads as absence.
- The scope context the create/supersede/retract routes echo back (`user_id`, `tenant_id`,
  `workspace_id`, `team_id`, `isolation_level`) is stripped in the backend. Server-only identity
  must not reach an MCP client.

#### Known upstream defect (not worked around here)

`GET /memory/decisions/search` and `GET /memory/decisions/{id}/provenance` return the stored
`confidence` as the `Decision` default 0.8. Verified live 2026-09-10: a decision created at 0.33
reads 0.33 from `GET /memory/decisions/{id}` and `GET /memory/decisions`, and 0.8 from the other
two. Root cause is core, not the transport — `DecisionQueries._hydrate` rebuilds the Decision from
`MemoryItem.metadata`, which does not persist `confidence` (nor `rationale`/`domain`), so
`Decision.from_dict` falls back to its default. The MCP forwards what the route returns rather than
masking it. Note this is NOT the supersede defect the feature plan predicted: `new_confidence` is
stored correctly and reads back correctly.

### Changed (2026-09-10) — CORE-DECISION-BELIEF-SURFACE-1: decision uncertainty is legible

- `decision_get` now carries `belief_hold`, `plausibility_hold` and `ignorance`, inherited from core's
  `Decision.to_dict()` with no code change here and pinned by test so a refactor cannot drop them.
- `decision_list` and `decision_search` summary lines append `⟨not enough evidence⟩` when `ignorance`
  exceeds 0.7. The marker is words, not a float: an agent scanning the list must not read an unevidenced
  decision as a settled assertion just because its prior `confidence` is high. The belief reads are
  evidence-only, so a 0.9-confidence decision nothing has reinforced or contradicted reads `ignorance = 1.0`.
- The remote-backend refusal was unchanged by that feature; MCP-REMOTE-DECISIONS-1 (above)
  removed it, and the uncertainty marker now renders in remote mode too.

### Changed (2026-09-09)

- Document-ingestion results now distinguish resumed partial ingests, reporting
  only the chunks created during the resumed attempt.

### CI (2026-09-08) — enforce tool-to-backend contracts

- Run backend conformance on pull requests and pushes to main, including
  unsupported-tool filtering and local/remote document-ingestion delegation.

### Added (2026-09-06) — creation windows and planner choice on both backends

- Both memory search tools resolve and echo ISO or relative creation windows
  (SEARCH-TIME-RANGE-1), and expose `consensus`/`relevance`/`semantic` hop strategies through
  the local and remote backends, labelling an inert selection (SEARCH-HOP-STRATEGY-SURFACE-1).
- Local metadata search now goes through the public metadata facade so predicates run before
  the limit rather than after a scan.
- Context origin is preserved through local and remote ingestion and remote conversation
  ingestion (CORE-ORIGIN-PROPAGATION-1).


### Added

- Hosted MCP tool listings now provide human-readable titles and explicit safety
  annotations for every exposed tool.

### Fixed

- `memory_ingest_document` now delegates to the core facade locally and the
  document ingestion service route remotely, preserving ingestion/dedup results
  and surfacing API failures. Document ingestion and local-only provenance/peer
  tools are advertised and callable only when the active backend supports them.

- `--http` now serves an unauthenticated `GET /health` liveness probe for the
  single-identity MCP container healthcheck.

## 1.4.87 — 2026-09-04

### Fixed — hosted mode (PLAT-MCP-HOSTED-1 listing readiness)

- `switch_team` selection now survives across tool calls: FastMCP 4.0.2 context
  state is request-local, so the selected workspace was lost on the next call.
  The hosted middleware keys it by MCP session id.
- A forwarded `403 nda_required` surfaces as one tool error naming the web app
  (`SMARTMEMORY_WEB_URL`, default `https://app.smartmemory.ai`).
- Every hosted search/recall sends `exclude_speculative=true`, so the service
  drops origin tier-3 items server-side; the client-side gate stays as defence
  in depth. Local/stdio requests are unchanged.

### Added

- `scripts/oauth_static_client_probe.py` (PKCE client for the static client_id
  path, prints the authorize URL, exchanges, calls tools/list, tests refresh)
  and `scripts/hosted_abuse_probe.py` (unauthenticated `/mcp` + bad
  `/authorize` hammer with a 5xx gate). Both verified against production.

## 1.4.86 — 2026-09-04

- Upgraded to FastMCP 4, migrated test tool lookup helpers to its public API,
  and fixed `RemoteBackend.update` to use `PATCH /memory/{id}`
  (PLAT-MCP-HOSTED-1 T1).

### Added — hosted OAuth-protected MCP endpoint (PLAT-MCP-HOSTED-1 T2-T6)

`--hosted` (or `SMARTMEMORY_MCP_MODE=hosted`) serves a multi-tenant server where
every request carries its own credential. Two are accepted: a Clerk OAuth token,
exchanged once server-side for a SmartMemory JWT and cached until shortly before
it expires, or a SmartMemory API key (including legacy `sk_` keys), verified
against `/auth/me` and cached for a minute. A middleware resolves the caller
before every tool call and binds a backend built for that caller alone, so tools
stay synchronous and never see another tenant's credentials. Requires the
`hosted` extra. See the README for the environment and client setup.

Notable details:

- The tool surface is an explicit 25-name allowlist, not a tier. Anything taking
  a filesystem path, needing a local SmartMemory instance, or destructive in bulk
  is excluded, and hidden is the default for anything new.
- `memory_search(cite=True)` and `memory_recall(session_id=...)` / `(cite=True)`
  are refused with an explicit message rather than silently downgraded. Both
  need the `smartmemory` core package, which the hosted wheel does not ship.
- `switch_team` is per MCP session and validates membership against the API.
- OAuth state is encrypted at rest with Fernet, size-capped, and given a 30-day
  default TTL for the records that arrive without one. Explicit TTLs are never
  shortened, in either direction.
- The public surface is rate limited per client address: registration 10/min
  plus a 200/hour global ceiling, `/authorize` and `/token` 30/min each,
  unauthenticated `/mcp` 60/min.

### Changed

- `RemoteBackend` gains an `_on_unauthorized` hook, called from both `_request`
  and `search` on a 401. Base behaviour is unchanged; the hosted subclass uses it
  to drop its cached identity so the next call re-exchanges.
- `RemoteBackend.search` now forwards `channel_weights`, which it had been
  dropping (CORE-SEARCH-2a).
- `--http` refuses to bind a non-loopback host unless
  `SMARTMEMORY_MCP_ALLOW_UNAUTH_HTTP=true`, and logs what was narrowed and why.
  That mode has no per-request authentication, so binding it to `0.0.0.0`
  published one tenant's memory to the network.
- `memory_search` now logs once per process when the CORE-ORIGIN-1 tier filter
  is unavailable. It used to be swallowed, and it is the only thing hiding
  speculative derived items from a search, since the service's search request
  carries no origin field.


### Added (2026-08-22) — `include_archived` on `memory_search` (CORE-ARCHIVED-RECALL-1)

- `memory_search` gains `include_archived`, forwarded through both backends
  (local passes `**kwargs` straight to the core facade; remote needed a new
  allowlist entry, the same third-forwarding-point silent-drop risk that
  `include_superseded` and `include_retracted` had).
- Third lifecycle-visibility flag. An archived memory is one the decay/prune
  evolvers retired, or the source an episodic-to-semantic promotion replaced —
  no replacement and no version chain, so it is not covered by the other two.
- **Behaviour change for agents:** archived memories used to be returned ranked
  exactly like live ones, because core read `archived` on no search path at all.
  They are hidden by default now. Pass `include_archived=true` for audit or
  maintenance views. The tool docstring says so, which is what an agent reads.


### Added — `memory_policy_bundle` (GOV-STRATUM-SEAM-1 P1)

The FREE-tier tool compiles active workspace decisions into the policy bundle a
Stratum runner needs before planning. It dispatches through both MCP backends:
the local backend calls the core facade and the hosted backend calls
`GET /memory/policy/bundle`. Optional `workflow` and `domain` selectors are
forwarded unchanged; the returned bundle is contract JSON.

### Fixed — the first `transcript_search` of a session was unranked

The cross-encoder reranker loads lazily and its first-query fallback returns fusion order
**unranked** (core `DIST-LITE-WARMSTART-1`). Nothing triggered that load except a search, so
the first `transcript_search` of every session — the impression-forming one — came back
unranked. Measured on the 386-chunk corpus, same process, same query
(`cloudflare flagging our proxy IP`): the first call put `/unflush` slash-command boilerplate
at ranks 1 and 2 and pushed the correct session out of the top 6 entirely, while the second
call returned it at rank 1.

`server.main()` now schedules core's existing warm-up hook (`warm_search_models_async`,
`CORE-SEARCH-WARMSTART-1` — the same one the API service runs in its lifespan) before serving.
Verified end to end: the first search after boot returns the correct session at rank 1, with
boot still returning in 0.02s.

Two gates keep it free for everyone else:

- **no transcript store on disk, no warm-up.** This module is imported for every Claude Code
  session and transcripts are opt-in, so the common case loads nothing.
- **`SMARTMEMORY_WARM_RERANKER=false` skips the ~1.2GB cross-encoder**, the same flag,
  spelling and default as the service. The embedding model still warms.

It runs from `main()`, not `register()`: registration is what the test suite drives, and
warming there would load a real model whenever the developer running the tests happened to
have a transcript store. It also does not run from `_get_memory()`, which executes inside the
first search and would turn a certain miss into a race. A failed warm-up degrades to the old
lazy path and never breaks boot.


### Added — `transcript_search` gains a `project` filter, and hits show provenance

Follows core's DIST-CC-INGEST-1 provenance change, which records each session's working
directory, transcript file, git branch and agent version at import time.

- `transcript_search(..., project="/path/to/repo")` keeps only sessions whose recorded
  working directory is that path or below it. **This was documented as impossible last
  change** — it became possible only because the importer now stores `cwd`.
- Hits render provenance: where the session ran, its branch, and the transcript file, so
  a result can be traced back to the conversation on disk.
- Matching is path-aware, not a string prefix: `/repo` does not match `/repo-old`.
- The filter runs AFTER retrieval, because search ranks semantically and has no `cwd`
  predicate. The tool over-fetches (bounded at 200 candidates) and narrows, and **says
  when the window bounded the answer** rather than presenting a truncated list as
  complete.
- Sessions imported before provenance carry no `cwd`. They are counted and reported
  ("could not be matched — re-import to make them filterable") rather than silently
  dropped, so an empty result never masquerades as "no such session".
- Provenance lines are omitted, not rendered empty, when a session has none — the
  absence stays visible.
- Hits show the canonical repository over the local path when both are known (two
  checkouts of one repo have different paths), the short commit, and the model(s) that
  produced the session.
- **Sessions launched by SmartMemory's own pipeline (`entrypoint` starting `sdk`) are
  flagged, not hidden**: `⚠ not a human session`. Excluding them is an import-time
  decision, not a display-time one, so the tool reports what is in the store rather than
  quietly editing it.

### Added — `transcript_search` / `transcript_status` (DIST-CC-INGEST-1 Phase 4)

- `transcript_search(query, top_k, source)` searches your own already-imported Claude Code
  and Codex sessions by meaning — the read half of `transcripts index`. PRO tier,
  local-backend only: the transcripts live on the developer's machine and are never
  uploaded.
- `transcript_status()` reports how much of the corpus is actually searchable, whether an
  import is running, and whether any files failed or were interrupted mid-ingest.
- **These are the only tools that bypass `resolve_backend()`.** The ingested corpus lives
  in its own store (`~/.smartmemory-transcripts`, override with
  `SMARTMEMORY_TRANSCRIPTS_DIR`), deliberately apart from the curated store — 79k
  conversation turns would swamp every `memory_search` result. The shared backend
  singleton is pinned to the main data dir and structurally cannot see it, so these tools
  open a second, read-only instance against the transcript dir. A per-directory instance,
  NOT a process-wide `SMARTMEMORY_DATA_DIR` override, which would repoint every other
  tool's backend too.
- Distinct from `code_read_transcript` (CORE-CODE-PROVENANCE-1), which reads raw JSONL
  anchored on a code span. This is the unanchored direction — semantic search over the
  whole corpus, which needs the embeddings only ingestion produces.
- **No project filter, deliberately.** The session's `cwd` is used at import time to
  select files and is never stored on the items, so it cannot be filtered on afterwards.
  Offering one would have matched nothing.
- Reports rather than degrades, per `no-silent-degradation.md`: a store that was never
  created returns the import instructions instead of an empty result set, and an
  embedding-dimension mismatch between the index and the currently configured embedder is
  named explicitly. That mismatch is the failure this feature is most exposed to and the
  one that looks least like a failure — `create_lite_memory` does not pin the embedding
  provider, so a provider key appearing in the environment after ingest silently changes
  the query width and semantic search returns nothing without raising.
- PRO tool count 67 -> 69, PRO_PLUS 98 -> 100 (`test_tier_registration.py` updated).

### Changed — recommended wake-up budget ~200 -> ~300 (CORE-TOKEN-ESTIMATOR-UNDERCOUNT-1)

- `memory_recall_pack(preset="wakeup")` guidance updated. The corrected core token
  estimator is conservative, and a verbose workspace lost orientation slots at 200.
  Typical workspaces are unaffected — the card is content-bounded at ~70 real tokens.

### Added — `memory_recall_pack` gains `preset` (CORE-RECALL-BUDGET-1 Phase 5)

- `preset="wakeup"` returns the L1 session-start card at a small budget (~200 tokens).
  Rides the existing tool rather than a second one — it is the same assembler with a
  different choice of sections.
- `hot_topics` and `last_session` added to the validated section names.
- Rejects an unknown preset, and rejects `preset` and `sections` together rather than
  silently resolving an ambiguous request.
- Forwarded through both backends (`LocalBackend` via `**kwargs`, `RemoteBackend` on the
  wire body).

### Added — `memory_recall_pack` tool (CORE-RECALL-BUDGET-1)

- `memory_recall_pack(budget_tokens, query=None, sections=None)` returns a token-budgeted,
  priority-ordered context block plus its accounting manifest. **FREE tier** (the
  `get_working_context` precedent): a budgeted context block is what an agent needs most
  when it has least, so it does not sit behind a tier.
- Wired through BOTH backends — `LocalBackend.recall_pack` delegates to the in-process
  facade, `RemoteBackend.recall_pack` POSTs `/memory/recall/pack`.
- Budget and section names are validated in the tool, so a typo fails fast with a usable
  message instead of travelling to core or over HTTP.
- FREE/PRO/PRO_PLUS tool counts move 15→16 / 66→67 / 97→98.


### Added — `peer_chat` tool (CORE-ZERO-SCHEMA-1 Phase 1)

- `peer_chat(peer_id, query, reasoning_level="medium", session_id=None, top_k=10)` — the
  zero-schema front door: ask a question about a peer, get an answer synthesized from
  their stored memory. Registered at the PRO tier. Returns the `PeerChatResult` dict
  (`answer`, `peer_id`, `reasoning_level`, `model`, `sources`) per `peer-chat-contract.json`.
- **Local-backend only.** No `/memory/peer/*` service route exists yet, so a remote
  backend gets a parked-capability message rather than a broken proxy call — the same
  deferral shape the provenance tools use. The hosted surface lands with Phase 4.
- `LocalBackend.peer_chat` passthrough delegates to core's `smartmemory.peer.synthesis`.

## [1.4.60] - 2026-08-06

### Added (2026-08-05) — `include_retracted` on `memory_search` (CORE-RETRACTED-RECALL-1)

- `memory_search` gains `include_retracted`, forwarded through both backends (local
  kwargs → core; remote → POST body — the same third forwarding point that made
  `include_superseded` a silent-drop risk).
- **The local hop was not actually working, for any of these params.** Tracing this one
  end to end found that `smartmemory_app.storage.search()` — the local backend's only
  path to core — forwards kwargs through an allowlist that drops unknown keys silently,
  and `include_superseded`, `as_of_date` and `as_of_strict` were all missing from it.
  So the PLAT-AUDITABLE-MEMORY-1 entry below claiming they were "forwarded through both
  backends" was true only of the remote half; in local mode an as-of audit request
  returned plain present-day results with no error. Fixed in `smartmemory` (wrapper)
  `40e6764` with a regression test covering all four params.
- **Agents no longer see withdrawn decisions by default.** This is the point of the
  change: a retracted decision has no replacement to redirect to, so an agent quoting
  one has no signal that it was killed. Pass `include_retracted=true` for audit views.

## [1.4.59] - 2026-08-04

### Added (2026-08-04) — as-of recall + memory_explain (PLAT-AUDITABLE-MEMORY-1 T10)

- `memory_search` gains `as_of_date` (ISO-8601 transaction-time travel) and
  `include_superseded`; forwarded through both backends (local kwargs →
  core; remote → POST body — the third forwarding point, a missed one is a
  silent param drop).
- New `memory_explain(memory_id)` tool, FREE tier by design: the single-call
  provenance answer (origin tier, version audit with chain hashes,
  supersession, lineage, decision provenance, chain verification).
  `chain_verified: null` is "nothing to verify", not a tamper warning.
  Backends: local → core `SmartMemory.explain`; remote →
  `GET /memory/{id}/explain` (404 = absence; other errors raise).
- No `audit_verify` MCP tool — the verify surface is enterprise-gated REST
  only (decision 10).

### Fixed

- **Three local-mode tools raised `AttributeError` on every call.**
  `LocalBackend.list_memories`, `.search_by_metadata` and `.clear_user_memories`
  delegated to `list_memories` / `search_by_metadata` / `clear_user_memories` on
  `smartmemory.SmartMemory` — **none of which exist** on the core facade (verified
  by sweeping all 28 delegations against it: 25 resolve, these 3 do not). So
  `memory_list`, `memory_search_by_metadata` and `memory_clear` were inert in local
  mode, and `memory_clear` in particular never cleared anything. `clear_user_memories`
  now calls core's `clear()`; the other two filter a `search("*")` scan, since core
  exposes no listing API (`get_all_items_debug()` returns a stats summary with
  *sample* items, not a page). Both log a WARNING when the local scan window is hit
  rather than presenting a possibly-truncated result as complete.

### Added

- **`memory_list` accepts `metadata_key` / `metadata_value`** (GRAPH-API-1l), the
  supported replacement for the deprecated `memory_search_by_metadata`. Nested keys
  use dot syntax (`profile.tier`). Previously `RemoteBackend.list_memories` accepted
  arbitrary `**kwargs` but forwarded only `limit`/`offset`, so filters passed by a
  caller were silently dropped and the result was an unfiltered list — wrong answers,
  no error. Both halves must be supplied together; a half-filter now raises locally
  with a clear message instead of taking an HTTP 422 round trip.
- Local metadata matching mirrors the service contract, including bool-is-not-int
  (`flag=1` must not match `flag=true`) — the same divergence guarded service-side,
  where Python's `True == 1` disagrees with type-aware FalkorDB.

## [1.4.57]

Tracks product version 1.4.57 (single-source lockstep with `smart-memory-core/VERSION`);
1.4.54-1.4.56 were core-only trains with no MCP change.

### Fixed

- **`memory_search_by_metadata` returned one blank memory and discarded every real
  hit (remote backend).** `RemoteBackend.search_by_metadata` wrapped the service's
  `{"items": [...], "count": N}` envelope as if it were a single item
  (`normalize_items([result])`). Because `normalize_item` reads every field with
  `.get()` and a default, the envelope did not raise — it normalized into one
  perfectly well-formed *empty* `MemoryResult`, so the tool reported exactly one
  contentless memory no matter how many matched. Same failure class as the
  CORE-RECALL-LINEAGE-1 envelope bug already guarded in `search()` directly above it.
  Now reads `items`, with the pre-GRAPH-API-1l bare-array shape still handled.
- **`top_k` was dropped on the same call**, silently pinning every remote
  metadata search to the service default of 25 results. Now forwarded as `limit`,
  clamped to the service's documented 1–200 range.

### Notes

- The bug survived because `test_search_by_metadata_returns_item_on_success` asserted
  a bare-item shape that `GET /memory/by-metadata` has never returned — the test was
  written against the code instead of the endpoint, so it stayed green while the path
  was broken in production. Corrected and expanded to four cases (envelope, empty
  envelope, `top_k`→`limit` forwarding incl. the 200 cap, legacy bare array).
- `/memory/by-metadata` is deprecated in favour of `/memory/list`'s `metadata_key`/
  `metadata_value` filters (GRAPH-API-1l), but migrating this caller is blocked on an
  unresolved item-**shape** difference (`/by-metadata` rows carry `superseded` /
  `superseded_by` plus synthesized content for code rows). Fixing the envelope here is
  independent of that migration.

## [1.4.53]

### Fixed

- **Tier tool-count expectations were stale** — `code_blame` and `code_read_transcript`
  (CORE-CODE-PROVENANCE-1 Phase 2c) were registered without bumping the counts, so PRO
  and PRO_PLUS asserted 62/93 against an actual 64/95. Counts corrected; the tools are
  legitimate, the test was behind. Nothing caught it because **`publish.yml` runs no
  pytest step** — these 24 test files only ever run locally.

### Notes

- The FREE-tier count test is **not hermetic**: `_clean_env` strips the two tier env vars
  but cannot reach the keyring/file credential store `tier.get_api_key()` also consults,
  so a logged-in dev machine sees 64 instead of 14. Documented in the test. Verified
  correct (14) in a clean container.
- **Tests are pinned to fastmcp 2.x internals.** `fastmcp>=2.0` is unpinned, and a fresh
  install now resolves 3.4.4, where the private `_tool_manager` the tests enumerate is
  gone — 44 tests fail on a clean install. The **package itself is unaffected**: no
  product code touches `_tool_manager`, and the server imports and registers fine on
  3.4.4. Test-only fragility; worth a follow-up.


All notable changes to the standalone `smart-memory-mcp` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## Historical lockstep version entries
### Changed (auto, lockstep) — track product version 1.4.51 (1.4.51)
- Version copied from the smartmemory-core release (single-source lockstep).

### Changed (auto, lockstep) — track product version 1.4.50 (1.4.50)
- Version copied from the smartmemory-core release (single-source lockstep).

### Changed (auto, lockstep) — track product version 1.4.49 (1.4.49)
- Version copied from the smartmemory-core release (single-source lockstep).

### Changed (auto, lockstep) — track product version 1.4.48 (1.4.48)
- Version copied from the smartmemory-core release (single-source lockstep).

### Changed (auto, lockstep) — track product version 1.4.47 (1.4.47)
- Version copied from the smartmemory-core release (single-source lockstep).

### Changed (auto, lockstep) — track product version 1.4.46 (1.4.46)
- Version copied from the smartmemory-core release (single-source lockstep).

### Fixed
- Remote-mode `memory_search` (and the recall built on it) always returned "No results": `RemoteBackend.search()` predated the CORE-RECALL-LINEAGE-1 `SearchResponse` envelope (`{"results": [...]}`) and silently emptied every dict response. It now unwraps the envelope; bare-array responses from pre-LINEAGE-1 services still work. Found live in DEMO-WALKTHROUGH-4 spike 0.10.
- `whoami` reported the env-default API URL (`api.smartmemory.ai`) and an empty team even when the resolved backend targeted a different service, and printed the "Backend:" line twice — it now reports the actual resolved backend.

### Changed (auto, lockstep) — track product version 1.4.45 (1.4.45)
- Version copied from the smartmemory-core release (single-source lockstep).

### Changed (auto, lockstep) — track product version 1.4.44 (1.4.44)
- Version copied from the smartmemory-core release (single-source lockstep).

### Changed (auto, lockstep) — track product version 1.4.44 (1.4.44)
- Version copied from the smartmemory-core release (single-source lockstep).

### Changed (auto, lockstep) — track product version 1.4.43 (1.4.43)
- Version copied from the smartmemory-core release (single-source lockstep).

### Changed (auto, lockstep) — track product version 1.4.42 (1.4.42)
- Version copied from the smartmemory-core release (single-source lockstep).

### Changed (auto, lockstep) — track product version 1.4.41 (1.4.41)
- Version copied from the smartmemory-core release (single-source lockstep).

### Changed (auto, lockstep) — track product version 1.4.40 (1.4.40)
- Version copied from the smartmemory-core release (single-source lockstep).

### Changed (auto, lockstep) — track product version 1.4.39 (1.4.39)
- Version copied from the smartmemory-core release (single-source lockstep).


### Added (CORE-CODE-PROVENANCE-1 Phase 2c, 2026-06-23) — `code_read_transcript` tool + `code_blame` chaining
- New `code_read_transcript` MCP tool (`tools/code_tools.py`, local-backend only): the *read* half of the
  blame→read chain. Given a `code_blame` match's read handle, renders a centered window of the authoring
  Claude Code / Codex transcript (delegates to `SmartMemory.read_transcript_centered` via a new
  `LocalBackend.read_transcript_centered` passthrough). For live CC it accepts `file` + `norm_hash` to locate
  the authoring edit by content hash; `next_line`/`prev_line` page directionally.
- **`code_blame` now emits a copyable read handle** per match — a ready-to-paste `code_read_transcript(...)`
  call carrying `line_no` (Codex / CC-import) or `file`+`norm_hash` (live CC) — so the two tools chain.
- **Remote-path wording corrected:** both `code_blame` and `code_read_transcript` now say the hosted REST
  surface is *parked* (it is, as of 2c) rather than "the REST surface is Phase 2c" (which implied it was
  coming). The capability is local-only.

### Added (CORE-CODE-PROVENANCE-1 Phase 2b, 2026-06-22) — `code_blame` tool
- PRO-tier `code_blame` MCP tool (`tools/code_tools.py`): given a git commit (or file + line) in a local repo, returns the Claude Code / Codex session whose edits structurally authored that code, by a typed query over the persisted `code_provenance` rows (no transcript re-scan). Renders the authoring session(s) with method/coverage/survival and flags repo-unconfirmed leads. Local-backend only — a `LocalBackend.blame_code` passthrough delegates to the in-process lite `SmartMemory.blame_code`; the remote path returns a local-only/parked message (updated in Phase 2c — see above). `git_error` maps to a graceful string.

### Added (CORE-RECALL-CENTERED-1 Phase 2, IDEA-441, 2026-06-22) — `read_around` tool
- FREE-tier `read_around` MCP tool (`tools/memory_tools.py`) forwarding to `backend.read_around` (local + remote backends): given a matched conversation-chunk `item_id`, returns the char-budgeted centered window of the surrounding chunks plus a continue-cursor. Also corrected the pre-existing-stale PRO/PRO_PLUS tier-count assertions in `tests/test_tier_registration.py` to the true `read_around`-inclusive counts (FREE 13→14, PRO 58→62, PRO_PLUS 89→93; the +3 beyond read_around was prior committed drift).

### Changed (DIST-LITE-QUIET-1, 2026-06-07) — local writes carry a real origin
- `LocalBackend.add` tags writes `mcp:memory_add` and `LocalBackend.ingest` tags writes
  `mcp:memory_ingest` (the `/remember` skill surface), so local MCP memories land as tier-2
  recall+search-visible user content instead of `origin='unknown'` (tier 4, hidden). A
  caller-supplied origin (e.g. an importer) is preserved; the `origin` convenience key is
  not leaked into stored metadata.

### Added (CORE-GRAPH-ALIAS-DISAMBIG-1, 2026-06-03) — `disambiguate` arg (0.2.4)
- `memory_resolve_aliases(dry_run=False, disambiguate=False)` threads the opt-in collision-disambiguation
  flag (default off) through both the REST and local-backend paths; the summary notes how many collisions
  were recovered. Contract: `docs/features/CORE-GRAPH-ALIAS-DISAMBIG-1/disambiguate-contract.json`.

### Added (CORE-GRAPH-ALIAS-RESOLVE-2 B2, 2026-06-02)

- **`memory_resolve_aliases(dry_run=False)`** (PRO tier) — graph-maintenance tool that consolidates fragmented single-token entity aliases ("Hudson") into their multi-token canonical ("Rock Hudson") over the COMPLETE workspace graph, redirecting the alias's edges onto the canonical and abstaining on collisions. Run after a bulk ingest, when the full ambiguity picture is present. New module `smartmemory_mcp/tools/graph_tools.py`, registered in the PRO block of `_register_tools()`. Dispatch mirrors `code_tools` exactly: REMOTE (`hasattr(backend, "request")`) POSTs `/memory/graph/resolve-aliases` with `dry_run` as a **query parameter** (`?dry_run=true`, lowercase string per the `clear_user_memories` `nuclear` precedent); LOCAL calls `backend._mem.resolve_aliases(dry_run=...)` on the real SmartMemory (never the MCP wrapper, never passing `workspace_id` — scope derives from auth) and consumes `AliasResolveReport.to_dict()`. Returns an agent-readable summary (resolved / abstained / redirected-edges / ambiguous list); a dry run is clearly flagged as a no-change preview. Forcing-function tests in `tests/test_graph_tools_local_backend.py` (6) cover both branches, the dry-run preview wording, the no-`_mem` refusal, and the error-dict path. PRO tier count 57→58, PRO+ 88→89 (`tests/test_tier_registration.py`). Contract: `smart-memory-docs/docs/features/CORE-GRAPH-ALIAS-RESOLVE-2/resolve-aliases-contract.json`. Bump 0.2.3.

### Fixed (bug-hunt 2026-06-02) — managed-type & evaluation tools passed the wrong object in local mode
- **CRITICAL — decision tools silently corrupted data in local mode.** All 10 `decision_*`
  tools built `DecisionManager`/`DecisionQueries` from the MCP backend *wrapper*. The managed
  framework then called `LocalBackend.add(memory_item)` — signature `add(content: str, ...)` —
  so the `MemoryItem` was received as `content` and re-wrapped: decision_type/confidence/
  rationale/item_id discarded, stored as a semantic node, unreadable afterward, while the tool
  reported success. Now resolve the real SmartMemory via `backend._mem` (new `_local_sm` helper);
  in remote mode (no `_mem`) refuse with a clear message instead of corrupting data.
- **`agent_evaluation_get` always returned None.** It passed the wrapper to `get_evaluation`,
  which reads from the graph the wrapper doesn't expose. Now passes `backend._mem`; remote mode
  returns None without a client-side read (follow-on).
- Forcing-function tests: `tests/test_decision_tools_local_backend.py` (3) and an updated
  `tests/test_agent_evaluation_get_contract.py` assert the SmartMemory (`backend._mem`) is used,
  not the wrapper, and that remote mode refuses/returns-None rather than corrupting. Bump 0.2.2.

### Added (CORE-ADHERENCE-1, 2026-05-29)

- **`memory_get_violation_patterns(rule_id?, rule_type="feedback", memory_dir?)`** (PRO tier) — returns the `## Detection patterns` catalog parsed from local `{rule_type}_*.md` rule files via `smartmemory.adherence.load_rule_patterns`. Filesystem-backed (resolves `memory_dir` arg → `SMARTMEMORY_RULES_DIR` env); unlike `pattern_query`/`pattern_get`/`pattern_list` it does **not** read the graph backend. Harnesses fetch this once per session to run their own pre-response adherence check. A missing/invalid directory returns a path-specific explanatory string, never a silently-empty list.

### Added (PLAT-PRE-PUSH-1, 2026-05-10)

- **`scripts/hooks/pre-push`** — git pre-push hook that validates cross-repo Python imports against `origin/main` of sibling repos (`smart-memory-common`, `smart-memory-core`). Same hook code as `smart-memory-service` (vendored). Catches imports referencing symbols not yet on origin of the sibling.
- **`scripts/install-git-hooks.sh`** — idempotent symlink installer.

### Added (RECALL-CITATIONS-1, 2026-05-10)

- **`memory_recall` and `memory_search` accept `cite=True`** — when set, return a structured payload `{items, citations, footnote_block}` (recall also returns `session_id`) instead of the legacy formatted string. `footnote_block` is a markdown-footnote block ready for the consuming agent (Claude Code, Cursor, Codex) to paste verbatim into its reply, allowing inline `[^1]`/`[^2]`/`[^3]` references to SmartMemory items. Default shape (string output) unchanged when `cite=False`. Empty result set with `cite=True` returns `citations: []` and `footnote_block: ""` rather than omitting the fields, so consumers can distinguish "no results" from "no citations requested".

### Added

- **CORE-ADHERENCE-1 (substrate half): read-only adherence pattern tools.** New module `smartmemory_mcp/tools/pattern_tools.py` registers three tools at PRO tier:
  - `pattern_query(scope?, severity?, free_text?, limit=100)` — conjunctive filter over the active catalog. Scope and free_text are case-insensitive substring matches; severity is one of `info|warn|error`.
  - `pattern_get(pattern_id)` — returns the Pattern dict or `null`.
  - `pattern_list(limit=200)` — every active pattern (no filters).
  Write-side is intentionally REST-only at `/memory/patterns` — agents shouldn't mutate the rule catalog they're being held to. Compose's `COMP-POLICY-CHECK` is the first MCP consumer of this surface.
- **CORE-EXPERTISE-1 Phase 1: `decision_create` accepts `rejected_alternatives`, `rationale`, `constraints`.** New optional kwargs on the `decision_create` MCP tool in `smartmemory_mcp/tools/decision_tools.py`. Forwards to `DecisionManager.create()`. Feature folder: `smart-memory-docs/docs/features/CORE-EXPERTISE-1/phase-1-decision-schema/`.
- **CORE-CRUD-UPDATE-1: `memory_update` MCP tool exposes `properties` and `write_mode`.** Signature extended: `memory_update(item_id, content?, metadata?, properties?, write_mode?)`. Advanced callers can now do direct node-property updates (not just content/metadata conveniences) and control merge-vs-replace write semantics. LocalBackend routes through `SmartMemory.update_properties()`; RemoteBackend forwards all new fields to `PUT /memory/{item_id}`. Contract: `smart-memory-docs/docs/features/CORE-CRUD-UPDATE-1/update-contract.json`.

### Changed — BREAKING

- **CORE-MEMORY-DYNAMICS-1 M1b-fixup (2026-04-20):** `commit_working_to_episodic` + `commit_working_to_procedural` protocol methods + implementations removed from `smartmemory_mcp/backends/interface.py`, `local.py`, `remote.py` — the underlying core façades were deleted in M1b, making these stubs AttributeError traps. `memory_distill` tool also corrected to write `memory_type="pending"` (prev still wrote `"working"`). Test fixture updates in `tests/test_normalize.py`, `tests/test_confidence_display.py`, `tests/test_stale_display.py`. Commits `75a54d5`.
- **CORE-MEMORY-DYNAMICS-1 M1b: `working` → `pending` rename.** Standalone MCP consumers follow the core rename: `_LEGACY_RECALL_TYPE_SCOPE` in `smartmemory_mcp/tools/memory_tools.py` updated to `{"pending"}` (regression test against the service repo's scope also updated). `evolution_dream` tool becomes a no-op with deprecation notice — the underlying `commit_working_to_*` façade was removed in core. `evolution_status` now counts `memory_type="pending"` items and reports `"Pending memory items (formerly 'working')"`.

### Added

- **CORE-MEMORY-DYNAMICS-1 M1a: `get_working_context` MCP tool + `memory_recall` deprecated shim.** Mirrors the service repo's migration (`smart-memory-service` Tasks 5.2 + 5.3) but composes directly against `backend.search` since the standalone has no `SmartMemory` instance. New `_build_working_context(backend, session_id, query, k, max_tokens, strategy)` helper produces contract-shape response per `smart-memory-docs/docs/features/CORE-MEMORY-DYNAMICS-1/context-api-contract.json` (items with `score_breakdown`, `strategy_used="fast:recency"` literal, `tokens_used` with `max(1, len//4)` estimator, `BudgetTooSmall` when smallest item > `max_tokens`). New `get_working_context` MCP tool validates `k` in 1..100 and calls the helper. `memory_recall` becomes a deprecated shim: preserves the native `backend.recall()` fast path when present and `session_id` is None; otherwise delegates to `_build_working_context` with 10× over-fetch clamped to 100, applies **legacy-scope post-filter** via module-level `_LEGACY_RECALL_TYPE_SCOPE = {"working"}` (derived from pre-shim body at `smartmemory_mcp/tools/memory_tools.py:241`, asserted identical to the service repo by a regression test), then applies the original per-session `metadata.conversation_id`/`session_id` filter before `_format_recall`. One-shot `DeprecationWarning` logged per process. Standalone does not compose anchors (no `AnchorQueries`). 13 unit tests cover contract shape, exact-fit budget, empty/`None` search results, scope-filter correctness, deprecation-once, session filtering, and the scope-match regression against the service repo. Design/plan/report: `smart-memory-docs/docs/features/CORE-MEMORY-DYNAMICS-1/`.
