# Security Policy

## Supported Versions

| Version | Supported |
| --- | --- |
| main | Yes |
| older tags | No |

## Reporting a Vulnerability

- Do not open a public issue for security-sensitive findings.
- Report privately to the maintainers with:
  - affected component and version
  - reproduction steps or proof of concept
  - impact and suggested remediation
- Initial response target: 2 business days.
- Triage target: 5 business days.
- Fix target for critical issues: 14 days.

## Scope

Security-sensitive areas include:
- policy guard detection logic
- proof-gated optimizer and formal verification paths
- compliance bundle generation and audit trails
- release and packaging workflows

## Security Baseline

- All pull requests must pass security workflows and dependency audits.
- Runtime integrity hashes use SHA-256 in security-significant paths.
- Release artifacts should be generated from clean, reproducible sources.
- Secret scanning and static analysis are mandatory in CI for protected branches.
