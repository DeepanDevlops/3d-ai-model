# ADR-0010: Zero-cost development and GPU strategy
- Status: Proposed
## Decision
All development and CI run without a GPU, using mock adapters and CPU geometry. Real model runs happen in short, reproducible, manually started free-GPU sessions for benchmarking (Colab or Kaggle within their terms). They are never a dependency of tests or of the app. Paid GPU (AWS) needs explicit approval and comes after beta evidence.
## Consequences
Phase 5 needs a user-approved GPU spike as its entry gate (D-02).
