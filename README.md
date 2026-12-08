# Log View Web

**Log View Web** is a lightweight, browser-based plain-text log viewer built with Python (Flask) and Vue.js. It allows developers and system administrators to inspect, live-tail, search, and filter server log files through an intuitive web interface without the complexity or resource footprint of heavy, centralized log ingestion platforms.

---

## Key Features

- **Real-Time Live Tail:** Stream active log files directly to your browser using WebSockets, with auto-scroll and automatic recovery across file rotation and truncation.
- **Configurable Server Log Locations:** Browse and load local log directories configured through a simple YAML file.
- **Remote Log Reading Agent:** Securely connect to remote Linux and Windows servers via a lightweight standalone Go agent over gRPC with mTLS/TLS, featuring on-demand lazy file listing and remote live tailing.
- **Historical Rolled Logs & Compressed Archives:** Group rolled log files beneath their parent log and stream compressed `.gz`, `.tar.gz`, and `.tgz` archives on the fly without extracting them to disk.
- **Structured Field Parsing & Color-Coded Levels:** Extract timestamp, log level, thread, class, database, and transaction ID fields into structured columns, with distinct severity highlighting and plain-text fallback for unmatched lines.
- **Custom Parser Engine with Live Previews:** Build and test custom regex parsers with named capture groups and `strptime` timestamp formats directly in the UI.
- **Advanced Tree-Based Filtering & Search:** Combine field constraints with literal, wildcard, and regular expression message searches using nested `AND` and `OR` logic trees.
- **Multiline & Stack Trace Grouping:** Continuation lines and stack traces remain grouped with their parent log entry during search and filtering.
- **Multi-File Tab Workspace:** Keep multiple configured logs and local uploads open, switch between their independent views and filters, and quickly close one, all, or all other tabs.
- **Saved Filters & Bookmarkable URLs:** Save reusable filter definitions, share exact views using URL parameters, and automatically preserve local drafts in browser storage.
- **Local File History:** Retain the 50 most recently opened files in browser storage and reopen them from the empty viewer's recent-files list, showing 10 initially with an option to expand.
- **Pluggable Multi-Provider Authentication:** Flexible authentication architecture supporting local YAML credentials (PBKDF2-SHA256), LDAP/Active Directory, Microsoft Entra ID (OIDC) Single Sign-On, or opt-in anonymous mode for local homelab environments. Session management is backed by server-side SQLite stores, CSRF validation, and HttpOnly cookies.

---

## Documentation

- **[User Guide](USER_GUIDE.md):** Detailed guide on using the web interface, searching, filtering, log parsing, live tailing, and managing saved filters.
- **[Developer Guide](DEVELOPER_GUIDE.md):** Instructions for setting up a local development environment, building frontend assets, running test suites, and project architecture.

---

## Prerequisites

### For Running the Application

- **Python:** 3.10 or later

*(Node.js is **not** required to run Log View Web, as compiled frontend assets are bundled with the backend).*

### For Development & Building from Source

- **Python:** 3.10 or later
- **Node.js:** 22 or later (with `npm`)

*(See the [Developer Guide](DEVELOPER_GUIDE.md) for full development environment setup).*

---

## Quick Start

### 1. Install the Application


