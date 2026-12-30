# Local fixture schema and cloud mapping

## Implemented local schema (v2)

The v1 users, jobs and ledger tables retain their IDs, rows and job completion state. A single SQLite write transaction adds these tables and the ledger(owner,id) index.

| Table | Local key and contents |
|---|---|
| sessions | Token digest primary key, owner foreign key, Unix expiry. Issuing another session prunes expired rows. Sign-out deletes only the presented digest. |
| accounts | Composite (owner,id) primary key and currency. |
| statements | Composite (owner,id), composite foreign key to accounts, unique (owner,object_key), SHA-256 checksum. Public ID and private key are independent random values. |
| conversations | Composite (owner,id) and synthetic title. Explicitly confirmed deletion persists through migration replay. |

Each fixture user has one local account, one original and one seed job. Migration commits the object metadata before atomically publishing reproducible PDF bytes in the owner directory. Replaying migration fills missing fixture files and refuses existing files with incorrect checksums. Ownership is resolved before a file read. Ledger totals remain exact decimal strings in JSON. The M3 schema must support many accounts, periods and source statements per owner.

The documented Data Store schema includes 8-byte BigInt, Date, Var Char and generated ROWID. IsUnique applies to individual columns. Search Index implements full-text search. The documented SELECT limit is 300 rows per request, with LIMIT offset/count for pagination. Require a stable ordering and test changes between pages before relying on this for exports. [Columns](https://docs.catalyst.zoho.com/en/cloud-scale/help/data-store/columns/) · [ZCQL pagination](https://docs.catalyst.zoho.com/en/faq/cloud-scale/datastore-zcql/)

SQLite schema version 1 contains users, fictional ledger rows and fixture jobs. Each row has a subject. Generate both fixture jobs once, atomically materialize the fixture rows and finish their job in one short write transaction. A process exit rolls back unfinished work. Keep this short transaction limited to built-in fixtures. M3 document work needs leases and idempotent commit markers outside OCR execution.
For M2 plan owner-indexed accounts, batches, statements, jobs, transactions, many-to-many source evidence and audit corrections. Keep immutable page/row evidence and raw narration separate from editable classification. Store ISO currency and exact minor units. Return money and IDs as strings. Separate approved rows from review rows. Future tables for usage, scoped merchant rules, transfers, conversations and preferences inherit the same owner.
Catalyst schema is pending an approved development proof: verify BIGINT range and SDK serialization, unique-column support versus owner-scoped composite constraints, index availability, foreign keys and table scopes. Page over stable keys within ZCQL limits. Prove competing claims, replay and partial commits before selecting a transaction or staged commit-marker design. Never translate SQLite DDL directly into Data Store.
For migrations snapshot synthetic state with services stopped, test migration and restore in a separate volume, retain prior image/volume until acceptance. Refuse unknown schema versions. Cloud migrations require explicit target approval and a tested backup restore.
