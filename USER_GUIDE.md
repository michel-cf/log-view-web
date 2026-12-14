# User Guide

This guide explains how to use the **Log View Web** browser interface to view, tail, search, filter, and parse log files.

---

## Table of Contents

1. [Accessing the Viewer & Signing In](#accessing-the-viewer--signing-in)
2. [Browsing & Loading Log Files](#browsing--loading-log-files)
   - [Configured Server Locations](#configured-server-locations)
   - [Working with File Tabs](#working-with-file-tabs)
   - [Remote Agent Locations](#remote-agent-locations)
   - [Uploading Local Log Files](#uploading-local-log-files)
   - [Rolled and Compressed Files](#rolled-and-compressed-files)
   - [Local File History](#local-file-history)
   - [Full-Screen Log View](#full-screen-log-view)
3. [Remote Log Reading Agent Setup](#remote-log-reading-agent-setup)
   - [Running the Go Agent](#running-the-go-agent)
   - [Installing as a Daemon / Service](#installing-as-a-daemon--service)
   - [Configuring Remote Locations](#configuring-remote-locations)
4. [Live Tailing & Auto-Scroll](#live-tailing--auto-scroll)
5. [Log Parsing & Buffer Settings](#log-parsing--buffer-settings)
   - [Default Parsing Formats](#default-parsing-formats)
   - [Configuring Per-File Settings](#configuring-per-file-settings)
   - [Creating Custom Parsing Formats](#creating-custom-parsing-formats)
   - [Live Parser Preview & Testing](#live-parser-preview--testing)
6. [Searching & Filtering Logs](#searching--filtering-logs)
   - [Adding Field Filters](#adding-field-filters)
   - [Message Search Modes](#message-search-modes)
   - [Tree-Based Logic (AND / OR Groups)](#tree-based-logic-and--or-groups)
   - [Multiline Entries and Stack Traces](#multiline-entries-and-stack-traces)
7. [Saved Filters & URL Bookmarks](#saved-filters--url-bookmarks)
   - [Saving and Scoping Filter Trees](#saving-and-scoping-filter-trees)
   - [Draft Recovery & URL Sharing](#draft-recovery--url-sharing)
   - [Managing Saved Filters](#managing-saved-filters)

---

## Accessing the Viewer & Signing In

Open the application URL in your web browser (by default: `http://127.0.0.1:5000`).

Depending on how your administrator configured authentication, sign in using one of the following methods:

### 1. Username & Password (Local Accounts & LDAP / Active Directory)
1. Enter your **Username** and **Password** (verified against local credentials or corporate LDAP/Active Directory).
2. Click **Sign in**.

### 2. Single Sign-On (Microsoft Entra ID / OIDC)
If corporate SSO is configured:
1. Click the **Sign in with Microsoft** (or configured SSO provider) button on the login screen.
2. Complete authentication on your organization's login portal.
3. You will be automatically redirected back to the Log View Web dashboard with an active session.

### 3. Anonymous Mode (Zero-Auth Deployments)
When `auth.anonymous: true` is configured for local or homelab environments:
- The login gate is bypassed automatically.
- A secure anonymous session is transparently issued upon page load, granting immediate access to the log viewer.
- The sign-out control is hidden during anonymous operation.

> **Session Security:**
> - Sessions remain valid for **8 hours** (tracked via secure HttpOnly session cookies).
> - Click **Sign out** in the top navigation bar at any time to invalidate your active session.
> - All mutations and real-time streaming connections enforce session-bound CSRF token validation.
> - Multiple failed login attempts trigger automated IP-based rate limiting.

---

## Browsing & Loading Log Files

The **Files** sidebar on the left displays all available log files and upload options.

### Configured Server Locations

- **Expand Folders:** Click on any location header to view the matching log files located in that directory on the server.
- **Select File:** Click on any filename to load its contents into the main viewer.
- **Refresh Files:** Click the **Refresh files** button above the sidebar to rescan server directories for newly added, removed, or resized files.

### Working with File Tabs

- Each configured file or local upload opens in a tab above the viewer. Click a tab to return to its loaded snapshot, filters, and search results without reading the file again.
- Click **New tab** to open an empty tab with the recent-file history. Only one empty tab can be open; clicking **New tab** again switches to it. Selecting a file that is not already open replaces the empty tab, while selecting an open file switches to its existing tab.
- Click the **x** on a tab to close it. Closing the selected tab activates the next tab, or the previous tab when the selected tab was last.
- Click **Close others** to keep only the selected tab, or **Close all** to clear the workspace.
- Only the selected configured file is stored in the browser URL. Refreshing the page therefore reopens that file as a single tab; other open tabs are intentionally not restored.
- Local uploads remain available as tabs only until the page is refreshed. Browsers do not allow applications to reopen local files automatically.
- Live tailing runs only for the selected tab and resumes when you return to a live configured log.

### Full-Screen Log View

After loading a log, click **View full screen** in the log header to expand the filter tree and log output across the full browser window. The wider layout displays the file details in a compact row, and the filter pane initially fits its current content. Filtering, saved-filter selection, file settings, live-tail controls, and log scrolling remain available in this view. Drag the horizontal divider between the filter tree and log to give either section more space. When the divider has keyboard focus, use the arrow or Page Up/Page Down keys to resize it.

Click **Exit full screen** or press **Escape** to return to the normal workspace.

### Remote Agent Locations

- **Remote Nodes:** Locations configured with `type: remote` connect to remote target hosts running the lightweight `log-view-agent`.
- **On-Demand (Lazy) Loading:** To optimize performance and minimize startup latency when monitoring multiple remote servers or directories with many files, remote file listings are loaded on demand rather than all at once on initial page load. File listing requests are triggered when:
  - You click and expand a remote location group in the sidebar.
  - You enter a search query in the file filter box (all remote location file lists are queried to find matching files).
  - You open a shared or bookmarked URL pointing directly to a specific remote log file.
- **Loading Indicators & Status:** While the remote agent is being queried, an inline *"Listing files..."* message is displayed beneath the location header.
- **Error Diagnostics & Resilience:** If a remote agent is offline, unreachable, or configured with an invalid authentication key, a descriptive error message (e.g., connection failure or authentication error) is displayed directly under the location header. Failed requests are not repeatedly retried on subsequent search keystrokes to prevent unnecessary network traffic, but can be retried at any time by clicking **Refresh files** or collapsing and re-expanding the location group.
- **Seamless Interaction:** Once loaded, remote files appear in the sidebar with sizes, rolled file hierarchies, snapshot browsing, and live tailing identical to local files.

### Uploading Local Log Files

1. Click **Upload file** at the top of the sidebar.
2. Select a plain-text log file or compressed archive from your local machine.
3. Click **Load log**.
4. The file will be loaded into the viewer as a static snapshot.

The upload dialog fits narrow screens, with controls wrapping as needed. Click
**Close** or press **Escape** to dismiss it when no upload is in progress.

### Rolled and Compressed Files

- **Rolled Snapshots:** Logs with configured rollover rules display an expandable **Rolled files (N)** list directly beneath the active log. Click any rolled file to view that historical snapshot.
- **Compressed Archives:** The viewer natively decompresses and streams `.gz`, `.tar.gz`, and `.tgz` files (up to 256 MiB decompressed). No manual extraction is needed.

Rollover rules may map files to a parent with a different extension, and the
parent does not need to exist. This is useful for Tomcat, where `catalina.out`
is the active file while Catalina history uses `.log`, and access logs may
only have dated filenames:

```yaml
locations:
  - id: tomcat
    name: Tomcat
    base_path: '/opt/tomcat/logs'
    selectors:
      - 'catalina\.out'
      - 'localhost\.log'
      - 'localhost_access_log\.txt'
    rolled_files:
      - pattern: 'catalina\.\d{4}-\d{2}-\d{2}\.log'
        log_file: 'catalina.out'
      - pattern: 'localhost\.\d{4}-\d{2}-\d{2}\.log'
        log_file: 'localhost.log'
      - pattern: 'localhost_access_log\.\d{4}-\d{2}-\d{2}\.txt'
        log_file: 'localhost_access_log.txt'
```

The two `localhost` parent entries are synthetic when those undated files are
absent. They appear as disabled **Not present** rows whose dated files remain
available in the expandable rolled-file list. Rolled files are snapshots, so
dated-only families are not live-tailed.

### Local File History

Successfully opened files are recorded in this browser's local storage, newest first. Opening a file again moves its entry to the top; only the 50 most recent files are retained. Failed loads do not change history.

Each entry stores the location's display name, the filename, and a reference containing the configured location ID and exact filename (including rolled or compressed filenames). Upload entries use the label **Uploaded files** and record the filename, size, and last-modified time instead: browsers do not expose a reusable local path, so an upload must be selected again. File contents are not stored in history.

When no log is loaded, including in an empty **New tab**, **Recent files** appears beneath **No log loaded**, showing the 10 most recent entries with their filenames and location names. Click **Show all** to expand the list, or **Show fewer** to collapse it. Select a configured file to open it and move it to the top of history; if that file is already open, its existing tab is selected instead. Selecting an upload opens the upload dialog so you can select the file again. If a configured file is no longer available, an error is shown and the history remains available to choose another file.

History survives page reloads, is shared by users of this browser profile on the same site, and is not synchronized to the server. Clearing the site's browser data removes it. If storage is unavailable or the history is damaged, an error is shown without preventing the log from opening.

---

## Remote Log Reading Agent Setup

Log View Web supports reading logs from remote Linux and Windows machines using a zero-dependency, standalone Go agent (`log-view-agent`).

### Running the Go Agent

Download or build the `log-view-agent` binary and launch it on the target host:

```bash
# Foreground execution with token authentication and restricted base directory
log-view-agent --listen 0.0.0.0:50051 --auth-key "your-secure-token" --base-dir "/var/log"
```

Available flags:
- `--listen`: TCP listen address (default `0.0.0.0:50051`).
- `--auth-key`: Shared token or API key required for all incoming gRPC connections.
- `--base-dir`: Restricts file access strictly to this directory tree, defending against path traversal.
- `--tls-cert` / `--tls-key`: Optional custom PEM certificate and private key. If omitted, self-signed TLS certificates are automatically generated.
- `--insecure`: Enable unencrypted plaintext gRPC (for testing/development only).

### Installing as a Daemon / Service

The agent includes built-in service lifecycle commands for Linux (systemd) and Windows (Service Control Manager):

```bash
# Register as a background service
sudo ./log-view-agent --listen 0.0.0.0:50051 --auth-key "secret" --base-dir "/var/log" service install

# Start the service
sudo ./log-view-agent service start

# Check service status
sudo ./log-view-agent service status

# Stop or uninstall the service
sudo ./log-view-agent service stop
sudo ./log-view-agent service uninstall
```

### Configuring Remote Locations

In your central `log-view-web.yaml`, add remote location entries:

```yaml
locations:
  - id: app-server-1
    name: Production App Server 1
    type: remote
    host: '192.168.1.100:50051'
    auth_key: 'your-secure-token'
    insecure_skip_verify: true # Allows self-signed agent TLS in private networks
    timeout: 10.0
    selectors:
      - '.*\.log'
    rolled_files:
      - pattern: '(?P<base>.+\.log)\.\d+(?:\.gz|\.tar\.gz)?'
        log_file: '\g<base>'
```

All log parsing formats, filters, and Socket.IO broadcasts remain centrally managed on the Log View Web server. Remote file listings are retrieved on demand when the location is expanded or searched, keeping the web interface responsive even with many remote locations.

---

## Live Tailing & Auto-Scroll

When you open an active, uncompressed server log file, the viewer automatically establishes a real-time WebSocket connection to stream new lines as they are written:

- **Near Real-Time Updates:** New log lines appear instantly without refreshing the page.
- **Auto-scroll Toggle:** Located in the top control bar.
  - **On (Default):** The viewer automatically scrolls to the bottom as new lines arrive.
  - **Off:** Freezes the scroll position so you can inspect historical lines while new lines continue buffering in the background.
- **Log Rotation & Truncation:** If a file is rotated or truncated by the server, the live tail detects the change and seamlessly resumes.
- **Dynamic Filtering:** Active filters automatically evaluate new incoming lines in real time.

---

## Log Parsing & Buffer Settings

### Default Parsing Formats

The viewer includes three built-in parser formats:

| Format Name | Expected Layout Example |
| --- | --- |
| **Default (with database)** | `2026-04-10T15:31:35,693 [worker-1] INFO example.Logger (Main) - Message` |
| **Without database** | `2026-04-10T15:31:35,693 [worker-1] INFO example.Logger - Message` |
| **With transaction ID** | `2026-05-29T11:07:53,483 [main] INFO txId=0e75bd46-f33f-489b-a7b1-ddd0a96b8ff1 example.Logger - Message` |

Parsed fields (Timestamp, Thread, Level, Class, Database, Transaction ID) are displayed in dedicated columns with color-coded severity badges (`INFO`, `WARN`, `ERROR`, `DEBUG`, etc.). Unmatched lines remain visible as plain text.

### Configuring Per-File Settings

1. Load a log file.
2. Click **Configure current log file** in the top navigation.
3. Choose the appropriate **Parsing format for this file**.
4. Adjust the **Buffered lines for this file** (default is 10,000 lines; up to 1,000,000 lines).
5. Click **Save and apply settings**.

Settings are persisted in SQLite and automatically restored whenever that file (or its rolled versions) is opened.

### Creating Custom Parsing Formats

1. Click **Configuration** in the top navigation bar.
2. In the **Parser formats** tab, click **New parser** (or **Clone parser** from an existing one).
3. Specify a unique **Parser name**.
4. Define a regular expression with Python-style named capture groups. The `(?P<message>.*)` group is required. The standard fields are:
   - `(?P<date_time>...)`
   - `(?P<level>...)`
   - `(?P<message>...)`
   Any other named group becomes a custom field using that group name. For example,
   `(?P<request_id>...)` adds a `request_id` field that can be displayed and filtered.
5. Specify a **Timestamp format** using `strptime` directives (e.g. `%Y/%m/%d %H:%M:%S,%f %Z`). Built-in parsers use `%Y-%m-%dT%H:%M:%S,%f`.
6. Click **Save parser**.

### Live Parser Preview & Testing

Inside the parser configuration modal:
- The **Live parser test** automatically parses the first 10 lines of the currently loaded log file.
- You can paste custom log samples into the text area to immediately verify regex extraction and timestamp parsing with real-time feedback.
- If the regular expression matches but the captured timestamp cannot be parsed, the preview identifies the timestamp as invalid and shows the incompatible **Timestamp format** instead of reporting a generic no-match result.
- For timestamps using `-` or `/` date separators, a `T` or space before the time, and optional milliseconds, the preview suggests the corresponding `strptime` format. Click **Use suggested format** to copy it into the field.

---

## Searching & Filtering Logs

Click **Add filter** above the log view table to open the filter builder.

### Adding Field Filters

Select any parsed field to filter on specific values:
- **Level:** `Equals` (e.g., `ERROR`, `WARN`).
- **Date-Time:** `Between`, `After`, `Before` (format: `YYYY-MM-DDTHH:MM:SS,mmm`).
- **Custom parser fields:** `Equals`, `Contains`, `Wildcard`, `Regular expression`.

### Message Search Modes

When filtering the **Message** field or a custom parser field, choose from:

1. **Equals:** Exact whole-field matching.
2. **Contains:** Literal substring matching (e.g., `Connection reset`).
3. **Wildcard:** Whole-field pattern matching using `*` (zero or more characters) and `?` (single character) (e.g., `*timeout*` or `user_?`).
4. **Regular expression:** JavaScript-compatible regular expression (e.g., `(NullPointer|IllegalArgument)Exception`).

Clear **Case sensitive** to match text without regard to letter case. Existing and newly created filters
remain case-sensitive by default.

> **Note:** Message searches evaluate both parsed log entries and unparsed plain-text lines.

### Tree-Based Logic (AND / OR Groups)

Build complex query trees directly in the visual builder:
- **OR Groups (Siblings):** Filters placed at the same level match if *any* condition is met.
- **AND Groups (Children):** Click **Add child (AND)** on any filter to nest conditions that must *all* match.
- **Manage Branches:** Clone, reorder, temporarily disable (toggle checkbox), or delete individual filter branches.
- Click **Apply** to run the filter over the buffered lines. Click **Clear** to remove all active filters.

### Multiline Entries and Stack Traces

The viewer groups unparsed continuation lines (such as Java stack traces or multiline error dumps) with their preceding header entry:
- Searching or filtering on any header field or message substring displays the entire entry, including all continuation lines.
- Original line numbers and physical formatting are preserved.

---

## Saved Filters & URL Bookmarks

### Saving and Scoping Filter Trees

1. Build your filter tree and click **Save filter tree**.
2. Enter a descriptive **Filter name**.
3. Choose the appropriate **Scope**:
   - **Only this file:** Available only when viewing this exact log file.
   - **Main file and all rolled versions:** Available across the main log and all its historical rolled archives.
   - **All log files:** Available globally across any log file or upload.
4. Click **Save**.

### Draft Recovery & URL Sharing

- **Shareable URLs:** Selecting a configured-file tab and a saved filter updates the browser URL with query parameters (e.g., `?location=app&file=server.log&filter=error-investigation`). Bookmarking, sharing, or refreshing this link restores that selected file and filter as one tab, not the other tabs in the current workspace.
- **Local Draft Recovery:** Unsaved filter modifications are automatically saved to your browser's local storage. Refreshing or reopening the page seamlessly restores your in-progress draft.
- **Revert to Saved Version:** If you modify a saved filter draft, click **Revert to saved version** to discard unsaved edits and restore the original saved definition.

### Managing Saved Filters

Click **Manage saved filters** in the filter bar to:
- Browse all saved filter definitions across all scopes.
- Edit names, change scopes, or modify filter expressions.
- Delete obsolete filters.
