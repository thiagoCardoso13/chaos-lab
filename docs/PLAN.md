# Plan

A chaos and load lab for [kafka-order-services](https://github.com/thiagoCardoso13/kafka-order-services):
inject failures while orders flow, then check in the databases what really happened.

## Phases
1. Stack: the three services behind Toxiproxy (one proxy per service and dependency), pinned to a commit.
2. Runner: constant-rate load with k6, timed faults, a sampler, checks run directly against the databases.
3. Experiments: each one a hypothesis, a fault and expectations, written as a TOML file.
4. Real runs, recorded in `results/`, and a static resilience report.
5. README, CI, publication.

## Rules
- Hypotheses come from what the services' own documentation promises; a rejected one is a finding and is
  published as such. Expectations are never loosened to make a run pass.
- The application is not modified. Faults come from Toxiproxy (network) and Docker (processes).
- Checks read the databases directly, not the services' own APIs.
- Free to run: Docker, nothing paid.