Create a virtual environment and install the latest release wheel from [GitHub Releases](https://github.com) (replace `0.1.1` with the desired version):

On **Linux / macOS (bash)**:

```bash
python3 -m venv .venv
./.venv/bin/pip install https://github.com/michel-cf/log-view-web/releases/download/v0.1.1-ALPHA/log_view_web-0.1.1-py3-none-any.whl
```

To enable optional enterprise authentication providers or message queues, install the corresponding extras:
- **LDAP / Active Directory:**
  ```bash
  ./.venv/bin/pip install "log-view-web[ldap] @ https://github.com/michel-cf/log-view-web/releases/download/v0.1.1-ALPHA/log_view_web-0.1.1-py3-none-any.whl"
  ```
- **Microsoft Entra ID (OIDC):**
  ```bash
  ./.venv/bin/pip install "log-view-web[oidc] @ https://github.com/michel-cf/log-view-web/releases/download/v0.1.1-ALPHA/log_view_web-0.1.1-py3-none-any.whl"
  ```
- **All Enterprise Providers:**
  ```bash
  ./.venv/bin/pip install "log-view-web[ldap,oidc] @ https://github.com/michel-cf/log-view-web/releases/download/v0.1.1-ALPHA/log_view_web-0.1.1-py3-none-any.whl"
  ```

On **Windows (PowerShell)**:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install https://github.com/michel-cf/log-view-web/releases/download/v0.1.1-ALPHA/log_view_web-0.1.1-py3-none-any.whl
```

Enterprise extras on Windows:
- **LDAP / Active Directory:**
  ```powershell
  .\.venv\Scripts\python.exe -m pip install "log-view-web[ldap] @ https://github.com/michel-cf/log-view-web/releases/download/v0.1.1-ALPHA/log_view_web-0.1.1-py3-none-any.whl"
  ```
- **Microsoft Entra ID (OIDC):**
  ```powershell
  .\.venv\Scripts\python.exe -m pip install "log-view-web[oidc] @ https://github.com/michel-cf/log-view-web/releases/download/v0.1.1-ALPHA/log_view_web-0.1.1-py3-none-any.whl"
  ```
- **All Enterprise Providers:**
  ```powershell
  .\.venv\Scripts\python.exe -m pip install "log-view-web[ldap,oidc] @ https://github.com/michel-cf/log-view-web/releases/download/v0.1.1-ALPHA/log_view_web-0.1.1-py3-none-any.whl"
  ```

### 2. Configure Authentication

By default, Log View Web enforces a **fail-closed security model** and requires authentication. Choose one of the following approaches:

#### Option A: Local User Account (Default)

Create a `users.yaml` file in your working directory:

```yaml
users:
  admin: 'PASTE_THE_COMPLETE_GENERATED_HASH_HERE'
```

Generate the password hash using the interactive CLI utility:

On **Linux / macOS (bash)**:

```bash
./.venv/bin/python -m log_view_web.passwords
```

On **Windows (PowerShell)**:

```powershell
.\.venv\Scripts\python.exe -m log_view_web.passwords
```

Paste the printed PBKDF2-SHA256 hash into `users.yaml`.

#### Option B: Anonymous Mode (Hobbyist / Homelab Use)

For single-user local setups or trusted homelab networks where authentication is not required, enable anonymous access in `log-view-web.yaml`:

```yaml
auth:
  anonymous: true
```

#### Option C: Enterprise Providers (LDAP / Active Directory & Microsoft Entra ID)

Configure external identity providers in `log-view-web.yaml` (see [Authentication Configuration](#authentication-configuration)).

### 3. Launch the Server

On **Linux / macOS (bash)**:

```bash
./.venv/bin/python -m log_view_web
```

On **Windows (PowerShell)**:

```powershell
.\.venv\Scripts\python.exe -m log_view_web
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) in your web browser and sign in.

To make the built-in development server accessible from other devices on the
network, add `--bind-all`:

```bash
./.venv/bin/python -m log_view_web --bind-all
```

This listens on all network interfaces (`0.0.0.0`). Only use it on a trusted
network; use the production deployment below for internet-facing access.

---

## Production Deployment with Gunicorn and Nginx

The built-in server is intended for local use. In production, run Log View Web behind an HTTPS reverse proxy. Install Gunicorn and the Redis queue extra:

```bash
./.venv/bin/pip install gunicorn -e ".[redis]"
```

### Single Application Process

Gunicorn creates one Python worker by default. A single worker does not require a message queue:

```bash
./.venv/bin/gunicorn \
  --workers 1 \
  --threads 100 \
  --bind 127.0.0.1:8000 \
  "log_view_web:create_app()"
```

Keep `--workers 1` for each Gunicorn instance. Flask-SocketIO does not support Gunicorn's internal multi-worker load balancing for this use case. To use multiple CPU cores or provide redundancy, start multiple single-worker Gunicorn instances on different ports and place them in the same Nginx upstream instead of increasing `--workers`.

### Multiple Application Processes

When more than one Log View Web process can handle requests, all processes must use the same message queue and channel. Install and run Redis separately, then add this to `log-view-web.yaml`:

```yaml
socketio:
  message_queue: 'redis://127.0.0.1:6379/0'
  channel: 'log-view-web'
```

Start one single-worker instance per port, for example:

```bash
./.venv/bin/gunicorn --workers 1 --threads 100 --bind 127.0.0.1:8001 "log_view_web:create_app()"
./.venv/bin/gunicorn --workers 1 --threads 100 --bind 127.0.0.1:8002 "log_view_web:create_app()"
```

All instances must use the same configuration, message queue, `LOG_VIEW_WEB_DATABASE`, and `LOG_VIEW_WEB_AUTH_DATABASE`. These SQLite database files can be shared by processes on one host. Do not place them on a network filesystem; the current SQLite-backed settings and authentication stores make this topology suitable for multiple processes on one host, not multiple application hosts.

