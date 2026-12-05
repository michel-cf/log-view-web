# Log View Web

A lightweight Flask and Vue application for viewing plain-text log files in a
browser. Phase 2 is complete for single-user Windows/loopback use. The viewer
retains a configurable buffer of physical lines (10,000 by default).
Named parsing formats display fields separately
and color-code standard log levels while preserving unmatched lines as plain
text. The original format documented in `docs/specs/PHASE1A.md` remains the default.

[Phase 1B](./docs/specs/PHASE1B.md) adds date-time, thread, level, and
class filters, plus literal, wildcard, and regex message search with grouped
`AND`/`OR` conditions over the current buffer. These limits describe the current
prototype, not the long-term product direction.

[Phase 2's first increment](./docs/specs/PHASE2.md) adds YAML-configured local
log locations and a file sidebar. [Part 2](./docs/specs/PHASE2B.md) adds
SQLite-backed per-file parser settings editable in the viewer. Global
**Configuration** now manages user-defined formats with live parser previews.
Main server files also support live tailing over Flask-SocketIO WebSockets,
with automatic filtering and an auto-scroll toggle.

Saved filters and settings persist in SQLite; file/filter URLs and browser-local
drafts provide state recovery. See the [Phase 2 completion record](#phase-2-completion-record).
YAML-backed authentication now protects the viewer's data and live tails.
Roles, per-user settings isolation, and per-user log-file history are not included.

## Prerequisites

- Python 3.12 or later
- Node.js 22 or later

## Development setup

On Linux / macOS (bash):

```bash
python3 -m venv .venv
./.venv/bin/pip install -e ".[dev]"
cd src/frontend
npm install
npm run build
cd ../..
./.venv/bin/python -m log_view_web.passwords
# Create users.yaml with your username and the printed hash (see Authentication).
./.venv/bin/python -m log_view_web
```

On Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Set-Location .\src\frontend
npm.cmd install
npm.cmd run build
Set-Location ..\..
.\.venv\Scripts\python.exe -m log_view_web.passwords
# Create users.yaml with your username and the printed hash (see Authentication).
.\.venv\Scripts\python.exe -m log_view_web
```

Open `http://127.0.0.1:5000`. Rebuild the frontend after changing Vue files.

## Authentication

Accounts are stored in `users.yaml` in the working directory (ignored by Git).
Create it before starting Flask:

```yaml
users:
  alice: 'PASTE_THE_COMPLETE_GENERATED_HASH_HERE'
  bob: 'PASTE_ANOTHER_GENERATED_HASH_HERE'
```

Generate each hash using the interactive utility:

```powershell
.\.venv\Scripts\python.exe -m log_view_web.passwords
```

It prompts twice without displaying the password or placing it in shell history.
Only the hash is printed. The installed command
`.\.venv\Scripts\log-view-web-password.exe` is equivalent. For automation:

```powershell
.\.venv\Scripts\python.exe -m log_view_web.passwords --password 'your-password'
```

**Argument mode exposes the password in shell history and process arguments.**
Prefer the interactive prompt. Hashes use Django-compatible
`pbkdf2_sha256$iterations$salt$base64_digest`, with a random 22-character salt
and 600,000 iterations by default. `--iterations` accepts 600,000 through
10,000,000. Existing PBKDF2-SHA256 hashes retain their encoded iteration count;
generate and replace old hashes manually to upgrade them. Plaintext passwords,
unsupported algorithms, malformed hashes, and duplicate YAML keys are rejected.
Usernames are case-sensitive; there are no default accounts or roles.
`users: {}` disables all accounts.

Select another account file with
`$env:LOG_VIEW_WEB_USERS = 'C:\settings\users.yaml'`.
**Account edits require no restart:** the file is reread for each credential
check and authenticated HTTP request, and during each live-tail iteration.
New accounts can log in immediately. Removing an account or changing its hash
invalidates its sessions on the next check; active tails stop on their next
iteration (normally within half a second, excluding an in-flight file read).
Use atomic file replacement when editing to avoid exposing partial YAML.
A missing/invalid file prevents startup; if it becomes unavailable or invalid
while running, access fails closed with an explicit error until corrected.
Unchanged accounts retain their sessions across valid edits.

Sign in through the browser and use **Sign out** to revoke the current session.
Sessions expire after eight hours without sliding renewal. Opaque session
tokens are held in HttpOnly, SameSite=Lax cookies; only token digests are stored
server-side in `auth.sqlite3` beside the settings database. Override its path
with `LOG_VIEW_WEB_AUTH_DATABASE`. All workers must share the same accounts file
and authentication database so logout and credential changes apply everywhere.
The SQLite file is session/throttle state only; accounts and password hashes
remain in YAML. Protect both files with operating-system permissions and keep
them outside configured log directories.

Every data endpoint requires authentication, including uploads, locations,
parser configuration, and saved filters. Writes and Socket.IO connections also
require a session-bound CSRF token. Socket events and ongoing tails recheck
session validity, including logout and expiry. Only the login shell/static
assets, session bootstrap, and login endpoint are public. Responses are marked
`no-store`. Login errors do not distinguish unknown users from wrong passwords;
ten failed attempts per client address per minute trigger a temporary limit.
A successful login clears that address's counter.

For API clients, first `GET /api/auth/session`, retain its cookie and
`csrf_token`, then `POST /api/auth/login` with JSON `username`/`password` and an
`X-CSRF-Token` header. Retain the rotated cookie and token from the login response.
Send that header on subsequent writes, including `POST /api/auth/logout`;
Socket.IO receives the same token as `auth: { csrf_token: ... }`.

This remains a local development launcher. Before exposing it remotely, use a
production server behind HTTPS and set `$env:LOG_VIEW_WEB_COOKIE_SECURE = 'true'`
(restart required). The default `false` supports loopback HTTP development only.
Configure trusted proxy handling and edge rate limits deliberately; the app uses
the immediate peer address and does not trust forwarded IP headers by default.
All authenticated users have equal access to configured logs and shared
settings/filters. Browser-local filter drafts also remain shared within a browser
profile; this version does not provide per-user data isolation.

### Preparing for Git

The root `.gitignore` excludes virtual environments, Python build/cache files,
frontend dependencies/build output, test reports, IDE files, local logs,
SQLite databases and sidecars, `.env` files, and the machine-local
`log-view-web.yaml` and `users.yaml`. Keep dependency manifests, `package-lock.json`, source,
documentation, and intentional log fixtures under `tests\fixtures\logs` in Git.
Copy `log-view-web.example.yaml` to the ignored `log-view-web.yaml` after a
fresh checkout, then customize the local copy.
Review fixture contents and staged files for sensitive data before the first
commit; ignore rules do not remove files already tracked. No repository
initialization is required to run the application.

## Configured log locations

Copy `log-view-web.example.yaml` to the ignored `log-view-web.yaml` in the
project root and configure your directories (`locations: []` enables uploads
only).
Paths refer to the machine running Flask, not the browser.
For example:

```yaml
locations:
  - id: application
    name: Application logs
    base_path: 'C:\logs\application'
    selectors:
      - '.*\.log'
      - 'application\.log\.\d+'
  - id: service
    name: Service logs
    base_path: 'C:\logs\service'
    selectors:
      - '(?i).*\.log'
```

Each selector is a Python regular expression, matched against the **whole
filename**, not the path. Selectors are OR alternatives and case-sensitive
unless you use `(?i)`. Only immediate regular files are listed; subdirectories
and symlinks are not followed. Use single-quoted YAML strings to preserve
backslashes. Relative base paths resolve beside the configuration file.
IDs must be unique and use letters, digits, underscores, or hyphens.
`name` is optional and defaults to the ID.

Restart Flask after editing configuration. Expand a location under **Files**,
then click a filename to load it. **Refresh files** rescans locations for added,
removed, or resized files; it does not reload configuration or the open log.
**Upload file**, beside **Refresh files**, opens the local file picker popup.
Choose a UTF-8 text log and select **Load log**; the popup closes after a
successful load and stays open to show errors if loading fails.
Main, uncompressed files open as live tails; rolled files and uploads remain
snapshots. Missing or unreadable directories show
errors without hiding other locations. Uploads, parsing, and buffered search
continue to work; successful loads reset unsaved filters and failed loads preserve
the current view. A configured file's URL includes its location and filename,
so reloading, bookmarking, or sharing the URL opens that file automatically.

By default Flask reads `log-view-web.yaml` from its working directory. To
choose another configuration:

```powershell
$env:LOG_VIEW_WEB_CONFIG = 'C:\settings\log-view-web.yaml'
.\.venv\Scripts\python.exe -m log_view_web
```

A missing default file leaves uploads available with no configured locations.
An explicitly selected missing file, invalid YAML/schema, duplicate keys, or
invalid regex prevents startup with an error. Configuration is trusted local
administrator input. Keep the development launcher bound to loopback; remote
deployment requires HTTPS and appropriate production-server configuration.
Every authenticated account can read the configured logs.

### Buffer settings

The optional top-level YAML `line_buffer_size` sets the default number of
retained physical lines (10,000 when omitted). Values must be integers from
1 to 1,000,000. **Configure current log file** opens per-file settings; use
**Buffered lines for this file**, then **Save and apply settings** to reload
with a SQLite-backed override. Configured rolls share the parent log's format
and buffer preference; uploads use their basename. Search and multiline grouping
remain limited to this buffer, even when a larger limit is selected.

## Live tail

Opening a main, uncompressed server file automatically starts a WebSocket
subscription using Flask-SocketIO. The server checks for appended bytes every
half second and pushes changes; the browser does not poll HTTP endpoints.
Use the Socket.IO-aware `python -m log_view_web` launcher shown above
(`--port 5001` selects another port). The local threaded server supports
WebSockets through `simple-websocket`; no Redis or eventlet is required.
For Vite development, `npm.cmd run dev` proxies both `/api` and `/socket.io`
to port 5000. Proxies in front of Flask must support WebSocket upgrades.

Live views retain the **latest physical lines up to the configured buffer size**,
preserving their file line numbers. Rolled files, compressed files, and uploads
retain the **first lines up to that limit**. Both default to 10,000 lines.
Rolled-file eligibility follows the
configured `rolled_files` mappings, not a filename heuristic.

**Auto-scroll: On/Off** controls scrolling independently of live updates.
It defaults to On; turn it off to read older buffered lines while new lines
continue arriving. The last applied filter tree (including a named filter)
is automatically rerun against new content. Draft edits still require
**Apply**. Continuations update their owning entry's message search, so an
incoming stack trace can make the whole entry appear or disappear.

The tail follows the main filename across replacement and truncation. Partial
lines are updated in place, including split UTF-8 characters. A briefly missing
file during rotation shows a waiting message and resumes when it reappears.
Connection failures are visible and reconnect automatically; reconnects replace
the bounded buffer with a fresh tail to avoid duplicates and catch up.
Read/encoding errors stop that subscription with a visible error; reload the
file to retry. Changing files or leaving the page releases the subscription.
Logs older than the retained buffer are not recovered or searched.

### Optional message queue for multiple processes

For multiple server processes, configure a shared message queue so
Flask-SocketIO can coordinate broadcasts and rooms. Add this optional top-level
section beside `locations` in `log-view-web.yaml`:

```yaml
socketio:
  message_queue: 'redis://localhost:6379/0'
  channel: 'log-view-web'
```

| Queue | Example `message_queue` | Install client dependency |
| --- | --- | --- |
| Redis | `redis://localhost:6379/0` (or `rediss://` for TLS) | `.\.venv\Scripts\python.exe -m pip install -e ".[redis]"` |
| RabbitMQ | `amqp://localhost:5672//` | `.\.venv\Scripts\python.exe -m pip install -e ".[kombu]"` |
| Kafka | `kafka://localhost:9092` | `.\.venv\Scripts\python.exe -m pip install -e ".[kafka]"` |
| Other Kombu queues | Transport-specific URL from the Kombu documentation | Install `.[kombu]` and any transport-specific dependencies |

The URL is passed directly to Flask-SocketIO; it selects Redis, Kafka, or
Kombu's queue manager. There is no fixed transport allowlist in the YAML loader.
Transport support and connection options follow the installed queue library.
Run the broker separately; installing a client extra does not start a broker.
An unavailable dependency or invalid queue configuration is not silently
replaced with an in-process queue. Connection failures are reported by the
queue library (some backends connect lazily when clients first connect).

Omit `socketio`, use `socketio: {}`, or set `message_queue: null` to retain
single-process behavior without queue dependencies. `channel` is optional and
defaults to Flask-SocketIO's `flask-socketio`; specifying it requires a queue
URL. All processes in one deployment must share the queue and channel.
Use different channels for independent deployments sharing a broker.
Restart every process after changing these settings. Protect YAML files
containing broker credentials and do not commit those credentials.

A queue alone does not configure a multi-process deployment: use a
WebSocket-capable server and a load balancer with sticky sessions. With
Gunicorn, use multiple single-worker instances behind that load balancer,
not `-w N`. Each process also needs the same log paths, YAML configuration,
parser definitions, and saved settings; the broker does not replicate files or
SQLite settings. Tail subscriptions remain local to their connection's
process and resynchronize on reconnect. The provided `python -m log_view_web`
launcher remains a single-process, loopback development server.

See the [Flask-SocketIO multi-worker deployment guide](https://flask-socketio.readthedocs.io/en/latest/deployment.html#using-multiple-workers)
and [Kombu connection URL documentation](https://docs.celeryq.dev/projects/kombu/en/stable/userguide/connections.html#urls).

## Rolled and compressed files

Add `rolled_files` beside `selectors` in a location. Each rule maps a rolled
filename back to its normal log using a regex and replacement:

```yaml
locations:
  - id: application
    base_path: 'C:\logs\application'
    selectors:
      - '.*\.log'
    rolled_files:
      - pattern: '(?P<stem>.+)\.\d{4}-\d{2}-\d{2}(?:[T_-]\d{2}(?:[-:]?\d{2}){2})?(?:\.\d+)?\.log(?:\.gz|\.tar\.gz)?'
        log_file: '\g<stem>.log'
      - pattern: '(?P<base>.+\.log)\.\d+(?:\.gz|\.tar\.gz)?'
        log_file: '\g<base>'
```

The first rule groups `product-information.2026-11-10.log.gz` beneath
`product-information.log`. It also covers plain or `.tar.gz` files,
date-time stamps such as `2026-11-10_15-31-35`, and a size-roll number after
the stamp, such as `product-information.2026-11-10T153135.2.log.gz`.
The second groups `application.log.1`, `.2.gz`, and `.10.tar.gz` beneath
`application.log`. Spaces in names are supported.

Rules full-match filenames, in order; the first match wins and takes precedence
over normal selectors. The reconstructed `log_file` must match a normal selector
and be a filename, not a path or another roll. No rule is needed for ungrouped
files. For dates *after* `.log`, add a rule such as:

```yaml
      - pattern: '(?P<base>.+\.log)\.\d{4}-\d{2}-\d{2}(?:\.\d+)?(?:\.gz|\.tar\.gz)?'
        log_file: '\g<base>'
```

Restart Flask after changing the YAML. Expand **Rolled files (N)** below a log to
open individual snapshots. Files are not merged. Rolls remain available even
when the normal file is absent. Rolls sort naturally by filename (2 before
10; ISO dates ascending), and **Refresh files** updates their list.
Discovery remains within the same directory; subdirectories are not scanned.

Both server files and uploads support plain text, `.gz`, `.tar.gz`, and `.tgz`
(include `.tgz` in your regex if needed). Compression is detected by extension.
Archives are streamed, never extracted to disk. Tar archives must contain
exactly one regular log file; empty/multi-file archives, links, unsafe paths,
corrupt data and invalid UTF-8 produce errors without replacing the current
view. Decompressed input is limited to **256 MiB**, including tar headers and
padding. The configured buffer limit applies to the decompressed log.
Sidebar sizes show on-disk bytes, not decompressed size.

See [rolled-file behavior](./docs/specs/ROLLED_FILES.md) for the full contract.

## Per-file parsing formats

Load a file, open **Configure current log file**, select **Parsing format for
this file**, then choose **Save and apply settings**.
Three default formats are seeded in SQLite:

| Format | Layout |
|--------|--------|
| Default (with database) | `2026-04-10T15:31:35,693 [worker-1] INFO example.Logger (Main) - Message` |
| Without database | `2026-04-10T15:31:35,693 [worker-1] INFO example.Logger - Message` |
| With transaction ID | `2026-05-29T11:07:53,483 [main] INFO txId=0e75bd46-f33f-489b-a7b1-ddd0a96b8ff1 example.Logger - Message` |

The existing parser remains the default for every file without a saved override.
Choose **Without database** for formats that omit `(Main)`, including padded
levels and classes ending in `.SysOut` or `.SysErr`. The viewer omits the
database field for these lines; field filtering and level colors still work.
Unmatched lines remain plain text. Format selection is explicit, not automatic
detection. Custom formats created in **Configuration** also appear in this list.

For logs containing `txId=...` between the level and class, choose **With
transaction ID**. The ID is displayed separately and exposed as
`parsed.transaction_id` in API responses (`null` for the other formats).
This format has no database field. Blank `txId=` values are valid and become
an empty string. Compact UUID lines such as
`INFOtxId=<UUID>com.example.Logger - Message` are also supported.

Applying a format reloads the current server file (or resubmits the loaded
browser File), saves the choice, and resets unsaved filters on success. Applicable
named filters are reapplied from their saved definitions. Selecting a
different upload without loading it does not change the file being configured.
Read/save failures retain the previous view and setting. Returning to
**Default (with database)** removes the saved override.

Preferences survive browser reloads and Flask restarts. Server files are
identified by absolute path, not just filename; uploads use their basename in
a separate namespace, so same-named uploads share a preference. Settings are
shared across authenticated accounts; separate user
profiles remain a later phase. YAML still controls allowed log locations.
Configured rolls share their original log's parser setting: saving from any
member affects subsequent loads of the whole family. Old individual-file
overrides are ignored once a file is grouped as a roll. Upload preferences
remain separate and use the complete uploaded filename, including compression
suffixes.

SQLite is provided by Python; no database server or additional dependency is
needed. Flask creates `instance\settings.sqlite3` relative to its working
directory on startup. Only settings are stored, never log contents. To use a
stable location regardless of the startup directory:

```powershell
$env:LOG_VIEW_WEB_DATABASE = 'C:\settings\log-view-web.sqlite3'
.\.venv\Scripts\python.exe -m log_view_web
```

The database directory must be writable. Invalid/unavailable databases fail
startup; runtime database errors are shown rather than silently losing settings.
Back up the SQLite file with Flask stopped to preserve parser definitions,
file settings, and saved filters.

## Global parser configuration

Use **Configuration**, to the right of **Log View Web**, to open the global
settings popup. **Parser formats** supports creating a blank parser, editing a
saved parser, or **Clone parser** to start from an existing definition without
changing the original. Every parser needs a unique name (up to 100 characters).
The three defaults are inserted into SQLite on first startup or migration;
existing per-file preferences and edits survive restarts.

A parser is a full-line regular expression with Python-style named captures.
`(?P<message>...)` is required; `date_time`, `thread`, `level`, `class_name`,
`database`, and `transaction_id` are optional. Use literals, alternatives,
optional sections and inline flags to describe arbitrary layouts, not just
rearrange predefined fields. Uncaptured fields remain empty or null. Cloning
the transaction-ID default also preserves its specialized captures for
attached UUIDs and blank IDs.

For example, to parse
`2026/05/27 13:12:04,014 CEST [worker] INFO example.Logger - Message`, use:

```text
(?P<date_time>\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2},\d+ CEST) \[(?P<thread>[^\]]+)\] (?P<level>\w+) (?P<class_name>\S+) - (?P<message>.*)
```

Set **Timestamp format** to `%Y/%m/%d %H:%M:%S,%f CEST`. This uses Python
`strptime` directives; `%f` accepts fractional seconds, `%z` accepts numeric
offsets, and zone abbreviations such as `CEST` can be literal text. To accept
multiple abbreviations without converting timezones, match the abbreviation
outside the `date_time` capture and omit it from the timestamp format.
Leave the format empty for timestamps already in the standard
`YYYY-MM-DDTHH:MM:SS,mmm` representation. Converted timestamps normalize to that
representation (millisecond precision) for display and date filtering, retaining
wall-clock time rather than converting to UTC. A timestamp that fails conversion
makes the line unmatched; original physical text remains available.

**Live parser test** starts with the first **10 physical lines** of the loaded
file, including decompressed files, independently of active search filters.
Changes to the pattern, timestamp format, or test text automatically refresh
the preview after a short typing delay. Replace the sample with your own text
when the opening lines are unrepresentative; **Use first 10 file lines** resets
it. Without a loaded file, enter any sample. Results show captured fields and
unmatched lines. Preview uses exactly the same parser as file loading and never
changes file settings, saves test text, or replaces the current view.

Patterns are limited to 10,000 characters, preview text to 100 lines / 100,000
characters, and each regex match to 50 ms; invalid definitions and timeouts show
errors rather than falling back to another parser. Matching uses the Python
`regex` package so time limits apply to both previews and actual file loads.

**Save parser** saves the global definition, not a file assignment. Choose it
with the per-file **Save and apply settings** control. Editing a shared
format affects all files assigned to it on their next load; the currently open
file is reloaded automatically when its format is edited, resetting unsaved filters on
success. A failed reload retains the old view and reports the error; the global
definition remains saved. Names, patterns, and timestamp formats are stored in
SQLite, never the sample text or log content.

## Filtering and search

To find a specific transaction, select **With transaction ID** and save/apply
the format. Then choose **Add filter**, set **Field** to **Transaction ID**,
**Operator** to **Equals**, paste the complete ID without `txId=`, and click
**Apply**. **Contains** supports partial IDs. Matching is case-sensitive and
does not match IDs mentioned only in a message or lines without a parsed ID.
Transaction filters can be combined with level, date-time, and other filters.
To find parsed lines whose transaction ID is blank, use **Equals** with an
empty value.

Load a log, then use **Add filter** to choose a field, operator, and value.
Sibling filters are OR alternatives; **Add child (AND)** adds constraints to
its parent. Clone, reorder, indent, disable or delete individual branches.
**Apply** evaluates the draft; **Clear** cancels searching and restores all
buffered lines. A successful new upload resets unsaved filters. A failed upload keeps
the previous view.

Text searches are case-sensitive and preserve spaces. Date-time values use
`YYYY-MM-DDTHH:MM:SS,mmm`, with inclusive range endpoints and no timezone
conversion. Message modes are:

- **Contains:** literal substring, including any `*` or `?` characters.
- **Wildcard:** whole-message match; `*` matches any text and `?` one character.
  Use `*timeout*` for a substring, or `\*`, `\?`, and `\\` for literals.
- **Regular expression:** JavaScript regex without `/` delimiters or flags;
  for example, `timeout|connection refused` or `^Send .*`.

Message searches also match original text on unparsed lines; other filters
require parsed fields. Only the configured retained buffer is searched (the
latest lines for live files, the first lines for snapshots).
Filtering runs in a cancellable browser worker with a 1,000 ms evaluation
limit. Invalid queries and timeouts show errors and preserve the last
successful results.

### Saved filter trees

Saving is optional: draft trees and **Apply** work without a name or a save.
The compact **Named filter tree** dropdown sits immediately left of **Add
filter**. Use **Save filter tree** on its right to open the save dialog,
enter a unique name (up to 100 characters), and choose:

- **Only this file**: the exact server file, including its rolled/compressed
  filename, or the uploaded basename in a separate upload namespace.
- **Main file and all rolled versions**: the configured main log and all
  its rolls in the same directory, using the YAML rolled-file rules. This
  option is unavailable for uploads, which have no configured family.
- **All log files**: any server file or upload.

**Named filter tree** lists applicable saved trees. Selecting one copies it
into the editor and applies it immediately. Edits remain local drafts;
**Apply** never overwrites a saved definition. Choose **Update saved filter**
to overwrite it, or give the edited tree another name and choose **Save as
new filter** to keep both. **Unsaved tree** detaches the name without losing
the draft; **Clear** removes the selection and restores all buffered lines.
**Revert to saved version** appears only when a selected saved filter has local
changes. It discards those edits, immediately applies the saved tree, and updates
the browser draft so the reverted version also survives refresh.

Named selections add `filter=<stable-id>` to the URL alongside `location` and
`file`. Every editor change is also stored in browser local storage, separately
for each URL's location, file, and filter ID (including unsaved trees). Reloading
the same page restores the latest draft and applies it if valid, even without
pressing **Apply** before refreshing. Different files or named filters in multiple
tabs do not overwrite each other's drafts; tabs with the same URL share the last
stored draft. **Clear** persists an empty tree. In a browser without a matching
draft, sharing that URL restores the saved definition. Renaming keeps the URL valid. Deleted or out-of-scope IDs
show an error rather than applying the wrong tree. Upload contents cannot be
restored by a URL: re-upload the matching file and select its saved tree.
Successful file/format loads reapply the selected saved tree if its scope still
matches; otherwise they clear the selection. Unsaved edits are reset by a
successful file/format load.

**Manage saved filters** opens every saved tree, including those outside the
current file's scope and when no file is loaded. Edit its name, scope and tree,
or delete it after confirmation. Updates retain the saved target unless the
scope changes; changing to a file/family scope targets the currently loaded
file. Deleting the selected definition detaches its name/URL but keeps the
current draft and results. Cancelled or failed deletions retain the definition.

Trees are shared by this local instance and persist in the same SQLite
database as parser settings. Stored trees include values (which may contain
sensitive search text), disabled branches and ordering, but not log contents.
The API exposes `GET/POST /api/saved-filters` and
`PUT/DELETE /api/saved-filters/<id>`. Writes accept `name`, `scope`
(`file`, `family`, `all`), `expression`, and, for new or changed scoped targets,
`source` (`{locationId, filename}` or `{kind: "upload", filename}`).
Log responses include `filter_context` with exact-file and configured-family
identities. Tree storage is limited to 1,000 nodes, 32 levels and 200,000
serialized characters; browser search syntax and execution limits still apply.

### Multiline entries and stack traces

A parsed line starts an entry. Every following line that does not match the
selected parser is its continuation until the next parsed line. Filtering any
header field (including transaction ID) or any part of the combined message
shows the complete entry: its header and all continuation lines. For example,
`Transaction ID equals <id>` plus `Message contains IOException` returns the
matching error and its complete stack trace.

Message matching joins continuation text with newlines, while display preserves
every original physical line and line number. Result counts remain physical
line counts. Unparsed lines before the first parsed entry remain independently
message-searchable. Grouping stops at the configured buffer boundary; it does
not make truncated lines searchable. See
[the multiline entry contract](./docs/specs/MULTILINE_ENTRIES.md).

## Planned file sources and search scope

The current implementation accepts browser uploads, rolled-file snapshots,
and live main files from configured local server directories. Future files
may reside on multiple servers rather than only on the host running the main
application; a lightweight agent or equivalent service may be installed on
remote servers to expose those files safely.

Future search must cover the entire available result, not only the current
retained buffer. The implementation may need server-side streaming,
indexing, or incremental search to support large and continuously growing
files without making the browser or application unresponsive.

## Verification

Run the backend tests with:

On Linux / macOS (bash):

```bash
./.venv/bin/pytest
```

On Windows (PowerShell):

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Run frontend unit tests, build production assets, and exercise the UI against
Flask in Chromium:

On Linux / macOS (bash):

```bash
cd src/frontend
npm test
npm run build
npm run test:browser
```

On Windows (PowerShell):

```powershell
Set-Location .\src\frontend
npm.cmd test
npm.cmd run build
npm.cmd run test:browser
```

The browser suite starts and stops its own Flask process on port `5057`,
which must be free. It uses the root `.venv` and the built frontend.
If Chromium is missing, run `npx playwright install chromium` (`npx.cmd` on Windows) from
`src/frontend`, then retry the browser suite.
The suite uses its own configuration and sample logs under `tests/fixtures/`,
not your configured directories. Backend tests use temporary SQLite databases;
browser tests use `src/frontend/test-results/settings.sqlite3` and `auth.sqlite3`.
Existing behavior tests sign in using test-only accounts; dedicated authentication
tests exercise anonymous access, CSRF, session revocation, and live account edits.
The public account in `tests/fixtures/users.yaml` is for tests only, never deployment.

### Phase 2 completion record

Verified on Windows on **2026-12-04**, against the existing single-user scope:

| Check | Command / procedure | Result |
| --- | --- | --- |
| Backend contracts and persistence | `.\.venv\Scripts\python.exe -m pytest` from the root | 318 passed, 1 skipped |
| Frontend units | `npm.cmd test` from `src\frontend` | 27 passed |
| Production assets | `npm.cmd run build` from `src\frontend` | Passed |
| Browser workflows through Flask | `npm.cmd run test:browser` from `src\frontend` | 45 passed |
| Actual process-restart recovery | Isolated database/configuration, real launcher, Chromium, same bookmarked URL after restart | Passed |

The skipped test creates a real symlink: Windows requires Developer Mode or
the relevant privilege, unavailable in this environment. The simulated symlink
metadata rejection test passed. Real-symlink verification remains an explicit
environment-dependent limitation, not an unreported pass.

### Linux compatibility verification record

Verified on Linux (Python 3.12) on **2026-12-05**:

| Check | Command / procedure | Result |
| --- | --- | --- |
| Backend contracts and test suite | `./.venv/bin/pytest` from the root | 349 passed, 0 skipped |
| Real symlink exclusion and rejection | `./.venv/bin/pytest tests/test_file_sources.py -k test_symlinks_are_not_listed_or_loaded` | Passed (1 passed, 0 skipped) |

On Linux, real symlinks are created and verified without special environment privileges.
`test_symlinks_are_not_listed_or_loaded` confirms that symlinked files in configured log
locations are excluded from directory listings (`GET /api/locations`) and rejected with a
`404` status when requested directly (`POST /api/locations/<id>/log`). All 349 backend tests
passed on Linux with zero failures and zero skipped tests.

The browser suite launches `python -m log_view_web` on loopback using built
assets and isolated fixtures. Coverage includes `GET /api/locations`,
`POST /api/locations/<id>/log`, uploads, rolled/compressed files, parser
configuration/preferences, saved-filter scopes, URL/draft restoration,
multiline matching, and live-tail regressions.

The separate restart smoke check used a temporary configuration/database and
log, not user data. To repeat: save a file's format and buffer size, create a
named filter, open its file/filter bookmark, and edit its browser draft without
saving. Stop and restart the launcher with the same database/configuration,
then reload the bookmark. Confirm settings and the named filter survive,
the same browser restores its draft, and a clean browser context restores the
saved definition. Finally verify a missing file and a deleted filter bookmark
show visible errors. All these checks passed; temporary fixtures were removed.

Basic error handling is complete within this scope:

| Acceptance condition | Existing verification |
| --- | --- |
| Invalid/missing explicit configuration and unusable databases fail startup clearly | `test_config.py`, `test_settings.py` |
| Invalid requests, unavailable/ineligible files, encoding and archive failures produce explicit errors | `test_routes.py`, `test_file_sources.py`, `test_archives.py`, `test_rolled_files.py` |
| Failed file loads/settings writes preserve prior view/preferences; database failures do not silently use defaults | `test_settings.py`, `test_saved_filters.py`, browser location/parser/filter tests |
| Invalid searches, malformed/blocked localStorage, and failed API operations stay visible and permit correction/retry | Frontend unit tests and browser search/saved-filter/parser tests |
| Live disconnects and rotation recover; unrecoverable reads show errors | `test_live.py`, frontend live-tail unit/browser tests |

Phase 2 is complete with no blocking failures found by these checks. Persistence
means shared SQLite settings/filters, URL selections, and browser-local drafts,
not saved upload contents or a full UI session. History follows Phase 3's user
system. Authentication, user isolation, remote sources, full-result search,
production deployment hardening, and measured performance/availability targets
are not claimed by this completion record.

## Project structure

- `.gitignore`: Generated files, private configuration, and local runtime data exclusions.
- `log-view-web.example.yaml`: Tracked configuration reference with safe defaults.
- `log-view-web.yaml`: Ignored machine-local configuration; copy from the example.
- `instance/settings.sqlite3`: Generated local settings database (not source-controlled).
- `users.yaml`: Ignored local account file containing encoded password hashes.
- `instance/auth.sqlite3`: Generated session and login-throttle state (not source-controlled).
- `src/log_view_web/`: Flask application, YAML/SQLite settings, file discovery, API, parsers, and reader.
- `src/frontend/`: Vue source and Vite build configuration.
- `src/frontend/tests/`: Search unit tests and browser/component regressions.
- `tests/`: Backend behavior and API contract tests.
- `.github/skills/`: Maintainer guidance for future implementation work.
- `docs/specs/`: Phase specifications.
