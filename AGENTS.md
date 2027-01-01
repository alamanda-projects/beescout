# BeeScout — Agent Guardrails

> This file is the **technical guardrail for every AI agent (and developer)** working on this codebase, whatever tool or model they use.
> `CLAUDE.md` only imports this file. Add shared rules here, never there.
> It contains conventions, gotchas, and rules-of-thumb that prevent common mistakes.
> It does **not** explain what BeeScout is or who it's for — see the docs below for that.

## Where to find the rest

| Looking for... | Read this |
|---|---|
| What BeeScout does, stack, repo layout | [README.md](README.md) |
| Local setup & environment variables | [getting-started.md](getting-started.md), [.env.example](.env.example) |
| Deploy ke production + checklist go-live | [docs/deploy-production.md](docs/deploy-production.md) |
| Who BeeScout is built for (4 personas) | [docs/personas.md](docs/personas.md) |
| Business ↔ technical term mapping | [docs/glossary.md](docs/glossary.md) |
| How to contribute (incl. AI usage policy) | [CONTRIBUTING.md](CONTRIBUTING.md) |
| Who decides what, how to become a maintainer | [GOVERNANCE.md](GOVERNANCE.md) |
| Reporting vulnerabilities | [SECURITY.md](SECURITY.md) |
| Canonical data contract schema | [data-contract/examples/full.yaml](data-contract/examples/full.yaml) |
| API reference (Postman Collection) | [docs/api/](docs/api/) |
| Approval workflow, rule catalog, YAML import | [docs/](docs/) |

When you need user-facing personas (Pak Bambang/Bu Retno/Mas Dimas/Mbak Indah), reference `docs/personas.md` rather than re-deriving them.

---

## Skills

Step-by-step workflows live in [`.claude/skills/`](.claude/skills/). Claude Code and OpenCode discover them automatically. With any other agent, open the matching `SKILL.md` and follow it.

| When | Skill |
|---|---|
| Working on an issue end to end | `resolve-issue` |
| Deciding what to work on next | `triage-issues` |
| Opening a PR | `prepare-pr` |
| Cleaning up after a merge | `cleanup-branches` |
| The work needs more than one PR | `beescout-planning-and-task-breakdown` |
| High-stakes decisions only: access, migration, schema, irreversible | `beescout-doubt-driven-development` |

The rest of the work — specs, TDD, debugging, security, migrations, review, and release — lives in the rules below and in [docs/sdlc.md](docs/sdlc.md) and [docs/release.md](docs/release.md).

**Precedence when instructions disagree**: this file, then the four BeeScout workflow skills, then the two retained `beescout-*` skills (`beescout-planning-and-task-breakdown` and `beescout-doubt-driven-development`). The `beescout-*` skills are adapted copies of [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills); only the upstream skills that changed the outcome are kept — see [ADR-0010](docs/adr/0010-adopt-agent-skills.md).

Using AI or these skills is optional. What every PR must meet is the Definition of Done below.

---

## Working Mode

