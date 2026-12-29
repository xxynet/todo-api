<div align="center">

# TODO API

一个使用 FastAPI、SQLAlchemy 和 SQLite 构建的可扩展、多用户 TODO 后端。

[English](../README.md) | 简体中文

</div>

## 功能特性

- 使用 Bearer Token 认证与 PBKDF2-SHA256 密码哈希
- 系统级用户角色：`admin` 和 `user`
- 分类协作权限：`view` 和 `edit`
- 通过一次性接口初始化首个 `admin` 账户
- 每个 TODO 都归属一个用户；未分类 TODO 保持私有
- 支持分类、标签、时间点和时间段
- 自动启用 SQLite WAL、外键约束和 30 秒 busy timeout
- 自动 OpenAPI 文档与 API 回归测试

## 环境要求

- Python 3.10 或更高版本
- [uv](https://docs.astral.sh/uv/)

## 快速开始

```powershell
uv sync
Copy-Item .env.example .env
uv run python -m app
```

服务默认监听 `http://127.0.0.1:5236`。

- Swagger UI：`http://127.0.0.1:5236/docs`
- 健康检查：`GET /api/v1/health`
- 用户接口：`/api/v1/users`
- TODO 接口：`/api/v1/todos`
- 分类接口：`/api/v1/categories`

### 前端开发与托管

[Vue 3 前端](../frontend/README.md) 位于 `frontend/`。安装 Node.js 22.12+ 和 npm 后，在另一个终端从仓库根目录执行以下命令。

```powershell
npm --prefix frontend ci
npm --prefix frontend run dev
```

访问 `http://localhost:5173`。前端统一请求同源的 `/api/v1`。Vite 开发服务器将 `/api` 固定转发到 `http://127.0.0.1:5236`，本地联调时请使用 5236 端口启动 API。

如需在本地由 FastAPI 托管前端，在仓库根目录执行以下构建命令。

```powershell
npm --prefix frontend run build
```

FastAPI 启动时会检查 `frontend/dist/index.html`，文件存在时自动托管前端。首次构建后请重启已运行的 API。若 `.env` 中设置了 `FRONTEND_DIST_DIR`，请将其改为 `frontend/dist` 或移除该配置以使用默认值。

前端随后可通过 `http://127.0.0.1:5236/` 访问。客户端路由会回退至 `index.html`，但缺失的静态资源仍返回 `404`；API 路由和 Swagger UI 保持原有路径。设置 `SERVE_FRONTEND=false` 可禁用托管，或设置 `FRONTEND_DIST_DIR` 使用其他构建目录。

## Docker 部署

安装 [Docker Compose](https://docs.docker.com/compose/) 后，执行：

```powershell
docker compose up --build -d
```

Docker 在 Node.js 构建阶段编译 Vue 前端，并将产物复制到 Python 镜像的 `/app/frontend/dist`。宿主机无需安装 Node.js。修改前端代码后请重新构建镜像。Compose 将 `./data` 挂载到 `/app/data`，单独持久化 SQLite 数据。

访问 `http://127.0.0.1:5236`。使用 `docker compose logs -f` 查看日志，使用 `docker compose down` 停止服务。

新部署首次启动后，应在服务对公网开放前调用一次性初始化接口来创建管理员：

```http
POST /api/v1/users/bootstrap-admin
Content-Type: application/json

{"id":"admin","nickname":"Administrator","password":"choose-a-strong-password","role":"admin"}
```

调用成功后，该接口会永久关闭；后续调用返回 `403`。已有管理员账户的旧部署也会被视为已完成初始化。

可调用 `GET /api/v1/setup/status` 判断是否已完成管理员初始化。该接口只返回 `{"admin_provisioned": true|false}`，不会泄露任何账户资料。

## 配置

配置从环境变量或本地 `.env` 文件加载。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `APP_NAME` | `TODO API` | 显示在自动生成 API 文档中的应用名称 |
| `DATABASE_URL` | `sqlite:///./data/data.db` | SQLAlchemy 数据库连接地址 |
| `HOST` | `127.0.0.1` | 本地启动器绑定的网络地址；Docker 中设为 `0.0.0.0` |
| `PORT` | `5236` | 使用 `uv run python -m app` 启动时监听的本地端口 |
| `ALLOW_REGISTRATION` | `true` | 是否允许新用户注册 |
| `ACCESS_TOKEN_TTL_MINUTES` | `30` | Bearer 访问令牌的有效期（分钟） |
| `REFRESH_TOKEN_TTL_DAYS` | `30` | 刷新令牌的有效期（天） |
| `SERVE_FRONTEND` | `true` | 当配置目录包含 `index.html` 时是否托管前端构建产物 |
| `FRONTEND_DIST_DIR` | `frontend/dist` | 前端构建产物所在目录 |

设置 `ALLOW_REGISTRATION=false` 可禁止新的注册，但不会影响已有用户。

## 认证与角色

所有分类和 TODO 接口均需要 Bearer 认证。先通过 `POST /api/v1/auth/login` 获取短期访问令牌（同时返回配对的长效刷新令牌），再在每次请求中携带。访问令牌过期后，用 `POST /api/v1/auth/refresh` 轮换刷新令牌并换发新的令牌对；刷新令牌一次性使用。`POST /api/v1/auth/logout` 会吊销当前访问令牌及其配对的刷新令牌。`POST /api/v1/users/register` 在注册开启时保持公开。

```http
POST /api/v1/auth/login
Content-Type: application/json

{"user_id":"caleb","password":"your-password"}
```

```http
Authorization: Bearer <access_token>
```

新注册用户固定为 `user` 角色；一次性初始化接口只接受 `role: "admin"`。管理员校验基于数据库 `users.role` 字段，而不是根据特定用户 ID 判断。

## 分类协作

只有 `admin` 可以创建、重命名、删除分类，以及给用户分配分类权限。管理员使用以下接口授权：

```http
PUT /api/v1/categories/{category_id}/permissions/{user_id}
Authorization: Bearer <access_token>
Content-Type: application/json

{"role":"edit"}
```

分类权限角色如下：

| 角色 | 该分类中的 TODO 权限 |
| --- | --- |
| `view` | 查看分类和共享 TODO 列表、读取共享 TODO |
| `edit` | 查看、创建、更新和删除共享 TODO |

TODO 的原始创建者始终可以操作自己的 TODO。没有分类的 TODO 仅其创建者可见。撤销分类权限后，该用户会立即失去该分类中共享 TODO 的访问权限。

## API

| 方法 | 路径 | 访问权限 |
| --- | --- | --- |
| `GET` | `/api/v1/health` | 公开 |
| `GET` | `/api/v1/setup/status` | 公开的初始化状态，不泄露账户资料 |
| `POST` | `/api/v1/users/bootstrap-admin` | 公开，仅可在尚未存在管理员时调用一次 |
| `POST` | `/api/v1/users/register` | 开启注册时公开 |
| `POST` | `/api/v1/auth/login` | 公开 |
| `POST` | `/api/v1/auth/refresh` | 公开，需提供有效的刷新令牌 |
| `POST` | `/api/v1/auth/logout` | 持有 Bearer Token 的用户 |
| `GET` | `/api/v1/users/me` | 已认证用户 |
| `PATCH` | `/api/v1/users/me` | 更新当前用户的昵称和/或密码 |
| `GET` | `/api/v1/users/me/activity` | 已认证用户；近一年每日新建待办数（查询参数：`days`、`tz`） |
| `GET` | `/api/v1/users/{user_id}` | 用户公开资料 |
| `POST` | `/api/v1/categories` | 管理员 |
| `GET` | `/api/v1/categories` | 管理员或获授权用户 |
| `GET` | `/api/v1/categories/{id}` | 管理员或获授权用户 |
| `PATCH` | `/api/v1/categories/{id}` | 管理员 |
| `DELETE` | `/api/v1/categories/{id}` | 管理员 |
| `GET` | `/api/v1/categories/{id}/permissions` | 管理员 |
| `PUT` | `/api/v1/categories/{id}/permissions/{user_id}` | 管理员 |
| `DELETE` | `/api/v1/categories/{id}/permissions/{user_id}` | 管理员 |
| `POST` | `/api/v1/todos` | 所有者或拥有分类 `edit` 权限的用户 |
| `GET` | `/api/v1/todos` | 所有者加上可访问的共享 TODO |
| `GET` | `/api/v1/todos/{id}` | 所有者或拥有分类 `view`/`edit` 权限的用户 |
| `PATCH` | `/api/v1/todos/{id}` | 所有者或拥有分类 `edit` 权限的用户 |
| `DELETE` | `/api/v1/todos/{id}` | 所有者或拥有分类 `edit` 权限的用户 |

### 个人访问密钥和操作记录

在「个人中心 → 访问密钥」为每个 AI 分别创建密钥。完整密钥只显示一次，请保存到客户端的凭据存储。通过 HTTPS 发送 `Authorization: Bearer <key>`，用 `GET /api/v1/auth/whoami` 查看身份和授权范围。密钥无权管理账号、密钥、操作记录或分类权限。

- 使用登录会话对 `/api/v1/access-keys` 执行 GET、POST，或对 `/{id}` 执行 PUT、DELETE。向 `/{id}/pause`、`/resume`、`/rotate`、`/revoke` 发送 POST 可暂停、恢复、重新生成或永久撤销。重新生成保留 ID 和有效期。
- 待办权限为 `todos:read/create/update/complete/move/delete`（每项单独授权），分类读取为 `categories:read`。仅有新建权限时只返回新待办 ID。编辑已有待办或添加子任务需要查看待办权限。
- `category_ids: null` 代表所有可访问分类，包括未来新增分类，空数组代表不含任何分类。未分类私人待办和他人共享的待办分别授权。修改范围默认仅此密钥创建（`created_by_self`），另可选本人拥有（`owned`）或全部可访问（`all`），始终受账号权限限制。
- 在「个人中心 → 操作记录」或单条待办查看本人执行的操作和本人拥有的待办变更。`GET /api/v1/todo-history` 支持 `history_id`、`before`（事件 ID）和 `limit`。删除后仍保留待办标题、变更前后的字段值及操作者快照。旧待办的创建来源未知。密钥名称会展示给协作者，请勿在名称中包含机密信息。

### 描述与图片附件

列表默认显示最多三行纯文本描述。展开待办后渲染 Markdown 并加载附件。原始 HTML 已禁用。

创建待办时，`images` 可传入最多 4 个 Base64 数据 URL（PNG、JPEG 或 WebP，每张最多 2 MiB、1600 万像素，动画按所有帧累计）。响应包含 `image_ids`。通过 `GET /api/v1/todos/{todo_id}/images/{image_id}` 获取原始图片二进制数据，读取权限与待办一致。PATCH 时在 `images` 中传入要保留的图片 ID 和要追加的数据 URL，省略该字段保留全部图片，传入 `[]` 清空图片。

服务端将上传内容解码为原图文件，保存在工作目录下的 `data/images/`。`todo_image_files` 表仅登记图片 ID、待办 ID、生成的文件名、MIME 类型和字节数。备份和恢复时应同时包含数据库和图片目录。Compose 默认挂载的目录已包含两者。

### 查询和批量操作

`GET /api/v1/todos?completed=false&tags=work&tags=urgent&sort_by=scheduled_end_at&order=asc&limit=10`

- `q` 在标题和描述中按字面搜索。重复传入 `tags`，用 `tag_mode=all`（默认）或 `any` 指定全部或任一匹配。可组合 `category_id`、`completed`。默认只筛选父任务并保留完整子任务列表，传 `level=subtask` 可直接查询子任务。
- `scheduled=false` 查询未安排时间的任务。`overdue=true` 查询已过结束时间且未完成的任务。用 `range_from`（含）和 `range_before`（不含）查询与时间范围重叠的排期，可只传一个边界。没有结束时间时按开始时刻判断。ISO 时间统一换算为 UTC，无时区时按 UTC 处理。URL 中的加号需编码为 `%2B`。
- `sort_by` 支持 `created_at`（默认）、`updated_at`、`scheduled_start_at`、`scheduled_end_at`、`title`。`order=asc|desc` 默认降序，空值置后，同值按 ID 排序。`offset` 默认 0，`limit` 默认 50，最大 100。

`POST /api/v1/todos/batch` 按顺序执行 1–50 项创建或更新，数据和权限与单条 POST、PATCH 一致。以下示例使用访问密钥，登录会话创建时还需填写 `data.user_id`。

```json
{
  "items": [
    {"action": "create", "data": {"title": "Review release notes", "tags": ["work"]}},
    {"action": "update", "id": 42, "data": {"completed": true}}
  ]
}
```

成功时按顺序返回 ID 对象数组。任何一项失败都会回滚整批操作及操作记录，业务错误通过从 0 开始的 `detail.index` 标出失败项。完成含未完成子任务的父任务时，需在更新数据中明确传入 `complete_subtasks: true`。

单条创建和批量接口均可传入请求头 `Idempotency-Key`（1–128 个不含空格的可见 ASCII 字符）。建议每次新操作生成一个 UUID。登录会话按账号隔离，访问密钥按密钥 ID 隔离。24 小时内用相同请求头和内容重试会返回原 ID，不重复写入。单条创建有读取权限时返回任务当前内容。请求内容变化或原任务已不可用时返回 409。失败的事务不占用幂等键。

### 子任务

创建子任务时，向 `POST /api/v1/todos` 传入父待办的 `parent_id` 和当前登录用户的 `user_id`。
后端检查父待办的编辑权限，子任务继承父待办的所有者和分类。子任务可以单独设置描述、标签、日程和完成状态，仅支持一层。

- 列表只对顶层待办筛选和分页，每项包含 `can_edit` 和已排序的 `subtasks`。读取、修改和删除子任务时，使用子任务自己的 ID 调用原接口。
- 对父待办发送 PATCH 请求，传入 `{"subtask_ids":[7,5,8]}` 调整顺序。必须包含全部子任务 ID 且不能重复，列表过期或不匹配时返回 409。
- 有未完成的子任务时，完成父待办需提交 `{"completed":true,"complete_subtasks":true}`，否则返回 409。完成最后一个子任务后仍需手动完成父待办。新增未完成的子任务或重新打开子任务时，父待办自动恢复为未完成。
- 修改父待办分类时所有子任务随之移动。删除父待办会一并删除子任务。启动时已有 SQLite 待办自动保留为顶层待办。

### 创建待办

登录会话创建 TODO 时必须传入当前认证用户的 ID，访问密钥可省略该字段。

```json
{
  "user_id": "caleb",
  "title": "规划迭代",
  "category_id": 1,
  "tags": ["规划", "后端"],
  "scheduled_start_at": "2026-09-08T09:00:00Z"
}
```

## 项目结构

```text
app/
├── api/
│   ├── categories.py  # 分类管理和协作权限接口
│   ├── todos.py       # TODO 接口和协作访问校验
│   ├── auth.py        # Bearer Token 登录、退出和认证
│   └── users.py       # 注册和用户接口
├── __main__.py        # 支持配置的 Uvicorn 启动入口
├── config.py          # 环境配置
├── database.py        # 数据库初始化和 SQLite WAL 配置
├── models.py          # 用户、分类、权限、TODO 和标签模型
├── schemas.py         # 请求和响应数据模型
└── security.py        # 密码哈希辅助函数
tests/                 # API 回归测试
data/                  # SQLite 数据库文件
```

## 测试

```powershell
uv run pytest
```
