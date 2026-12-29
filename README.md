<div align="center">

# TODO API

An extensible multi-user TODO backend built with FastAPI, SQLAlchemy, and SQLite.

English | [简体中文](docs/README.zh.md)

</div>

## Features

- Bearer-token authentication with PBKDF2-SHA256 password hashes
- System-level user roles: `admin` and `user`
- Category collaboration permissions: `view` and `edit`
- A one-time API for provisioning the initial `admin` account
- Every TODO belongs to a user; uncategorized TODOs remain private
- Categories, tags, scheduled time points, and time ranges
- SQLite with WAL mode, foreign-key enforcement, and a 30-second busy timeout
- OpenAPI documentation and API regression tests

## Requirements

- Python 3.10 or later
- [uv](https://docs.astral.sh/uv/)

## Quick Start

```powershell
uv sync
Copy-Item .env.example .env
uv run python -m app
```

The server listens on `http://127.0.0.1:5236` by default.

- Swagger UI: `http://127.0.0.1:5236/docs`
- Health check: `GET /api/v1/health`
- User endpoints: `/api/v1/users`
- TODO endpoints: `/api/v1/todos`
- Category endpoints: `/api/v1/categories`

### Frontend development and hosting

The [Vue 3 frontend](frontend/README.md) lives in `frontend/`. With Node.js 22.12+ and npm installed, run these commands from the repository root in a second terminal:

```powershell
npm --prefix frontend ci
npm --prefix frontend run dev
```

Open `http://localhost:5173`. The frontend always uses the same-origin `/api/v1` path. The Vite development server forwards `/api` to `http://127.0.0.1:5236`. Run the local API on port 5236 during development.

To serve the frontend locally through FastAPI, build it from the repository root:

```powershell
npm --prefix frontend run build
```

FastAPI mounts the frontend when `frontend/dist/index.html` exists at startup. Restart the API after the first build. If your `.env` overrides `FRONTEND_DIST_DIR`, update it to `frontend/dist` or remove the override.

The frontend is then available at `http://127.0.0.1:5236/`. Client-side routes fall back to `index.html`; missing static assets still return `404`. API routes and Swagger UI keep their existing paths. Set `SERVE_FRONTEND=false` to disable hosting, or set `FRONTEND_DIST_DIR` to use a different build directory.

## Docker deployment

With [Docker Compose](https://docs.docker.com/compose/) installed, run:

```powershell
docker compose up --build -d
```

Docker builds the Vue frontend in a Node.js stage and copies the output to `/app/frontend/dist` in the Python image. No local Node.js installation is required. Rebuild the image after changing frontend code. Compose mounts `./data` at `/app/data` to persist SQLite data separately.

Open `http://127.0.0.1:5236`. Use `docker compose logs -f` to inspect logs and `docker compose down` to stop the service.

On a new deployment, create the initial administrator by calling the one-time bootstrap endpoint before exposing the service publicly:

```http
POST /api/v1/users/bootstrap-admin
Content-Type: application/json

{"id":"admin","nickname":"Administrator","password":"choose-a-strong-password","role":"admin"}
```

After a successful call, the endpoint is permanently closed and returns `403` on later requests. Existing deployments that already have an admin account are also treated as initialized.

Use `GET /api/v1/setup/status` to check whether an admin has been provisioned. It returns only `{"admin_provisioned": true|false}` and does not disclose any account details.

## Configuration

Configuration is loaded from environment variables or a local `.env` file.

| Variable | Default | Description |
| --- | --- | --- |
| `APP_NAME` | `TODO API` | Application name shown in the generated API documentation |
| `DATABASE_URL` | `sqlite:///./data/data.db` | SQLAlchemy database connection URL |
| `HOST` | `127.0.0.1` | Network interface used by the local launcher; Docker sets this to `0.0.0.0` |
| `PORT` | `5236` | Local port used when starting with `uv run python -m app` |
| `ALLOW_REGISTRATION` | `true` | Whether new users may register |
| `ACCESS_TOKEN_TTL_MINUTES` | `30` | Bearer access-token lifetime in minutes |
| `REFRESH_TOKEN_TTL_DAYS` | `30` | Refresh-token lifetime in days |
| `SERVE_FRONTEND` | `true` | Serve a frontend build when the configured directory contains `index.html` |
| `FRONTEND_DIST_DIR` | `frontend/dist` | Directory containing the frontend build |

Set `ALLOW_REGISTRATION=false` to prevent new registrations while keeping existing users available.

## Authentication and Roles

All category and TODO endpoints require Bearer authentication. Obtain a short-lived access token (with a paired long-lived refresh token) through `POST /api/v1/auth/login`, then send it with each request. When the access token expires, `POST /api/v1/auth/refresh` rotates the refresh token and returns a new token pair; refresh tokens are single-use. `POST /api/v1/auth/logout` revokes the current access token and its paired refresh token. `POST /api/v1/users/register` remains public when registration is enabled.

```http
POST /api/v1/auth/login
Content-Type: application/json

{"user_id":"caleb","password":"your-password"}
```

```http
Authorization: Bearer <access_token>
```

Newly registered users always receive the `user` role. The one-time bootstrap endpoint only accepts `role: "admin"`. Administrative checks use this stored `users.role` value, not a special user ID.

## Category Collaboration

Only an `admin` can create, rename, delete, or assign permissions for categories. An admin grants access with:

```http
PUT /api/v1/categories/{category_id}/permissions/{user_id}
Authorization: Bearer <access_token>
Content-Type: application/json

{"role":"edit"}
```

Available category permission roles:

| Role | TODO access in that category |
| --- | --- |
| `view` | List and read shared TODOs |
| `edit` | List, read, create, update, and delete shared TODOs |

The TODO owner can always work with their own TODO. A TODO without a category is visible only to its owner. Revoking a category permission immediately removes that user's access to the category's shared TODOs.

## API

| Method | Path | Access |
| --- | --- | --- |
| `GET` | `/api/v1/health` | Public |
| `GET` | `/api/v1/setup/status` | Public setup status; does not disclose account details |
| `POST` | `/api/v1/users/bootstrap-admin` | Public, once before an admin exists |
| `POST` | `/api/v1/users/register` | Public when registration is enabled |
| `POST` | `/api/v1/auth/login` | Public |
| `POST` | `/api/v1/auth/refresh` | Public; requires a valid refresh token |
| `POST` | `/api/v1/auth/logout` | Bearer token holder |
| `GET` | `/api/v1/users/me` | Authenticated user |
| `PATCH` | `/api/v1/users/me` | Update the authenticated user's nickname and/or password |
| `GET` | `/api/v1/users/me/activity` | Authenticated user; daily created-todo counts (query: `days`, `tz`) |
| `GET` | `/api/v1/users/{user_id}` | Public user profile |
| `POST` | `/api/v1/categories` | Admin |
| `GET` | `/api/v1/categories` | Admin or permitted user |
| `GET` | `/api/v1/categories/{id}` | Admin or permitted user |
| `PATCH` | `/api/v1/categories/{id}` | Admin |
| `DELETE` | `/api/v1/categories/{id}` | Admin |
| `GET` | `/api/v1/categories/{id}/permissions` | Admin |
| `PUT` | `/api/v1/categories/{id}/permissions/{user_id}` | Admin |
| `DELETE` | `/api/v1/categories/{id}/permissions/{user_id}` | Admin |
| `POST` | `/api/v1/todos` | Owner or category `edit` permission |
| `GET` | `/api/v1/todos` | Owner plus accessible shared TODOs |
| `GET` | `/api/v1/todos/{id}` | Owner or category `view`/`edit` permission |
| `PATCH` | `/api/v1/todos/{id}` | Owner or category `edit` permission |
| `DELETE` | `/api/v1/todos/{id}` | Owner or category `edit` permission |

### Personal access keys and task activity

In Profile → Access keys, issue a separate key per agent. Copy the secret once and keep it in the client's secret store. Use `Authorization: Bearer <key>` over HTTPS. `GET /api/v1/auth/whoami` shows the authenticated actor and key policy. Keys cannot manage accounts, keys, history or category permissions.

- Session-only `/api/v1/access-keys` supports GET and POST. Use PUT or DELETE on `/{id}` and POST on `/{id}/pause`, `/resume`, `/rotate` or `/revoke`. Rotation preserves the ID and expiry. Revocation is permanent.
- Permissions are `todos:read/create/update/complete/move/delete` (one action per string) and `categories:read`. A create-only key gets just the new ID. Reading existing tasks is required for edits and adding subtasks.
- `category_ids: null` includes all accessible categories, including future ones. An empty array includes none. Private and shared tasks require separate opt-ins. The default write scope is `created_by_self`. Other options are `owned` and `all`. Account permissions still apply.
- In Profile → Activity log or on a task, view actions by your account and changes to tasks you own. `GET /api/v1/todo-history` accepts `history_id`, `before` (event ID) and `limit`. Event data includes task titles, changed values and actor snapshots, retained after deletion. Earlier tasks have unknown provenance. Use a key name suitable for display to collaborators.

### Descriptions and attachments

The list shows up to three lines of plain description text. Expand a task to render Markdown and load attachments. Raw HTML is disabled.

POST accepts `images` with up to four base64 data URLs (PNG, JPEG or WebP, up to 2 MiB and 16 million pixels per file, summed across animation frames). Responses include `image_ids`. GET `/api/v1/todos/{todo_id}/images/{image_id}` returns raw image bytes (PNG, JPEG or WebP) with the same read permissions as the task. PATCH accepts existing IDs to retain and data URLs to append. Omit `images` to keep all attachments or send `[]` to remove all.

Image uploads are decoded into files under `data/images/` relative to the server working directory. The `todo_image_files` table stores only IDs, the generated filename, MIME type and byte size. Back up and restore the database and image directory together. The Compose data mount includes both.

### Scheduling

Leave both timestamps unset for an unscheduled task. Set only `scheduled_start_at` for a single point in time, or set both `scheduled_start_at` and `scheduled_end_at` for a time range. To change a range to a point, PATCH `scheduled_end_at` to `null`. Clear both fields to remove the schedule.

### TODO queries and batch writes

`GET /api/v1/todos?completed=false&tags=work&tags=urgent&sort_by=scheduled_end_at&order=asc&limit=10`

- `q` matches literal text in the title or description. Repeat `tags` with `tag_mode=all` (default) or `any`. Combine with `category_id` and `completed`. Filters apply to parents by default and leave their children intact. Use `level=subtask` to query children directly.
- `scheduled=false` finds unscheduled items. `overdue=true` requires an incomplete task with a past end time. Use `range_from` (inclusive) and/or `range_before` (exclusive) for overlapping schedules. A task without an end counts at its start. ISO timestamps are converted to UTC, with naive times treated as UTC. Encode a plus sign as `%2B` in URLs.
- `sort_by` accepts `created_at` (default), `updated_at`, `scheduled_start_at`, `scheduled_end_at` or `title`. Use `order=asc|desc` (default descending), nulls last, ID breaks ties. `offset` defaults to 0 and `limit` to 50 (maximum 100).

`POST /api/v1/todos/batch` accepts 1–50 ordered creates and updates with the same data and permissions as individual POST and PATCH requests. This example uses an access key. Login sessions must also supply `data.user_id` for creates.

```json
{
  "items": [
    {"action": "create", "data": {"title": "Review release notes", "tags": ["work"]}},
    {"action": "update", "id": 42, "data": {"completed": true}}
  ]
}
```

Success returns an ordered array of ID objects. Any error rolls back the entire batch including history. Business errors include a zero-based `detail.index`. Completing a parent with unfinished children requires `complete_subtasks: true` in the update data.

Both POST routes accept an optional `Idempotency-Key` header (1–128 visible ASCII characters without spaces). Use a fresh UUID per operation. For 24 hours the same key and payload under one account session identity or individual access key return the original IDs without repeating writes. Single creates return the current task when readable. A different payload or unavailable original task returns 409. Failed transactions do not consume the key.

### Subtasks

`POST /api/v1/todos` accepts an optional `parent_id`. Supply the signed-in user's ID even when
adding a subtask to a shared TODO. The server checks edit access and assigns the parent's
owner and category. Subtasks can have their own description, tags, schedule and completion
state. Only one level is supported.

- Lists filter and paginate top-level TODOs. Each result includes `can_edit` and its ordered
  `subtasks`. Use a child's ID with the usual read, update and delete endpoints.
- To reorder, PATCH the parent with `{"subtask_ids":[7,5,8]}` using all current child IDs
  exactly once. A stale or invalid list returns 409.
- Completing the parent with unfinished children requires
  `{"completed":true,"complete_subtasks":true}`. Otherwise the API returns 409. Finishing
  the last child leaves the parent open. Adding or reopening an unfinished child reopens the parent.
- Moving the parent moves all children. Deleting the parent deletes all children.
  Existing SQLite TODOs become top-level items automatically on startup.

### Create a TODO

Login sessions must include the authenticated user's ID. Access keys may omit it.

```json
{
  "user_id": "caleb",
  "title": "Plan sprint",
  "category_id": 1,
  "tags": ["planning", "backend"],
  "scheduled_start_at": "2026-09-08T09:00:00Z"
}
```

## Project Structure

```text
app/
├── api/
│   ├── categories.py  # Category management and collaboration permission endpoints
│   ├── todos.py       # TODO endpoints and collaboration access checks
│   ├── auth.py        # Bearer-token login, logout, and authentication
│   └── users.py       # Registration and user endpoints
├── __main__.py        # Config-aware Uvicorn launcher
├── config.py          # Environment configuration
├── database.py        # Database initialization and SQLite WAL settings
├── models.py          # Users, categories, permissions, TODOs, and tags
├── schemas.py         # Request and response schemas
└── security.py        # Password hashing helpers
tests/                 # API regression tests
data/                  # SQLite database files
```

## Testing

```powershell
uv run pytest
```
