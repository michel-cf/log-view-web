# Log View Web

**Log View Web** is a lightweight, browser-based plain-text log viewer built with Python (Flask) and Vue.js. It allows developers and system administrators to inspect, live-tail, search, and filter server log files through an intuitive web interface without the complexity or resource footprint of heavy, centralized log ingestion platforms.

---

## Key Features

- **Real-Time Live Tail:** Stream active log files directly to your browser using WebSockets, with auto-scroll and automatic recovery across file rotation and truncation.
- **Configurable Server Log Locations:** Browse and load local log directories configured through a simple YAML file.
- **Historical Rolled Logs & Compressed Archives:** Group rolled log files beneath their parent log and stream compressed `.gz`, `.tar.gz`, and `.tgz` archives on the fly without extracting them to disk.
- **Structured Field Parsing & Color-Coded Levels:** Extract timestamp, log level, thread, class, database, and transaction ID fields into structured columns, with distinct severity highlighting and plain-text fallback for unmatched lines.
- **Custom Parser Engine with Live Previews:** Build and test custom regex parsers with named capture groups and `strptime` timestamp formats directly in the UI.
- **Advanced Tree-Based Filtering & Search:** Combine field constraints with literal, wildcard, and regular expression message searches using nested `AND` and `OR` logic trees.
- **Multiline & Stack Trace Grouping:** Continuation lines and stack traces remain grouped with their parent log entry during search and filtering.
- **Saved Filters & Bookmarkable URLs:** Save reusable filter definitions, share exact views using URL parameters, and automatically preserve local drafts in browser storage.
- **Lightweight Authentication & Security:** Password-protected access with PBKDF2-SHA256 password hashing, CSRF protection, and HttpOnly session cookies.

---

## Documentation

- **[User Guide](USER_GUIDE.md):** Detailed guide on using the web interface, searching, filtering, log parsing, live tailing, and managing saved filters.
- **[Developer Guide](DEVELOPER_GUIDE.md):** Instructions for setting up a local development environment, building frontend assets, running test suites, and project architecture.

---

## Prerequisites

### For Running the Application

- **Python:** 3.12 or later

*(Node.js is **not** required to run Log View Web, as compiled frontend assets are bundled with the backend).*

### For Development & Building from Source

- **Python:** 3.12 or later
- **Node.js:** 22 or later (with `npm`)

*(See the [Developer Guide](DEVELOPER_GUIDE.md) for full development environment setup).*

---

## Quick Start

### 1. Install the Application

Create a virtual environment and install the package:

On **Linux / macOS (bash)**:

```bash
python3 -m venv .venv
./.venv/bin/pip install -e .
```

On **Windows (PowerShell)**:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

### 2. Configure an Initial User Account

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
```

### Location Options

- `id`: Unique identifier for the location (alphanumeric, hyphens, underscores).
- `name`: Display name shown in the UI sidebar (optional, defaults to `id`).
- `base_path`: Directory path on the server containing log files.
- `selectors`: List of Python regular expressions matched against immediate filenames.
- `rolled_files`: Rules mapping archived/rolled filenames back to their active parent log.

### Optional Message Queue (Multi-Process Deployments)

For multi-process deployments behind a load balancer, configure a shared message queue for WebSocket synchronization:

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

- **User Accounts:** Defined in `users.yaml`. Accounts can be added, updated, or removed while the server is running without requiring a restart.
- **Password Hashes:** Computed with PBKDF2-SHA256 (`600,000` iterations by default).
- **Session Tokens:** Cryptographically random, opaque session tokens stored in `HttpOnly, SameSite=Lax` cookies with server-side hash verification.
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
| **Click** | BSD-3-Clause | [https://click.palletsprojects.com/](https://click.palletsprojects.com/) | Command-line interface utilities and password hashing CLI |
| **redis** *(optional)* | MIT | [https://github.com/redis/redis-py](https://github.com/redis/redis-py) | Redis client for multi-process Socket.IO message queue |
| **kombu** *(optional)* | BSD-3-Clause | [https://kombu.readthedocs.io/](https://kombu.readthedocs.io/) | AMQP/RabbitMQ messaging library for multi-process Socket.IO |
| **kafka-python** *(optional)* | Apache-2.0 | [https://github.com/dpkp/kafka-python](https://github.com/dpkp/kafka-python) | Apache Kafka client for multi-process Socket.IO |
| **pytest** *(dev)* | MIT | [https://pytest.org/](https://pytest.org/) | Automated unit and integration testing framework |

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
