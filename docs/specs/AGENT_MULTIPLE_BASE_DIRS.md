# Proposal: Serving Multiple Base Directories from One Log View Agent

## Status

Proposal only. This document does not change the current agent or web
configuration contract.

## Problem

The current `log-view-agent` accepts one `--base-dir` value and exposes files
directly below that directory. A web server that needs logs from two unrelated
directories on the same host must currently run two agent processes on
different ports.

The remote protocol already contains a `path` field on `ListFilesRequest`, but
the web client sends an empty path and file read requests accept only a single
filename. Consequently, the existing path field is not sufficient to expose
multiple configured roots safely.

## Goals

- Allow one agent process to serve multiple explicitly configured directories.
- Keep each directory isolated from the others.
- Preserve the current path-traversal and symlink protections.
- Let `log-view-web` present each remote directory as a separate location.
- Keep existing single-directory agents and configurations working.
- Avoid exposing arbitrary filesystem paths to remote clients.

## Recommended design

Configure named roots in the agent, with each root assigned a stable ID:

```yaml
roots:
  - id: application
    base_dir: /var/log/application
  - id: service
    base_dir: /var/log/service
```

The agent should continue accepting `--base-dir` as a compatibility shortcut
for one root, equivalent to:

```yaml
roots:
  - id: default
    base_dir: /var/log
```

The exact configuration format can be YAML, a repeated command-line option, or
a generated service configuration. The important contract is that roots are
administrator-defined and identified by opaque IDs; clients must never submit
host filesystem paths as root selectors.

## Protocol changes

Add a root identifier to requests and expose the configured roots through
status or a dedicated discovery RPC:

```protobuf
message RootInfo {
  string id = 1;
  string name = 2;
}

message ListRootsResponse {
  repeated RootInfo roots = 1;
}

message ListFilesRequest {
  string root_id = 1;
  string path = 2;
}

message ReadSnapshotRequest {
  string root_id = 1;
  string filename = 2;
  int32 line_limit = 3;
  bool tail = 4;
}

message FollowLogRequest {
  string root_id = 1;
  string filename = 2;
  int64 from_line = 3;
  int32 line_limit = 4;
}
```

`path` should remain optional and, if retained, should be resolved only
relative to the selected root. The first implementation should preferably
keep `path` empty and expose only files directly below each root, matching the
current web behavior and reducing UI and security scope.

Every RPC must validate `root_id` before resolving a filename. The agent
should reject unknown roots, separators in filenames, traversal outside the
selected root, and symlinks that resolve outside that root. A file from one
root must not be readable by selecting another root.

## Web-server changes

A remote web location should identify both the agent endpoint and the root:

```yaml
locations:
  - id: app-server-application
    name: Application logs
    type: remote
    host: '192.168.1.50:50051'
    root_id: application
    auth_key: 'your-secure-token'
    selectors:
      - '.*\.log'

  - id: app-server-service
    name: Service logs
    type: remote
    host: '192.168.1.50:50051'
    root_id: service
    auth_key: 'your-secure-token'
    selectors:
      - '.*\.log'
```

The web client should send `root_id` on list, snapshot, and follow requests.
The existing location ID remains local to `log-view-web`; it must not be
confused with the agent root ID.

The remote location API should continue returning a display-safe `base_path`
or equivalent metadata. It should not expose the agent's absolute filesystem
path by default. If administrators need diagnostic information, the agent can
return a separately labeled root description or relative display name.

## Discovery options

There are two viable discovery models:

1. **Explicit configuration (recommended first):** the web configuration
   requires `root_id`. This is deterministic and avoids changing the current
   lazy remote loading behavior.
2. **Agent discovery:** the web server calls `ListRoots` and creates remote
   locations automatically. This is more convenient but requires naming,
   selector defaults, configuration persistence, and UI decisions.

The initial implementation should use explicit `root_id` values. A missing
`root_id` can default to `default` for compatibility with single-root agents.

## Compatibility and rollout

1. Add root-aware protocol fields using new field numbers; do not reuse
   existing protobuf fields.
2. Treat omitted `root_id` as `default` on both sides.
3. Keep `--base-dir` and existing single-root behavior unchanged.
4. Update the Python and Go generated protobuf stubs together.
5. Add configuration validation requiring a nonempty `root_id` only when
   multiple roots are configured.
6. Reject a configured non-default root when connected to an older agent with
   a clear compatibility error rather than silently reading the wrong root.

## Security requirements

- Root IDs are allowlisted configuration values, not filesystem paths.
- Each root must be canonicalized and validated at agent startup.
- Root directories must not overlap unless overlapping behavior is explicitly
  defined; rejecting overlaps is safer and easier to reason about.
- All read and list operations must revalidate the selected root and resolved
  path.
- Authentication and TLS continue to apply to the entire agent endpoint.
- Status and error messages should avoid leaking absolute paths unless an
  explicit diagnostic mode is enabled.

## Testing plan

### Agent

- Start with two configured roots and verify each root lists only its files.
- Read and follow files from both roots.
- Reject unknown root IDs, traversal, separators, and out-of-root symlinks.
- Verify overlapping roots are rejected or handled according to the final
  documented policy.
- Verify legacy `--base-dir` requests continue to use the `default` root.

### Web server

- Parse remote locations with `root_id`.
- Send the correct root ID for listing, snapshot, and live-tail requests.
- Render two locations connected to the same host and port independently.
- Preserve separate file identities and saved settings for each root.
- Show an explicit error when the configured root is unsupported by the agent.

## Alternatives considered

### Run one agent per directory

This is the current supported solution. It has a small implementation surface
but increases process, service, port, certificate, and operational overhead.

### Use a single parent directory and subdirectories

This is not sufficient for the current web client because remote filenames are
single-directory names and selectors do not currently model directory paths.
It would also make the parent directory a broader security boundary.

### Send absolute base paths from the web server

This should not be implemented. It couples the central configuration to the
remote host filesystem and creates unnecessary path-validation and information
disclosure risks. Named, agent-owned root IDs provide the same capability with
an explicit allowlist.
