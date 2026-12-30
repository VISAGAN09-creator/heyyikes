# Local M2 contract
GET /healthz reports process health. GET /readyz checks local schema and returns 503 when unavailable. GET /api/v1/overview returns the authenticated fictional subject's INR cash movement for December 2026, source rows, window and coverage. An unfinished seed job returns 503. All values are signed integer paise serialized as decimal strings. Net movement is the sum of fixture credits and debits. Evidence IDs are fixture identifiers. The console issues the identity. All /api/v1 routes require an Authorization bearer token. /openapi.json describes the actual typed responses.

| Route under /api/v1 | Result |
|---|---|
| GET /me | Verified subject and Unix expiry in seconds |
| DELETE /session | Revoke the current token, 204 |
| GET /accounts, /statements, /transactions, /jobs, /agent/conversations | Bounded synthetic records for the caller. Append /{id} for detail |
| GET /statements/{id}/document | Authorized PDF attachment with checksum verification |
| GET /export | Consistent JSON snapshot of the caller's five fixture collections. Originals use the document route |
| DELETE /agent/conversations/{id} | Requires JSON body with confirm set to true. Deletes the owned fixture conversation and returns 204 |

Missing, malformed, unknown, expired and revoked credentials receive 401. An absent or foreign record returns 404. A missing or damaged owned original returns 503. Private responses use Cache-Control: private, no-store. File keys, tokens and session digests are excluded from exports. Statement ingestion, account deletion, shared-source deletion and paginated production data remain later gates.
