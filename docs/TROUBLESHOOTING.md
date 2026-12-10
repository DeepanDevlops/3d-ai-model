# Troubleshooting and Runbook

This becomes the operational runbook (PRD's RUNBOOK.md, D-08) as features land.

## Known issues
| Symptom | Cause | Fix |
|---|---|---|
| `head: Unknown option: 1` in shell scripts | XAMPP's Perl `head` shadows coreutils on PATH | Use `/usr/bin/head`, or move XAMPP's bin dir after `/usr/bin` in your shell profile |
| `master_prompt.txt` cannot be edited | File is owned by `root` | `sudo chown "$USER" master_prompt.txt` (only if you intend to edit it) |

## Planned runbook sections
Stuck jobs and lease reclamation (4B), dead-letter handling (4B), disabling a model version (4), GPU worker OOM (5), restore from backup (11), incident response (11).