### Nginx Reverse Proxy

Socket.IO requires HTTP/1.1 WebSocket upgrade headers. Multiple application processes also require sticky routing so all requests from a client reach the same process:

```nginx
upstream log_view_web {
    # Required when this upstream contains multiple application processes.
    ip_hash;
    server 127.0.0.1:8001;
    server 127.0.0.1:8002;
}

server {
    listen 443 ssl;
    server_name logs.example.com;

    ssl_certificate /etc/letsencrypt/live/logs.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/logs.example.com/privkey.pem;

    location /socket.io {
        proxy_pass http://log_view_web;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
        proxy_read_timeout 600s;
        proxy_send_timeout 600s;
    }

    location / {
        proxy_pass http://log_view_web;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

If only one Gunicorn instance is used, point `proxy_pass` directly to `http://127.0.0.1:8000` or keep an upstream with one server; `ip_hash` and the message queue are then unnecessary. When Nginx terminates HTTPS, set `LOG_VIEW_WEB_COOKIE_SECURE=true` (or `auth.cookie_secure: true`) so authentication cookies are only sent over HTTPS. Restrict the Gunicorn ports and Redis to localhost or a private network.

---

## Configuration

Log View Web is configured via `log-view-web.yaml` in the working directory (copy from `log-view-web.example.yaml`).

### Example `log-view-web.yaml`

```yaml
# Default number of physical lines retained in the viewer buffer (1 to 1,000,000)
line_buffer_size: 10000

# Configured server log locations
locations:
  - id: application
    name: Application logs
    base_path: '/var/log/application'
    selectors:
      - '.*\.log'
      - 'application\.log\.\d+'
    rolled_files:
      - pattern: '(?P<stem>.+)\.\d{4}-\d{2}-\d{2}(?:[T_-]\d{2}(?:[-:]?\d{2}){2})?(?:\.\d+)?\.log(?:\.gz|\.tar\.gz)?'
        log_file: '\g<stem>.log'
      - pattern: '(?P<base>.+\.log)\.\d+(?:\.gz|\.tar\.gz)?'
        log_file: '\g<base>'

  - id: service
    name: Service logs
    base_path: '/var/log/service'
    selectors:
      - '(?i).*\.log'

  # Remote host log location (queried via log-view-agent over gRPC)
  - id: remote-node-1
    name: Production Worker Node 1
    type: remote
    host: '192.168.1.50:50051'
    auth_key: 'your-secure-token'
    insecure_skip_verify: true
    selectors:
      - '.*\.log'
```

### Location Options

- `id`: Unique identifier for the location (alphanumeric, hyphens, underscores).
- `name`: Display name shown in the UI sidebar (optional, defaults to `id`).
- `type`: Location type (`local` or `remote`, optional, defaults to `local`).
- `base_path`: Directory path on the local server containing log files (required for local locations).
- `host`: Address and port of the remote `log-view-agent` instance (e.g. `192.168.1.50:50051`, required for remote locations).
- `auth_key`: Shared token or API key for remote agent authentication (required for remote locations).
- `insecure_skip_verify`: Allow self-signed TLS certificates for remote agents (optional boolean, default `false`).
- `timeout`: Request timeout in seconds for remote agent calls (optional float, default `10.0`).
- `selectors`: List of Python regular expressions matched against immediate filenames.
- `rolled_files`: Rules mapping archived/rolled filenames back to their active parent log.

### Authentication Configuration

By default, authentication reads from `users.yaml`. You can customize authentication providers, enable SSO, or configure anonymous access under the `auth:` block in `log-view-web.yaml`:

```yaml
auth:
  # Optional cookie security flag; defaults to false (can also be set via LOG_VIEW_WEB_COOKIE_SECURE=true)
  cookie_secure: false

  # Optional opt-in for unauthenticated / homelab operation (defaults to false)
  # anonymous: true

  # Pluggable authentication providers (evaluated in order)
  providers:
    # 1. Local YAML user credentials (default if providers list is omitted)
    - type: local
      id: local
      name: Local accounts
      users_file: users.yaml

    # 2. LDAP / Active Directory provider (requires `pip install -e ".[ldap]"`)
    - type: ldap
      id: activedirectory
      name: Corporate AD
      server_url: ldap://ldap.example.com:389
      # Direct bind template (e.g. {username}@domain.com or uid={username},ou=users,dc=example,dc=com)
      user_dn_template: '{username}@example.com'
      # Or search-then-bind workflow:
      # search_base: "ou=users,dc=example,dc=com"
      # search_filter: "(&(objectClass=user)(sAMAccountName={username}))"
      # bind_dn: "cn=readonly,dc=example,dc=com"
      # bind_password: "secretpassword"
      use_ssl: false
      start_tls: false
      tls_validate: true

    # 3. Microsoft Entra ID (OIDC / OAuth2) Single Sign-On (requires `pip install -e ".[oidc]"`)
    - type: oidc
      id: entraid
      name: Sign in with Microsoft
      tenant_id: 'your-azure-tenant-id-guid'
      client_id: 'your-app-registration-client-id'
      client_secret: 'your-app-registration-client-secret'
      scopes:
        - openid
        - profile
        - email
```

