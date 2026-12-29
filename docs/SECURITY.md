# Datalyze AI — Security Model & Controls

## Authentication & Password Security

- **Password Hashing:** Passwords are salted and hashed with `bcrypt` via `passlib`.
- **JWT Tokens:** Signed with `HS256` using a mandatory environment-configured `SECRET_KEY`. Startup fails fast if `SECRET_KEY` is missing or matches known weak placeholders.
- **Expiration & Validation:** Signature, expiration (`ACCESS_TOKEN_EXPIRE_MINUTES`), and user identity are validated on every protected request.
- **Atomic Registration:** Public registration ignores client-supplied `role` or `workspace_id`, atomically provisioning a new user, private workspace, and `owner` membership.

## Role-Based Access Control (RBAC)

Authorization is enforced server-side (`backend/app/api/deps.py`) using a deny-by-default membership model:

| Capability | Owner | Admin | Analyst | Viewer |
|---|:---:|:---:|:---:|:---:|
| View datasets, dashboards, drift history, insights & download reports | ✓ | ✓ | ✓ | ✓ |
| Upload/clean datasets, clone templates, manage widgets & reports | ✓ | ✓ | ✓ | ✗ |
| Run forecasting, clustering & AI narratives | ✓ | ✓ | ✓ | ✗ |
| Manage email digest integrations & send digests | ✓ | ✓ | ✗ | ✗ |
| Invite/remove members, change roles, rename workspace | ✓ | ✓ | ✗ | ✗ |
| Transfer ownership or delete workspace | ✓ | ✗ | ✗ | ✗ |

- The last `owner` of a workspace cannot be accidentally demoted or removed.
- Invitations use cryptographically secure, expiring, single-use tokens stored as hashes and bound to the intended workspace, email, and role.

## Multi-Tenant Workspace Isolation

- All tenant-owned queries filter strictly by both resource identifier and server-verified `workspace_id` membership.
- Cross-workspace resource probes return `404 Not Found` to avoid leaking resource existence.
- Public unauthenticated report sharing endpoints are permanently disabled (`410 Gone`), preventing unauthenticated report exposure while preserving historical table integrity.

## Upload Validation & Path Traversal Protection

- Enforces allowed extensions (`.csv`, `.xlsx`, `.xls`, `.json`), non-empty checks, magic-byte/archive content verification, and configurable `MAX_UPLOAD_SIZE_MB`.
- Filenames are sanitized across POSIX and Windows separators (`backend/app/core/storage.py`).
- Every resolved file path passes `ensure_within_dir()` so reads, writes, and deletes cannot escape `STORAGE_DIR` or cross workspace folders.
- Excel exports sanitize formula-injection prefixes (`=`, `+`, `-`, `@`, etc.) via `excel_safety.py`.

## WebSocket Security

- Short-lived (`30s`), single-use opaque tickets are issued via authenticated `POST /api/v1/ws/ticket` so JWTs never appear in WebSocket URLs or server logs.
- Connections validate `Origin` against `ALLOWED_ORIGINS` and derive user identity and role server-side.
- Write events (`SLIDER_TICK`, `PIN_COMMENT`) require `analyst`, `admin`, or `owner` permissions.

## AI Grounding & Privacy Boundaries

- Dataset contents and user queries are treated as untrusted input.
- External Groq Cloud API calls receive **scoped analytics context** only: column schema metadata, bounded chat history (up to 6 messages), and verified backend aggregates/limitations—never full raw dataset dumps or credentials.
- Every LLM-proposed analytical intent passes a strict server-side allowlist (aggregations, operators, column existence, type compatibility) before execution on Pandas/NumPy.
- LLM output is never executed as SQL, Python, shell commands, or filesystem operations.
- Frontend Markdown rendering (`SafeMarkdown`) avoids `dangerouslySetInnerHTML`.
- Interactive offline HTML dashboard exports serialize payloads safely and include no API keys, JWTs, or unrelated workspace data; users receive an explicit notice before downloading.

## Rate Limiting, Audit Logging & Secret Redaction

- Authentication endpoints, invitation acceptance, and legacy disabled public share routes apply rate limiting (`backend/app/core/rate_limit.py`).
- Audit middleware logs actor email, workspace ID, action, and HTTP status for dataset, report, and integration routes.
- Global log redaction filters strip bearer tokens, WS tickets, query secrets, API keys, and passwords from logs. `/reports/public/` tokens are always redacted as `[redacted]`.
- Unhandled server exceptions return a generic `500 Internal server error.` without leaking tracebacks or internal paths.

## External Service Controls

- **Gmail SMTP:** Enforces verified TLS (`SMTP_SSL` on `:465` or required `STARTTLS` on `:587`); stored credentials are never returned by API endpoints.
- **Legacy Webhook SSRF Guard:** Backend validation for legacy `SLACK` webhook records blocks insecure HTTP, loopback (`localhost`/`127.0.0.1`), and link-local/metadata (`169.254.169.254`) targets.

## Credential Management

- Secrets live strictly in local `backend/.env` (excluded by `.gitignore`); `backend/.env.example` holds sanitized placeholders only.
- Automated secret scanning of tracked files and Git history confirmed zero committed API keys, private keys, `.env` files, or `.db` files.

## Known Security Limitations

- Rate limiting and WebSocket ticket storage are currently in-memory; multi-worker deployments should back both with Redis or another shared store.
- Live PostgreSQL security/isolation testing has not yet been run outside SQLite.
- `python-jose` emits upstream `datetime.utcnow()` deprecation warnings under Python 3.12 (no functional impact currently).
