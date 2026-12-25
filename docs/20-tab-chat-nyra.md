# Chat Tab (SOPMOD / NYRA, `/chat`)

## Abstract

SOPMOD is a read-only AI assistant grounded in the current data files. Each question goes through
a deterministic intent router, an optional exact analytics step (COMPUTED RESULTS), and the NYRA
gateway (deepseek-v4.1-flash.). The response carries deterministic citations, follow-up chips and
(where relevant) an owner handoff. Chat requires `NYRA_API_KEY` and the `nyra-services` package.

## 1. Purpose & Scope

- In scope: `/chat` UI, `POST /chat`, `GET /chat/health`, intent routing, analytics, snapshot,
  retrieval, citations/follow-ups/handoff, telemetry.
- Out of scope: the data being summarized; see the tab docs. Chat never writes domain data.

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Route | `/chat` |
| Page | `hackathon-frontend/src/client/features/chatbot/pages/ChatBotPage.jsx` |
| Client slice | `hackathon-frontend/src/client/app/api/chatApi.js` (`sendChatMessage`, `getChatHealth`) |
| Proxy | `hackathon-frontend/src/server/routes/api/chat.js`, `services/chatService.js` |
| FastAPI | `app/routers/chat.py`; `app/models/chat.py` |
| Router | `app/services/chat_router.py` (deterministic intents, sticky entities, boundary replies, fallback ladder) |
| Ranking | `app/services/chat_bm25.py` (BM25F index, query-time bilingual synonyms) |
| Analytics | `app/services/chat_analytics.py` (Product 360, exact queries, my queue) |
| Context | `app/services/chat_context.py`, `chat_retrieval.py`, `chat_service.py`, `chat_telemetry.py` |
| Tests | `tests/test_chat_retrieval.py`, `test_chat_context.py`, `test_chat_router.py`, `test_chat_golden.py`, `test_chat_analytics.py` |
| Live eval | `hackathon-backend/scripts/eval_chat_live.py` (opt-in, not collected by pytest) |
| Config | `NYRA_API_KEY`, `NYRA_CHAT_MODEL` (default `deepseek-v4.1-flash`), `QUALITY_MATRIX_CHAT_TELEMETRY_FILE` |
| Screenshot | `docs/screenshots/24-chat-overview.png` |

## 3. Method & Data Flow

1. UI posts `{message, history}` to `/api/chat`; Express forwards to FastAPI `POST /chat`.
2. `chat_router.route_question(message, history, user)` (rules only, no LLM) returns a `RoutePlan`:
   named intent, confidence, analytics function, entities, fallback tier. Sticky entities
   (`extract_sticky_entities`) resolve the active product/module/#nbr from the message, else
   from the last three user turns (explicit product pivots reset them; `all/overall/tất cả`
   clear them); the router passes `prodgroup3` into analytics params only when set.
   - Boundary intents answer immediately with **0 NYRA calls**: `mutation_redirect` (edit/submit/
     approve/delete requests - chat is read-only) and `out_of_scope` (first turn with no domain term).
   - Analytics intents run one read-only function in `chat_analytics.py`; its output is injected as
     a `COMPUTED RESULTS (exact - quote verbatim)` block.
   - `open_retrieval` falls back to the snapshot + retrieval path; after a previous clarify question
     ending in `?`, a second low-signal turn escalates instead of looping.
   - Follow-ups such as "What about its View 3 status?" stay product-scoped via the sticky entity.
3. `chat_analytics` (deterministic, read-only, cached by `(mtime_ns, size)`): `get_product_360`
   (active/superseded submissions via `previous_id`, ME review, general info, View 3 completion,
   owners), `query_submissions`, `query_action_items`, `query_solutions`, `query_view3_matrix`
   (reuses `get_product_action_matrix_page`), `query_due_submissions` (reuses
   `find_due_submissions`), `query_xrb`, `get_my_work_queue` (pdo_owner emails). Each returns an
   `AnalyticsResult(summary, citations, followups, owners)`.
4. `chat_retrieval.retrieve_relevant_data(message, history, sticky)` ranks rows with BM25F
   (`chat_bm25.py`): field weights per section, Lucene non-negative IDF, query-time synonym
   expansion at 0.55x (nogo<->n-reviewed, completion<->decision, waiting_me<->me_review,
   xrb<->excursion). Every card is `[source: <file> | id: <id>]`; superseded tickets
   (`previous_id` chain) are down-ranked and tagged `[SUPERSEDED]` unless the question mentions
   revision/history; the bundle also returns citations that the router merges with the analytics
   citations (`_merge_citations`, dedupe by source+id, cap 8). Tables/indexes are cached by
   `(mtime_ns, size)` fingerprints.
5. `chat_service.build_system_prompt` frames every data block in `<untrusted_data>` tags, adds
   `Today's date (UTC)`, and keeps the grounding rules: quote computed numbers, cite records with
   inline tags `[PYPCS <id>]` / `[View2 #<nbr>]` / `[View3 <product>]`.
