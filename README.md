# Chaos lab

[![CI](https://github.com/thiagoCardoso13/chaos-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/thiagoCardoso13/chaos-lab/actions/workflows/ci.yml)

Break an event-driven system on purpose, under load, and check afterwards what really happened.
The target is [kafka-order-services](https://github.com/thiagoCardoso13/kafka-order-services): three Java
services that exchange orders, payments and notifications through Kafka. Its README makes promises
about failures. This lab turns each promise into an experiment.

**[Read the resilience report](https://thiagocardoso13.github.io/chaos-lab/)**

![A run: Kafka stopped for 30 seconds, a SIGKILL on order-service, and a slow database](docs/demo.gif)

## How an experiment works

Each experiment is a small TOML file in [`experiments/`](experiments):

```toml
name = "kafka-outage"
hypothesis = "Orders are still accepted while Kafka is down (outbox); every order settles afterwards."
rate = 20          # orders per second, constant, whatever the system does
duration = 60
fault_start = 15
fault_end = 45

[[steps]]
at = 15
do = "stop"
target = "kafka"
```

1. A probe order proves the system works before anything is broken.
2. [k6](https://k6.io) sends orders at a constant arrival rate. Every order has a unique address that starts with the run id.
3. At the given seconds the runner injects faults: network faults through [Toxiproxy](https://github.com/Shopify/toxiproxy)
   (latency, black hole, refused connection) and process faults through Docker (stop, `SIGKILL`).
4. A sampler watches the order database: orders waiting for an outcome and events not yet sent.
5. When the load ends the runner waits for the system to settle, then **queries the three databases directly**
   (not the services' own APIs) and counts the Kafka dead-letter topics.
6. The checks decide whether the hypothesis held:

| Check | Meaning |
|---|---|
| No accepted order was lost | every `201` has a row in the database |
| Availability | share of requests accepted, with a threshold per experiment |
| Every order reached an outcome | nothing left `PENDING`, no event left in the outbox |
| Correct outcome | over 1000 EUR is cancelled, the rest confirmed |
| One payment, one notification per order | none missing (the databases forbid duplicates) |
| Dead letters | records that ended in a dead-letter topic |
| Recovery | seconds from the end of the load until everything is settled |

A rejected hypothesis is a finding. Expectations are written before the run and never loosened to make it pass.

## What I found

14 experiments, all recorded in [`results/`](results) and shown with charts in the
[report](https://thiagocardoso13.github.io/chaos-lab/).

- **The documented guarantees held.** Kafka down for 30 s, 1.5 s of latency to Kafka, a network black hole,
  a database outage, and `kill -9` of each service: no accepted order was lost, none was charged or notified
  twice, and every order settled within about a minute of the end of the load.
- **A crash does replay events.** After `SIGKILL` on order-service, 1314 events were published for 1310 orders.
  The four extra ones were absorbed by the idempotent consumers.
- **The retry limit in the docs was never reached.** The service README says a long database outage ends in
  the dead-letter topic. Even after 7 minutes nothing was dead-lettered: payment-service kept the backlog in
  Kafka and cleared it after the database returned. I did not find out why, so that claim is still untested.
- **One hypothesis was rejected.** With 200 ms of latency to the order database the API does not slow down
  gracefully: p95 went from 7 ms to 9.6 s and a quarter of the requests failed. There is no backpressure, requests
  queue for a database connection until the client gives up.
- **Consumers are the first bottleneck.** At 100 orders per second the API accepted everything, but the
  consumers fell 1500 orders behind and needed 26 s to catch up.

All of this ran on one laptop, so read the numbers as relative, not as benchmarks.

## Run it

Needs Docker and Python 3.12. The services are built from a pinned commit of kafka-order-services (see
[`compose.yaml`](compose.yaml)), so the first start compiles three Java services (several minutes).

```bash
python3.12 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/chaoslab up
.venv/bin/chaoslab list
.venv/bin/chaoslab run kafka-outage      # one experiment, about 2 minutes
.venv/bin/chaoslab run                   # all of them, about 45 minutes
.venv/bin/chaoslab report                # rebuild docs/index.html from results/
.venv/bin/chaoslab down
```

Ports are published on the loopback interface only and the database passwords are local defaults.
To try a change in the application first, point `ORDERS_SRC` at a local checkout:
`ORDERS_SRC=../kafka-order-services chaoslab up`.

## How the faults reach the services

Every service talks to Kafka and to its PostgreSQL through its own Toxiproxy proxy, so a fault can hit one
service without touching the others. Kafka has one extra listener per service, advertised as a Toxiproxy address;
the runner itself talks to the databases and to Kafka directly, so it can still look while a fault is active.

```mermaid
flowchart LR
    k6 --> order[order-service] & payment[payment-service] & notification[notification-service]
    order & payment & notification --> toxi{{Toxiproxy}}
    toxi --> kafka[[Kafka]]
    toxi --> db[(3 PostgreSQL)]
    runner[chaoslab runner] -. faults .-> toxi
    runner -. stop / kill .-> order & payment & notification & kafka
    runner -. SQL checks .-> db
```

## Test

```bash
.venv/bin/pytest -q
.venv/bin/ruff check .
```

The unit tests cover the experiment parser, the checks, the k6 analysis and the report. CI also starts the whole stack and
runs two experiments for real, and checks that the published report is built from the recorded results.

## Licence

[MIT](LICENSE)
