# Multiple Log Tabs

## Problem and approach

The viewer currently owns one global file/view/filter state and writes that configured file to the `location` and `file` URL parameters. Add an in-memory tab workspace so multiple configured files and local uploads can remain open, while only the selected configured tab is represented in the URL. Because the complete tab list is not persisted, refreshing or directly opening the URL restores only the file that was selected at refresh time.

Keep HTTP and backend behavior unchanged. `App.vue` will continue to own loading, search, live-tail, and URL orchestration, while a focused Vue tab-bar component will render accessible tab selection and close controls.

## Todos

1. **Model per-tab viewer state**
   - Introduce a stable tab identity for configured sources (`locationId` plus `filename`) and a unique session identity for uploads.
   - Store each tab's loaded log payload, source/upload reference, filter expression and selected saved filter, matched lines/search state, errors, and other file-specific UI state needed to switch without reloading.
   - Keep search workers and live tailing active only for the selected tab; stop/cancel work before switching and restart live tailing for the newly selected tab.
   - Reuse an already-open configured-file tab when its sidebar entry is clicked; only create a tab after a new load succeeds so failures leave the current workspace intact.

2. **Add the tab bar and close actions**
   - Add a focused component under `src/frontend/src/components/` that renders the open files as an accessible tab list, marks the selected tab, and supports selecting and individually closing tabs.
   - Add **Close others** and **Close all** controls, disabling them when they have no effect.
   - When the selected tab closes, select a predictable adjacent tab; when all tabs close, reset the viewer/filter state to the empty state.
   - Add responsive styling so long filenames and multiple tabs scroll or truncate without widening the page.

3. **Synchronize active tabs with the URL and surrounding UI**
   - On every tab selection, update `location`, `file`, and the active saved-filter reference to match that tab using the existing query-parameter format.
   - Remove configured-file parameters while an upload is selected or no tab is open; browser security prevents restoring a local upload after refresh.
   - Preserve the initial URL bootstrap so a refresh/direct link creates exactly one configured-file tab, rather than restoring the prior in-memory tab set.
   - Keep the sidebar's selected marker, file configuration dialog, saved-filter availability/drafts, search results, loading/error handling, and upload dialog aligned with the selected tab.

4. **Cover tab behavior with browser tests**
   - Extend the Playwright location tests for opening multiple files, switching without reloading, active sidebar/tab indication, and active-tab URL updates.
   - Verify refresh restores only the selected configured file.
   - Verify individual close behavior, adjacent-tab selection, **Close others**, **Close all**, empty-state URL cleanup, and disabled action states.
   - Cover failed file loads and local-upload tabs, including the documented non-restorable upload refresh behavior.
   - Run the focused frontend browser test file and the frontend production build.

5. **Update user documentation**
   - Update `USER_GUIDE.md` browsing/loading instructions and URL-bookmark guidance with tab selection, individual close, **Close others**, **Close all**, refresh semantics, and the local-upload limitation.
   - Update the README feature list only if it presents multi-file workspace capabilities at the top level.

## Notes and considerations

- Tabs are deliberately session-only; persisting all open tabs would conflict with the requirement that refresh reopen only the selected file.
- Configured file identity must include both location and filename because filenames can repeat across locations.
- A selected tab's existing loaded snapshot should be shown immediately when switching back. Live configured logs resume tailing when selected; background tabs do not maintain live connections.
- URL updates should continue using `history.replaceState`, matching current behavior and avoiding a browser-history entry for every tab click.
- No backend API or persisted settings schema changes are expected.
