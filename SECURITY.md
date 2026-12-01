# Security policy

## Reporting a vulnerability

Please report security problems **privately**: open the **Security** tab of this repository and choose
**Report a vulnerability** (GitHub private vulnerability reporting). Do not open a public issue for a
vulnerability that has not been fixed yet.

You will get a first reply within 7 days. This is a small project maintained by one person, so fixes are
released as soon as they are verified; a fixed version is published to the VS Code Marketplace and attached
to a GitHub release.

## Scope

- The VS Code extension in `extension/` and the scripts `arabic-fix.js`, `arabic-fix.css`, `install.ps1` and
  `install.sh`, which patch the Claude Code webview locally.
- Not in scope: vulnerabilities in Claude Code, VS Code or the Marketplace themselves (report those to their
  owners).

## Supported versions

Only the latest published version of the extension is supported.

## Dependency advisories

A nightly scan (`.github/workflows/security-scan.yml`) checks the lockfile of the development and publishing
tooling. Its findings are public GitHub issues labelled `security`, because they describe public advisories in
public packages.
