# Security Policy

## Scope and Boundaries

- **Local bridge authentication:** The desktop bridge listens only on `127.0.0.1` ports `8765` through `8775` and requires both a per-process random token and the extension marker header.
- **Origin validation:** Requests from ordinary web page origins are rejected.
- **Redacted diagnostics:** Technical logs written to `logs/technical.log` redact query strings, long opaque URL signatures, cookies, authorization headers, and token/key values.
- **Browser extension boundaries:** See [Browser-Media-Extractor2/SECURITY.md](Browser-Media-Extractor2/SECURITY.md) for extension permissions, storage lifetime, and cookie handling details.
- **Release integrity:** Release binaries are currently unsigned. Verify downloads against `SHA256SUMS.txt` attached to each GitHub Release.

## Reporting a Vulnerability

Please report security issues privately through GitHub Security Advisories for this repository instead of opening a public issue.