The maintainer (single, [@haninp](https://github.com/haninp)) operates **brainstorm-heavy** — most input is "ide / fitur / bug report" in Bahasa Indonesia. **Your job is to execute**: investigate the codebase, propose a concrete plan when the task is non-trivial, implement, run QA, and open a PR.

- **Language**: Maintainer writes in Bahasa Indonesia. Reply in the same language. User-facing UI strings are Indonesian (follow [docs/glossary.md](docs/glossary.md)); code identifiers, file names, commit subjects, and PR titles stay in English (conventional-commit style).
- **PR is the unit of delivery** — every change goes through a PR, even one-line fixes. Maintainer reviews & merges from mobile (GitHub mobile app).
- **Issues are the source of truth** for pending work — not chat history, not memory. If a non-trivial decision emerges mid-task, leave a comment on the relevant issue/PR before the chat moves on. Future agents (cloud or local) read issues, not transcripts.
- **Specs and plans live in GitHub issues** — not `SPEC.md`, `spec/`, or `tasks/`. Architectural decisions go in `docs/adr/`.
- **Security reports are private** — report exploitable vulnerabilities per [SECURITY.md](SECURITY.md), never in a public issue, PR, commit, or changelog.
- **One bug per PR** — a different bug found along the way gets its own issue, not a ride in the same PR.
- **`docs/sdlc.md`** is the canonical lifecycle. Skip steps only when the change is truly trivial (typo, comment fix).

### Definition of Done (before opening a PR)

1. **Tests pass locally**: `make test` (backend + both frontend typechecks).
2. **QA scripts pass**: every `scripts/qa-*.sh` relevant to the change exits 0. Two run on every PR via CI — keep them green: `scripts/qa-form-buttons.sh` (form button safety) and `scripts/qa-prod-readiness.sh` (production-readiness static checks; `.env`-dependent checks auto-skip when no `.env` is present).
3. **New convention discovered? Document it.** Add a section to this file (and a longer write-up under `docs/` if it deserves one). Future you / future agent will need it.
4. **API changed? Regenerate the Postman collection.** Any change to a backend endpoint (new endpoint, changed path/method, changed request/response body, removed endpoint) in `repository/app/main.py` or the Pydantic models in `repository/app/model/` **must** include `make regen-postman` and a commit of the resulting [`docs/api/beescout.postman_collection.json`](docs/api/beescout.postman_collection.json). The collection is auto-generated from FastAPI's OpenAPI schema — never hand-edit it. Mention the regen in the PR's test plan checklist. See [`docs/api/README.md`](docs/api/README.md) for details.
5. **PR description** includes: short summary, "Closes #N" trailer, test plan checklist.
6. **CHANGELOG updated**: a PR whose title is `feat`, `fix`, or breaking must add a non-empty entry under `[Unreleased]` in `CHANGELOG.md` (enforced by `scripts/check-changelog.sh` in CI); add the `skip-changelog` label only when the change genuinely needs no user-facing note.
7. **Branch naming**: `<type>/<issue#>-<slug>` where `type` ∈ `fix | feat | chore | docs | refactor`. Example: `fix/12-unique-contract-number`.
8. **Squash-merge only** (project default). The branch is deleted on merge; branch commit history does not need tidying.

### Bug fix, self-review, and runtime evidence

- **Bug fix starts with a failing test.** Write the test that reproduces the bug, run it and see it fail, then fix. The frontends have no unit test runner: for a UI-only bug, write the reproduction steps and run them in the browser before and after the fix.
- **The suspected cause in an issue is a hypothesis.** Prove it before fixing; the failing test or reproduction is the proof.
- **Check Common Troubleshooting first** for Docker, MongoDB, and hot-reload failures (section below).
- **Both frontends have twin components.** When fixing a bug or changing shared UI, check the other app for the same bug and fix it there too (or say why it does not apply).
- **Review your own diff before opening a PR.** Read `git diff main...HEAD` for correctness (edge cases, error paths), readability, fit with existing patterns, security (input, role gating, secrets), and performance (unbounded queries, N+1). The maintainer reviews from a phone, so don't rely on that review to catch what you can.
- **Show runtime evidence when behavior changes.** Passing tests and `tsc` are not enough for a UI or API change: run `make dev`, exercise it, and put the output or screenshot in the PR. If you could not run it, say so in the PR.

### When the task is non-trivial

Write the plan as a comment on the issue **before** writing code. A plan should include: context (why), scope (what), files to touch, risk/trade-offs, and verification approach. Follow the "Design" step in [docs/sdlc.md](docs/sdlc.md).

---

## Backend Conventions

- **All routes in `repository/app/main.py`** — single-file by design (small surface area). Don't introduce a router split without a [Tech Proposal](.github/ISSUE_TEMPLATE/tech-proposal.yml).
- **Pydantic models in `repository/app/model/`** — always check these before adding fields to the frontend form. Frontend types in `frontend-admin/src/types/` (and mirrored in `frontend-user/`) must stay in sync.
- **`retention`** is stored as `int` + separate `retention_unit: str` (values: `tahun | bulan | pekan | hari | jam`). Never combine into one string.
- **JWT tokens** live in httpOnly cookies — never localStorage. Default access token expiry: 180 minutes (3 hours).
- **Status, peran, dan domain dibaca dari DB per request**: `token_verification` memuat ulang user aktif dari `dgrusr` setiap request (bukan percaya klaim token). User nonaktif/terhapus → 401. SA Key mengikuti pembuatnya: peran & domain efektif diambil dari dokumen `generated_by` saat ini, dan key ditolak bila pembuatnya nonaktif.
- **MongoDB collections** are configured via env (`MONGODB_COL_*`). Common ones: `dgr` (contracts), `dgrusr` (users), `approvals`, `domains` (standardised team domains — see below). See `core/connection.py`.
- **MongoDB injection**: inputs can carry query operators such as `$ne`, `$where`, or `$gt`. Never pass raw user input as a MongoDB filter; shape and validate it first. SQL-injection examples from general guides do not apply here.
- **`data_domain` is an access key** — a contract is visible to a team when one of its `metadata.stakeholders[]` with `role` ∈ (`consumer`, `producer`) has a `username` whose user's `data_domain` equals the team slug (ADR-0007 / `derive_team_scope()`). `metadata.consumer[].name` is documentary only and **no longer** used for access (the legacy exact-string match was removed in #94 Phase 3). The `domains` collection (managed via `/domain/*`, admin only) is the curated source of valid slugs. New user create/edit validates `data_domain` against it through `validate_data_domain()` in `main.py` — but validation is **skipped while the `domains` collection is empty** (backward compatible). Slugs are lowercase, hyphenated (`slugify_domain()`); domains are soft-deleted (`is_active: false`), never hard-deleted.
- **Role gating dependencies**: use the helpers in `main.py` — `require_root`, `require_admin`, `require_any`. Don't re-implement role checks inline.
- **Validasi nilai kontrak saat tulis** (#184 / ADR-0008): `contract_value_errors()` di `repository/app/core/contract_rules.py` memeriksa enum/rentang/tanggal/keunikan kolom (ketat saat menulis, longgar saat membaca — model Pydantic tidak diperketat). Dipanggil sesudah pemeriksaan wajib di `/datacontract/add`, `/datacontract/update`, `/contracts/validate-yaml`, dan `/contracts/import-yaml`; `vote_approval` sengaja tidak memeriksanya. Aturan baru/ubah nilai enum ada di modul ini, bukan di handler.
- **SA Key scope** (#144): key ber-`scopes` bersifat deny-by-default. Endpoint baru tertutup sampai didaftarkan di `SA_SCOPES` (`core/verificator.py`); jangan pernah memasukkan endpoint tulis ke scope `*:read`.
- **Hash:** password memakai bcrypt. Rahasia ber-entropi tinggi yang panjang (mis. JWT) **jangan** di-hash dengan bcrypt — hanya 72 byte pertama yang dibaca.
- **Timestamp dihitung per request**: panggil `datetime.now()` di dalam handler. Jangan simpan hasilnya di variabel level modul — nilainya beku sejak server start.
- **Webhook kontrak** (#147): endpoint baru yang menulis kontrak wajib memanggil `enqueue_contract_event` sesudah tulis berhasil. `WEBHOOK_URL` + `WEBHOOK_SECRET`, tanda tangan HMAC-SHA256, redirect tidak diikuti, isi pesan hanya metadata (`eventId`, `contractId`, `version`, `updatedAt`, `changeType`), antrean tersimpan di database dengan percobaan ulang — detail di [docs/integration-api.md](docs/integration-api.md).
- **Data migrations**: scripts mirror `repository/scripts/migrate_*.py` — dry-run by default, `--apply` to run, idempotent, with a `make` target. If rollback is impossible, provide a backup and a dry-run on a copy of the data, and state both in the PR.
- **Endpoint naming**: lowercase + slash-separated noun + verb (e.g., `/datacontract/lists`, `/user/create`, `/approval/{id}/vote`).

### Quick reference: Access Levels

| Role | Frontend | Contract scope | Notes |
|---|---|---|---|
| `root` | Admin | All contracts | Plus user management of non-root |
| `admin` | Admin | All contracts | Acts as steward |
| `developer` | User | Contracts where user's team is a consumer/producer **stakeholder** | Technical lens (`eng` mode); plus generate SA keys |
| `business_user` | User | Contracts where user's team is a consumer/producer **stakeholder** | Business lens (`biz` mode) |

> **Role values**: the legacy `user` role was renamed to `business_user` (#75; alias removed in #91). Old data is migrated via `make migrate-role-business-user APPLY=1`.
>
> **Important**: `developer` and `business_user` share the **same scope** — both see contracts where their team (user's `data_domain`) is derived from a `metadata.stakeholders[]` entry with `role` ∈ (`consumer`, `producer`) and a linked `username`. A team is the unit, containing both technical and business members. They differ in mindset/UI mode, not in access. Cross-team visibility is the steward's (`admin`) responsibility. See [docs/personas.md](docs/personas.md).
>
> **Access derives from stakeholders, not `metadata.consumer[]`** (ADR-0007, #94). The single source of truth is `derive_team_scope()` in [`verificator.py`](repository/app/core/verificator.py): it maps `stakeholders[role IN (consumer,producer)].username → user.data_domain`. `metadata.consumer[]` is **documentary only** (`use_case` — who uses the data for what) and is **never** read for access-control. Producer teams get symmetric visibility for free. A contract with no consumer/producer stakeholder bearing an active `username` is visible only to `admin`/`root`.
>
> Note: `/datacontract/lists` additionally surfaces contracts where the user is `created_by` or in `managers` — this is the "my responsibilities" lens (separate from the consumer-team scope above).

### Bootstrap

`/setup` (POST) creates the first root account when no root user exists. Returns `409` immediately after — effectively self-disabling. `/setup/status` (GET) shows whether setup is done. Never call `/user/create` for the first root account.

There is exactly **one active root** at a time. `/setup` disables any stale root documents before creating the new one, and stays locked (`409`) while an active root exists. If the root credentials are lost, recovery is **out-of-band only** — there is deliberately no HTTP endpoint for it. Use the break-glass CLI script (see Troubleshooting below).

---

## Frontend Conventions

### React Hook Form — Nested Arrays

**Do NOT use `useFieldArray` with a dynamic `name` string** (e.g., inside a `.map()` callback):

```tsx
// WRONG — crashes when parent array index shifts on delete
useFieldArray({ name: `model.${i}.quality` })

// CORRECT — use watch + setValue for nested dynamic arrays
const rules = form.watch(`model.${columnIndex}.quality`) ?? []
const addRule = () => form.setValue(`model.${columnIndex}.quality`, [...rules, newItem])
```

Use `useFieldArray` only for top-level arrays with stable names (`metadata.stakeholders`, `model`, `ports`).

### Error Handling — FastAPI 422

FastAPI 422 Unprocessable Content returns `detail` as an **array**, not a string:

```ts
// WRONG — React error #31 if detail is an array
toast.error(error.response.data.detail)

// CORRECT — always stringify
const detail = (err as any)?.response?.data?.detail
let msg = 'Gagal menyimpan.'
if (typeof detail === 'string') msg = detail
else if (Array.isArray(detail)) msg = detail.map((e: any) => e.msg || JSON.stringify(e)).join('; ')
toast.error(msg)
```

Apply this pattern in **all** form submit handlers.

### Form buttons — `type` is mandatory

Every raw `<button>` used as a non-submit action **must** have an explicit `type="button"`. HTML default for `<button>` inside `<form>` is `type="submit"` — silently triggers form submit on click.

```tsx
// ✗ wrong — clicking this submits the parent form
<button onClick={toggleMode}>Bisnis</button>

// ✓ right
<button type="button" onClick={toggleMode}>Bisnis</button>
```

Shadcn `<Button>` defaults to `type="button"` (defensive default in [frontend-admin/src/components/ui/button.tsx](frontend-admin/src/components/ui/button.tsx)) — submit buttons must be explicit (`<Button type="submit">`). Enforced in CI by [scripts/qa-form-buttons.sh](scripts/qa-form-buttons.sh). See [docs/form-buttons.md](docs/form-buttons.md) for the full convention.

### Simpan ulang tidak boleh menghilangkan data (#170)

`/datacontract/update` mengganti `metadata` & `model` seutuhnya, jadi apa pun yang tidak dikirim form akan hilang.

- **Zod membuang field yang tidak terdaftar** — field yang tidak diedit pun (mis. `tags`, `sample_value`) wajib ada di skema **dan** di prefill keempat halaman form. Halaman edit menyebar `contract.metadata` sebelum nilai form.
- **Select berisi nilai tersimpan** pakai `withCurrentValue(OPTIONS, current)` supaya nilai lama di luar daftar tidak tampil kosong.
- **State di luar RHF** (mis. satuan retensi) wajib ikut di-prefill dari data.
- **Field milik server** (`created_by`, `approval_status`, `pending_*`) dibuang dari payload update di backend; `managers` hanya diubah bila dikirim.
- `CONTRACT_TYPES`, `CONSUMPTION_MODES` di `types/contract.ts` harus selaras dengan spec — dijaga `repository/tests/test_form_spec_alignment.py`. `STANDARD_VERSION` dijaga `repository/tests/test_standard_version.py`.

### API Client

`frontend-admin/src/lib/api/` and `frontend-user/src/lib/api/` — Axios instance with:
- Base URL from `NEXT_PUBLIC_API_BASE` (env)
- `withCredentials: true` (cookie-based auth)
- Interceptor: on 401 → calls logout API → redirects to `/login` (avoids infinite loop)

### Auth Flow

- Login sets httpOnly cookie via backend
- Next.js middleware checks cookie presence + JWT format before allowing protected routes
- Malformed cookies are cleared at middleware level

### UI Language

- User-facing labels follow [docs/glossary.md](docs/glossary.md) (column "Dipakai di UI") — default to Indonesian business terms
- Variable / function / file names stay in English

---

## Data Contract Schema — Compact Reference

Canonical: [data-contract/examples/full.yaml](data-contract/examples/full.yaml). All Pydantic models in `repository/app/model/` must match it.

```yaml
standard_version: 0.5.0
contract_number: <generated>
metadata:
  version: 1.0.0
  type: CSV               # file format / system type
  name: ...
  owner: ...
  sla:
    retention: 1          # int (not string)
    retention_unit: tahun # str: tahun | bulan | pekan | hari | jam
  quality:                # dataset-level quality rules
    - code: QR001
      dimension: completeness
      custom_properties:
        - property: threshold
          value: "0.95"
model:                    # column definitions
  - column: id
    logical_type: UUID    # human-readable (Tipe Data Bisnis)
    physical_type: VARCHAR(36)  # SQL type (Tipe Data Teknis)
    quality:              # column-level quality rules — same structure as dataset quality
      - code: QR002
        dimension: validity
```

**Quality dimensions** (closed enum): `completeness`, `validity`, `accuracy`, `security`, `uniqueness`, `timeliness`, `consistency` — full rule vocabulary lives in [data-contract/docs/quality-rules.md](data-contract/docs/quality-rules.md), machine-readable twin in `repository/app/addons/catalog_rules/default.json` (keep both in sync; new builtins reach existing installs via `POST /catalog/seed?sync_missing=true`, root only)

**Stakeholder roles** (closed enum): `owner`, `producer`, `consumer`, `reviewer`. Empat peran lama (`engineer`, `analyst`, `architect`, `steward`) hanya ditoleransi saat `/datacontract/update` bila peran yang sama sudah tersimpan di `stakeholders` kontrak (#114)

### Schema Versioning

`standard_version` tracks the internal **BeeScout standard** at [`/data-contract/`](data-contract/docs/README.md). Its single source of truth is [`data-contract/VERSION`](data-contract/VERSION), guarded by `repository/tests/test_standard_version.py` — change that file, run the test, and it names every reference that must follow. ODCS is referenced for industry comparison only (see [`data-contract/docs/comparison-odcs.md`](data-contract/docs/comparison-odcs.md)), not as upstream — BeeScout deliberately diverges on consumer[], stakeholder role enum, ports[], etc.

For `metadata.version` (the contract's own version):
- **Patch** (`1.0.0 → 1.0.1`): correction to existing field description or constraint
- **Minor** (`1.0.0 → 1.1.0`): new optional fields added, backward-compatible
- **Major** (`1.0.0 → 2.0.0`): breaking change — field renamed, required field added, type changed

If a Pydantic model change would break existing saved contracts (stored as MongoDB documents), it is a **major** change, needs an ADR, and requires a migration script.

---

## Making Changes — Quick Checklist

| Change type | Touch these files |
|---|---|
| Backend model change | `repository/app/model/` + `frontend-admin/src/types/` + `frontend-user/src/types/` + verify against `data-contract/examples/full.yaml` |
| New frontend page | `src/app/(protected)/` for auth-gated, `src/app/(public)/` for open |
| nginx routing | `nginx/templates/default.conf.template` (uses envsubst — `${VAR}` syntax, not `$var`) |
| Rebuild after backend/frontend change | `docker compose build <service> && docker compose up -d <service>` |
| New endpoint | `main.py` + corresponding test in `repository/tests/` |

## Testing

```bash
make test           # all tests
make test-backend   # pytest (repository/tests/)
make test-fe-admin  # tsc --noEmit
make test-fe-user   # tsc --noEmit
```

Backend tests can also run directly:

```bash
cd repository && ../.venv/bin/python -m pytest tests/ -q
```

They need `.env` at the repo root (copy from `.env.example`); without it they fail with `UndefinedValueError`. Tests use `httpx.AsyncClient` + `unittest.mock` — no real MongoDB needed. Mirror existing tests in `repository/tests/`; all new routes should have a corresponding test there. Contract value rules are tested in `repository/tests/test_contract_rules.py` (a write path that skips `contract_value_errors()` must fail a test), and the CHANGELOG check is tested in `repository/tests/test_changelog_check.py`.

---

## Development Workflow — `make dev` vs `docker compose build`

Pilih tool sesuai fase kerja. Salah pilih = disk bloat (lihat issue #20).

| Fase | Pakai | Alasan |
|---|---|---|
| Iterasi UI / bug fix / coding harian | `make dev` | hot reload (`next dev` + `uvicorn --reload`) — edit source langsung kelihatan, **tanpa** rebuild image |
| Verifikasi sebelum buka PR | `docker compose build` (1×) | Pastikan image production benar-benar build |
| CI / release | `docker compose build` | Build artefak final |
| Disk menumpuk | `make prune` | Hapus dangling image + build cache |

**Jangan** `docker compose build` tiap perubahan kecil — tiap build menambah image ~0.5–1 GB yang lama jadi dangling. Untuk iterasi, `make dev` saja. Build hanya untuk verifikasi/rilis. Jalankan `make prune` berkala.

---

## Common Troubleshooting

### MongoDB won't start (WiredTiger crash)

**Symptom**: container exits immediately, logs say `No space left on device` or `WiredTiger dirty`.

**Cause**: Docker Desktop VM disk is full (not Mac host disk).

```bash
docker system prune -f && docker builder prune -f
docker compose run --rm --entrypoint "mongod --repair --dbpath /data/db" db
docker compose up -d db
```

Run `docker system prune -f` periodically on active projects.

### Frontend build fails (TypeScript)

- Variable declaration order matters: destructure `watch`/`setValue` from `form` **before** any call sites (including before `useFieldArray` hooks if `watch` is used in initializers)
- Run `docker compose build frontend-admin` to validate — TypeScript errors appear in build output

### Dev mode hot reload not working

Dev mode (`make dev`) mounts only these paths (see `docker-compose.dev.yml`):

- `repository/app/` → backend, `uvicorn --reload`. Only `*.py` changes trigger a restart.
- `frontend-*/src/` and `frontend-*/public/` → `next dev`.

Anything else (Python packages, `package.json`, Next/Tailwind config, Dockerfile) needs `make dev` again, which rebuilds. Changed `.env` values also need `make dev` — a reload does not re-read container environment.

The `NEXT_PUBLIC_API_BASE` in dev overlay points to `http://localhost:8888` directly. Ensure the backend port is exposed (`docker-compose.dev.yml`).

### Backend code change not taking effect

Production mode runs from a built image — `docker compose restart backend` will **not** pick up code changes. Run:

```bash
docker compose build backend && docker compose up -d backend
```

For hot reload, use `make dev` instead.

### Backend crash-loops on startup with `DuplicateKeyError` (unique index build)

**Symptom**: `Application startup failed. Exiting.` with `E11000 duplicate key error … contract_number_1`.

**Cause**: `ensure_indexes()` tries to build a unique index on a collection that already contains duplicates (e.g., from before the index was introduced).

**Fix**: run the dedup helper, then restart the backend.

```bash
# Inspect duplicates first (replace password from .env)
docker exec beescout-db-1 mongosh \
  "mongodb://$MONGODB_USER:$MONGODB_PASS@localhost:27017/$MONGODB_DB?authSource=admin" \
  --eval 'db.dgr.aggregate([{$group:{_id:"$contract_number",c:{$sum:1}}},{$match:{c:{$gt:1}}}]).toArray()'

# Then run the dedup script (keeps oldest doc per contract_number, deletes the rest)
make dedupe-contracts APPLY=1
docker compose restart backend
```

Script source: [repository/scripts/dedupe_contracts.py](repository/scripts/dedupe_contracts.py).

### `mongosh` says "Command requires authentication"

MongoDB root credentials live on the `admin` database, not on the app DB. Always pass `?authSource=admin`:

```bash
docker exec beescout-db-1 mongosh \
  "mongodb://admin:<password>@localhost:27017/dgrdb?authSource=admin" \
  --eval 'db.dgr.getIndexes()'
```

Password is whatever you set in `.env` as `MONGODB_PASS`.

### Lost / forgotten root account

Full procedure: [docs/recover-root.md](docs/recover-root.md). Quick reference:

- Break-glass CLI: `make recover-root ARGS="--username root --name 'Root User' [--apply]"` — dry-run by default. Makefile target mounts `scripts/` into the container (`scripts/` is intentionally not in the production image).
- Enforces single-active-root invariant (#59) and stamps `recovered_at` / `recovery_note` for audit.
- No HTTP endpoint exists by design — recovery is shell-only. If the user asks for one, refer them to the docs above and explain why.

---

## When in doubt

- **Match existing patterns** — find a similar route/component and mirror its style before inventing new abstractions
- **Don't restructure files for "cleanliness"** unless requested — single-file `main.py` is intentional
- **Ask before adding dependencies** — open a [Tech Proposal](.github/ISSUE_TEMPLATE/tech-proposal.yml) issue first
- **Verify schema changes against** `data-contract/examples/full.yaml` — that's canonical
- **Re-read this file before non-trivial work** — gotchas above are from real bugs that bit us
