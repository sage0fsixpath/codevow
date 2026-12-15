# Security policy

## Reporting a vulnerability
Please do not open a public issue. Use GitHub private vulnerability reporting on this repository
(Security tab, "Report a vulnerability") with a description, reproduction steps and the affected version. Expect an acknowledgement
within 5 working days. Please give us 90 days before public disclosure; we will credit you unless
you prefer otherwise.

## Scope and current guarantees
Codevow executes SDK and adapter code you choose. It isolates dependencies and strips environment
variables, but it is **not a sandbox**. Read [docs/threat-model.md](docs/threat-model.md) before
running SDK versions you would not install yourself.

Codevow holds no certifications (SOC 2, ISO 27001 or otherwise).
