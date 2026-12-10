# Deployment

> No infrastructure is deployed and nothing costs money. Paid resources need explicit user approval (OPS-02).

## Environments
| Environment | Purpose | Cost | Status |
|---|---|---|---|
| Local Mac (M1, 8 GB, arm64, macOS 15.2) | Web, API, Postgres/Redis via Docker, geometry worker, mock inference | Free | Phase 1 |
| Free GPU notebook (Colab/Kaggle) | Short, reproducible model benchmark sessions only | Free, not guaranteed | Phase 5 entry (needs approval) |
| Hugging Face Spaces / ZeroGPU | Optional private demo inference | Free tier quotas | Not planned yet |
| AWS | Production | Paid | Phase 12, documentation only |

Colab FAQ (verified 2026-12-10): resources are "not guaranteed and not unlimited", limits are unpublished and vary, max runtime is up to 12 hours, and free tier disallows remote-control uses such as SSH and "running distributed computing workers". So a Colab notebook may be used for **manual benchmark runs**, not as a connected long-running worker for the app. A remote worker for live jobs needs a provider whose terms permit it.

## Future AWS shape (PRD §13.3, not deployed)
CloudFront + S3 (web), ECS Fargate/App Runner (API), EC2 GPU/ECS-on-EC2 (inference, sized from measured VRAM), SQS per model/GPU class, RDS PostgreSQL, private S3 with lifecycle rules, Secrets Manager + IAM roles, CloudWatch alarms and budget alerts, scale-to-zero. No Kubernetes, multi-region or always-on GPUs at the start.
