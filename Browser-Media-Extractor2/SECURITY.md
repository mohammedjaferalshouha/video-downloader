# Browser Media Extractor security boundaries

- The extension only sends capture data to `127.0.0.1` ports `8765` through
  `8775`.
- The desktop bridge requires a random per-process token and an extension
  marker header.
- Runtime messages are allow-listed and validated before the background worker
  handles them.
- Only `http` and `https` media URLs are accepted.
- Page media is detected automatically in matching tabs and frames. The
  floating panel sends a selected media link only after the user clicks it.
- Captured media URLs, signed query values and request contexts live in
  `chrome.storage.session`, which Chrome clears when the extension is disabled,
  reloaded, updated, or the browser restarts. Persistent local storage is limited
  to redacted diagnostics.
- Cookies are read on demand and are kept in session/runtime memory. They must
  not be written to diagnostic logs.
- The broad host permission is required to detect media automatically across
  pages and embedded frames. Every other declared permission has a direct use in the
  extension source.
- New permissions require a documented feature and a review of the affected
  trust boundary.
