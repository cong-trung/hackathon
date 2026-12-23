# Chat Tab (SOPMOD / NYRA, `/chat`)

## Abstract

SOPMOD is an AI assistant grounded in the current data files. The backend builds a compact data
snapshot plus per-question keyword retrieval, then sends it to the NYRA client. Chat requires
`NYRA_API_KEY` and the `nyra-services` package; without them the feature is unavailable.

## 1. Purpose & Scope

- In scope: `/chat` UI, `/chat` endpoint, context snapshot, retrieval, suggested prompts.
- Out of scope: the data being summarized; see the tab docs.

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Route | `/chat` |
| Page | `hackathon-frontend/src/client/features/chatbot/pages/ChatBotPage.jsx` |
| Client slice | `hackathon-frontend/src/client/app/api/chatApi.js` |
| Proxy | `hackathon-frontend/src/server/routes/api/chat.js`, `services/chatService.js` |
| FastAPI | `app/routers/chat.py`; `services/chat_service.py`, `chat_context.py`, `chat_retrieval.py` |
| Config | `NYRA_API_KEY`, `NYRA_CHAT_MODEL` (default `deepseek-v4.1-flash`) |
| Screenshot | `docs/screenshots/24-chat-overview.png` |

## 3. Method & Data Flow

1. UI posts `{message}` to `/api/chat`.
2. Express forwards to FastAPI `POST /chat`.
3. `chat_context.py` injects a cached compact snapshot (modules, solutions, PdO, View 2,
   submissions, XRB).
4. `chat_retrieval.py` performs keyword retrieval per question and adds a `RELEVANT DATA` block;
   module tokens only boost already-matched rows.
5. `chat_service.get_nyra_client()` calls the NYRA API and returns the answer.
6. UI renders the transcript and supports `Stop loading`.

## 4. Procedure (Ordered Steps to Change This)

1. Change system prompt or client wiring in `chat_service.py`.
2. Change what is summarized in `chat_context.py` (keep it compact and cached).
3. Change retrieval rules in `chat_retrieval.py`; test with a question that should not match.
4. Update the router payload and the Express proxy if the shape changes.
5. Update the UI only for presentation changes.
6. Update this doc.

## 5. Verification & Quality Gate

- `GET /chat/health` on FastAPI reports readiness.
- Ask "How many action items are there?" and compare with
  `View2/PYPCS_ActionItems.csv` row count.
- Frontend gates.

## 6. Known Limitations & Failure Modes

- `GET /chat/health` has no Express proxy route, so the browser cannot call it.
- No `NYRA_API_KEY` or missing `nyra-services` => chat endpoint unavailable.
- Answers can lag the files by a few minutes because the snapshot is cached.
- Typical response latency is 10-15 seconds; do not treat that as a hang.
- Chat is not a mutation surface; it never writes data.

## 7. References

- [Build and run](01-build-and-run.md)
- [Proxy contract](03-proxy-contract.md)
- [Docs index](00-master.md)

