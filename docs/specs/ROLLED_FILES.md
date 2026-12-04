# Rolled and Compressed Log Files

Extends Phase 2 local locations and persistent parser settings without adding
live tailing, automatic merging, recursive discovery, or remote sources.

This describes the rolled-file increment. The completed Phase 2 baseline adds
live tailing separately for main uncompressed files; rolls and archives still
open as snapshots. The 10,000-line limit below is now the default configurable
buffer size, and configured families share both format and buffer preferences.
See [current behavior](../../README.md#rolled-and-compressed-files).

## Configuration and grouping

Each YAML location may add `rolled_files`, a list of rules with `pattern` and
`log_file`. Patterns use case-sensitive Python regex full matches of immediate
filenames. `log_file` is a regex replacement, using named captures to reconstruct
the original log filename. For example:

```yaml
rolled_files:
  - pattern: '(?P<stem>.+)\.\d{4}-\d{2}-\d{2}(?:[T_-]\d{2}(?:[-:]?\d{2}){2})?(?:\.\d+)?\.log(?:\.gz|\.tar\.gz)?'
    log_file: '\g<stem>.log'
  - pattern: '(?P<base>.+\.log)\.\d+(?:\.gz|\.tar\.gz)?'
    log_file: '\g<base>'
```

Rules are evaluated before ordinary selectors; the first matching rule wins.
The reconstructed filename must be a safe single filename matching the
location's normal selectors. This allows rolled files even when their names
do not match the normal selectors, but never broadens the configured directory.
Invalid rules/references fail startup; unsafe, self-referencing, or chained
mappings report an error. No recursive grouping is supported.

`GET /api/locations` retains each normal file's `name` and byte `size`, adding
`rolled_files: [{name, size}, ...]` only for groups with rolls. Rolled files
appear once beneath their parent, not also at the top level. Parents missing
from disk are still shown with `size: null` and cannot be opened. Groups sort
by filename; rolls use ascending natural filename order (2 before 10, ISO dates
in date order), not inferred modification time. Sizes are on-disk bytes.

The sidebar exposes keyboard-operable expand/collapse controls, counts,
selection and per-file loading. Refresh preserves expanded groups and updates
children. A rolled file is an independent snapshot, not concatenated with
its siblings. The existing load API takes the actual rolled filename and
rechecks its configured mapping and regular-file boundary.

## Reading and settings

- Support plain files, gzip (`.gz`), and gzip-compressed tar (`.tar.gz`, `.tgz`)
  for configured files and browser uploads, detected by filename suffix.
- Stream decompression; never extract an archive to disk or follow archive
  links. Tar archives must contain exactly one regular log file; directories
  are allowed, but links, special files, unsafe member paths, empty archives,
  and multiple regular files are explicit errors, not silently skipped.
- Validate the complete compressed stream, including gzip checksum/trailer.
  Decompressed input is limited to 256 MiB per load (including tar headers/
  padding); oversized archives return an error. Plain file behavior is unchanged.
- Reuse UTF-8/BOM decoding, parser selection, original text/numbering, complete
  line counting, and the 10,000-line buffer for the decompressed log.
- Malformed/truncated archives, invalid UTF-8, missing files, and read failures
  preserve the prior view and saved setting and return JSON errors.
- Configured rolls share the original log's SQLite parser preference. Saving
  from any member changes the family preference, effective on subsequent loads.
  Legacy preferences for individual filenames cease to apply when those files
  become configured rolls. Upload settings remain per uploaded basename.
- Preserve the user's existing location paths and selectors; document example
  rules and alternate naming schemes without committing machine-local paths.

## Requirement mapping

| Requirement | Backend | Frontend | Verification |
|-------------|---------|----------|--------------|
| Date, date-time, number rolls | Validated YAML mapping and constrained discovery/load | Nested rolled files under parent | Schema, matching, deduplication, missing parent and path tests |
| Compressed logs | Shared streamed reader for server files/uploads | Compressed upload extensions, existing viewer | Gzip/tar, CRC/truncation, invalid UTF-8, archive members, byte limit |
| Shared family settings | Resolve canonical parent before SQLite access | Explain settings scope | Persistence, save/reset through rolls, failed-load preservation |
| Existing behavior | Preserve unconfigured listing and load contracts | Refresh, selection, responsive nesting | Backend suite, unit tests, production build and Flask browser suite |