### Optional Message Queue (Multi-Process Deployments)

For multi-process deployments behind a load balancer, configure a shared message queue for Socket.IO synchronization. Every process must use the same queue URL and channel, and the reverse proxy must use sticky routing as shown in [Production Deployment with Gunicorn and Nginx](#production-deployment-with-gunicorn-and-nginx):

```yaml
socketio:
  message_queue: 'redis://localhost:6379/0'
  channel: 'log-view-web'
```

Supported message broker extras:
- **Redis:** `pip install -e ".[redis]"` (`redis://localhost:6379/0`)
- **RabbitMQ (AMQP):** `pip install -e ".[kombu]"` (`amqp://localhost:5672//`)
- **Apache Kafka:** `pip install -e ".[kafka]"` (`kafka://localhost:9092`)

---

## Environment Variables

You can customize runtime file paths and settings using environment variables:

| Environment Variable | Default Value | Description |
| --- | --- | --- |
| `LOG_VIEW_WEB_CONFIG` | `log-view-web.yaml` | Path to the YAML server configuration file. |
| `LOG_VIEW_WEB_USERS` | `users.yaml` | Path to the YAML user credentials file. |
| `LOG_VIEW_WEB_DATABASE` | `instance/settings.sqlite3` | Path to the SQLite settings and saved filters database. |
| `LOG_VIEW_WEB_AUTH_DATABASE` | `instance/auth.sqlite3` | Path to the SQLite session and rate-limiting database. |
| `LOG_VIEW_WEB_COOKIE_SECURE` | `false` | Set to `true` when running behind an HTTPS reverse proxy. |

---

## Authentication & Security

- **Fail-Closed Security Boundary:** If `users.yaml` is missing or empty and no external identity providers are configured, Log View Web fails closed to prevent accidental data disclosure on shared networks.
- **Multi-Provider Architecture:** Modular authentication pipeline supporting Local YAML credentials, LDAP/Active Directory direct or search-bind, and Microsoft Entra ID (OIDC) Single Sign-On.
- **Opt-In Anonymous Mode:** Set `auth.anonymous: true` to bypass authentication for single-user hobbyist and homelab setups while retaining unified session tokens and CSRF protection.
- **Password Hashing:** Local credentials use PBKDF2-SHA256 (`600,000` iterations by default) with constant-time verification.
- **Session Tokens:** Cryptographically random, opaque session tokens stored in `HttpOnly, SameSite=Lax` cookies with server-side hash verification in SQLite.
- **CSRF Protection:** All state-changing API endpoints and Socket.IO connections require a session-bound CSRF token.
- **Rate Limiting:** Failed login attempts are throttled per client IP address.

---

## Third-Party Libraries & Licenses

Log View Web is built on the following open-source libraries:

### Backend Libraries (Python)

| Library | License | Main URL | Purpose |
| --- | --- | --- | --- |
| **Flask** | BSD-3-Clause | [https://flask.palletsprojects.com/](https://flask.palletsprojects.com/) | WSGI web framework and REST API backend |
| **Flask-SocketIO** | MIT | [https://flask-socketio.readthedocs.io/](https://flask-socketio.readthedocs.io/) | Real-time WebSocket integration for live log streaming |
| **simple-websocket** | MIT | [https://simple-websocket.readthedocs.io/](https://simple-websocket.readthedocs.io/) | Simple WebSocket server implementation for Python |
| **PyYAML** | MIT | [https://pyyaml.org/](https://pyyaml.org/) | YAML parsing for configuration and user account files |
| **regex** | Apache-2.0 / CNRI | [https://github.com/mrabarnett/mrab-regex](https://github.com/mrabarnett/mrab-regex) | Advanced regular expression engine with timeout support for parsing |
| **grpcio** | Apache-2.0 | [https://grpc.io/](https://grpc.io/) | gRPC client transport for remote log-agent communication |
| **protobuf** | BSD-3-Clause | [https://protobuf.dev/](https://protobuf.dev/) | Protocol Buffers serialization for remote log-agent communication |
| **Click** | BSD-3-Clause | [https://click.palletsprojects.com/](https://click.palletsprojects.com/) | Command-line interface utilities and password hashing CLI |
| **ldap3** *(optional)* | LGPL-3.0 / BSD | [https://github.com/cannatag/ldap3](https://github.com/cannatag/ldap3) | LDAP and Active Directory client for enterprise authentication |
| **Authlib** *(optional)* | BSD-3-Clause | [https://authlib.org/](https://authlib.org/) | OpenID Connect / OAuth2 client for Microsoft Entra ID SSO |
| **redis** *(optional)* | MIT | [https://github.com/redis/redis-py](https://github.com/redis/redis-py) | Redis client for multi-process Socket.IO message queue |
| **kombu** *(optional)* | BSD-3-Clause | [https://kombu.readthedocs.io/](https://kombu.readthedocs.io/) | AMQP/RabbitMQ messaging library for multi-process Socket.IO |
| **kafka-python** *(optional)* | Apache-2.0 | [https://github.com/dpkp/kafka-python](https://github.com/dpkp/kafka-python) | Apache Kafka client for multi-process Socket.IO |
| **pytest** *(dev)* | MIT | [https://pytest.org/](https://pytest.org/) | Automated unit and integration testing framework |

### Remote Agent Libraries (Go)

| Library | License | Main URL | Purpose |
| --- | --- | --- | --- |
| **github.com/kardianos/service** | MIT | [https://github.com/kardianos/service](https://github.com/kardianos/service) | Cross-platform service installation and lifecycle management |
| **google.golang.org/grpc** | Apache-2.0 | [https://google.golang.org/grpc](https://google.golang.org/grpc) | gRPC server and client framework for remote log access |
| **google.golang.org/protobuf** | BSD-3-Clause | [https://google.golang.org/protobuf](https://google.golang.org/protobuf) | Protocol Buffers runtime for generated agent messages |
| **github.com/golang/protobuf** *(indirect)* | BSD-3-Clause | [https://github.com/protocolbuffers/protobuf-go](https://github.com/protocolbuffers/protobuf-go) | Legacy Protocol Buffers compatibility support |
| **github.com/google/go-cmp** *(indirect)* | BSD-3-Clause | [https://github.com/google/go-cmp](https://github.com/google/go-cmp) | Go value comparison support used by protobuf dependencies |
| **golang.org/x/net** *(indirect)* | BSD-3-Clause | [https://cs.opensource.google/go/x/net/](https://cs.opensource.google/go/x/net/) | Extended networking packages used by gRPC |
| **golang.org/x/sys** *(indirect)* | BSD-3-Clause | [https://cs.opensource.google/go/x/sys/](https://cs.opensource.google/go/x/sys/) | Low-level operating-system interfaces used by Go dependencies |
| **golang.org/x/text** *(indirect)* | BSD-3-Clause | [https://cs.opensource.google/go/x/text/](https://cs.opensource.google/go/x/text/) | Extended text processing packages used by Go dependencies |
| **google.golang.org/genproto/googleapis/rpc** *(indirect)* | BSD-3-Clause | [https://github.com/googleapis/go-genproto](https://github.com/googleapis/go-genproto) | Generated Google API and RPC message definitions |

### Frontend Libraries (JavaScript / TypeScript)

| Library | License | Main URL | Purpose |
| --- | --- | --- | --- |
| **Vue.js (Vue 3)** | MIT | [https://vuejs.org/](https://vuejs.org/) | Reactive frontend UI framework |
| **Socket.IO Client** | MIT | [https://socket.io/](https://socket.io/) | Real-time WebSocket client for streaming live log updates |
| **Vite** *(dev)* | MIT | [https://vite.dev/](https://vite.dev/) | Frontend build tool and development server |
| **@vitejs/plugin-vue** *(dev)* | MIT | [https://github.com/vitejs/vite-plugin-vue](https://github.com/vitejs/vite-plugin-vue) | Single File Component (SFC) compilation support for Vite |
| **Playwright** *(dev)* | Apache-2.0 | [https://playwright.dev/](https://playwright.dev/) | End-to-end browser automation and integration testing |

---

## License

This project is licensed under the [MIT License](LICENSE). See the [LICENSE](LICENSE) file for the full copyright and permission notice.