6. NYRA call: `client.chat.completions.create(model, messages, temperature=0.1)` (plain-call
   fallback on `TypeError`). Response: `answer` plus deterministic `intent`, `fallback_tier`,
   `citations`, `followups`, `handoff` (`owners`, `route`, `context_summary`).
7. `chat_telemetry.log_turn` appends one JSONL record per turn (intent, confidence, fallback tier,
   sticky_source,
   nyra_called, citation count, latency, role) to the OS temp dir (override with
   `QUALITY_MATRIX_CHAT_TELEMETRY_FILE`). `python -m app.services.chat_telemetry` prints a summary.
8. UI renders citation pills (deep links), follow-up chips, a handoff card, an honest read-only
   greeting, and sends history without the greeting message. The thread persists per user in
   `localStorage` (`qm_chat_thread_v1:<username>`) with a Clear chat button, quick prompts depend
   on the role (ME / TI / admin / viewer), and a readiness banner appears when
   `GET /api/chat/health` reports NYRA is not configured. `ChatBotPage` follows `useTheme()`:
   Intel Light switches Ant Design to `defaultAlgorithm` with an Intel-blue header and light
   bubbles/cards, while Midnight and Intel Dark keep the navy/gold palette; the greeting constant
   is declared before its message object to avoid a TDZ crash.

### Intent table (deterministic)

| Intent group | Intents | Path |
| --- | --- | --- |
| Analytical | `product_360`, `count_group`, `due_timeline`, `me_review_queue`, `view3_completion`, `my_queue`, `xrb_analytics` | analytics -> NYRA |
| Descriptive | `record_lookup`, `open_retrieval` | retrieval -> NYRA |
| Boundary | `mutation_redirect`, `out_of_scope`, `fallback` (escalate) | canned reply, no NYRA |

Fallback ladder: `clarify` (question) -> `suggest_intents` (chips) -> `resource_handoff` (tab / owner)
-> `escalate` (one round maximum, never loop).

## 4. Procedure (Ordered Steps to Change This)

1. Change prompt/client wiring in `chat_service.py`; keep data inside `<untrusted_data>`.
2. Change routing rules in `chat_router.py` and update `tests/test_chat_golden.py`.
3. Change analytic functions in `chat_analytics.py`; add temp-CSV tests in
   `tests/test_chat_analytics.py` (keep the schema-drift test passing).
4. Change the snapshot in `chat_context.py`; add new CSVs to `_tracked_paths()`.
5. Change retrieval rules in `chat_retrieval.py`; extend `tests/test_chat_retrieval.py`.
6. Update the router payload and the Express proxy if the shape changes; `GET /chat/health` is
   proxied at `/api/chat/health` and exposed as `chatApi.getChatHealth`.
7. Update this doc.

## 5. Verification & Quality Gate

- `pytest tests/test_chat_*.py` from `hackathon-backend` (retrieval, context, router, golden, analytics).
- `python scripts/eval_chat_live.py --mode direct` (opt-in live NYRA accuracy + latency report).
- `GET /api/chat/health` reports readiness.
- Ask "What is the status of ADLS601?" (Product 360 + citations + handoff), "What is action item #16?",
  "List the HDMx action items" (module-only), and a follow-up ("what is its status?").
- Boundary: "delete submission X" and "tell me a joke" must answer in <50 ms with `model=router`.
- Frontend `npx eslint` + `npx vite build`.

## 6. Known Limitations & Failure Modes

- No `NYRA_API_KEY` or missing `nyra-services` => LLM intents unavailable (boundary replies still work).
- The router is rules-based: synonyms outside `DOMAIN_HINTS`/INTENT patterns fall back to
  open retrieval; the golden table is the regression net.
- XRB.csv is optional; the XRB path keeps a 1 h TTL and a background build (snapshot), and
  `query_xrb` reads the file directly when present.
- Retrieval is lexical BM25F only (no embeddings); synonyms cover the mapping table in
  `chat_bm25.py`; follow-up carry-over uses the last three user turns.
- Chat is not a mutation surface; it never writes domain data (telemetry goes to the OS temp dir).
- Typical NYRA latency is 3-15 s; boundary replies do not call NYRA.

## 7. Maintenance Loop (monthly, ~30 min)

1. Run `python -m app.services.chat_telemetry` and note per-intent share, fallback rate
   (target < 15% per intent) and escalation rate.
2. Promote the top 3-5 real zero-hit/miss questions into `tests/test_chat_golden.py`.
3. Refresh the prompt column list in `chat_service.py` and the schema-drift test when CSV headers change.
4. Keep named-intent coverage >= 80% of observed questions (within the 70-90% guideline).

## 8. References

- [Build and run](01-build-and-run.md)
- [Proxy contract](03-proxy-contract.md)
- [Quality gates](02-quality-gates.md)
- [Docs index](00-master.md)
