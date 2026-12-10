# Development Setup

Phase 0 has no app to run. This file records the verified local toolchain so Phase 1 can pin against it.

## Machine (recorded 2026-12-10)
| Item | Value |
|---|---|
| OS | macOS 15.2 (24C101), arm64 (Apple M1) |
| RAM | 8 GB |
| Free disk | ~63 GB |
| Python | 3.10.13 |
| Node / npm | v22.19.0 / 11.6.2 |
| Docker | 29.2.1 |
| Java | OpenJDK 21.0.11 (present; not used if ADR-0002 FastAPI is approved) |
| git | 2.50.1 |
| pnpm, uv | not installed |

## Known environment quirk
`head` on this machine's PATH resolves first to `/Applications/XAMPP/xamppfiles/bin/head` (a Perl HTTP client), not coreutils. Scripts in this repo must call `/usr/bin/head` or avoid `head`.

## Memory budget
8 GB has to hold Docker (Postgres + Redis), Next.js dev server, API and the geometry worker. Phase 1 should cap container memory and avoid running a JVM alongside, which is one reason for ADR-0002.

## Phase 0 command
```bash
bash scripts/verify_phase0.sh
```
