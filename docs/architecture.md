# Architecture and next stages

## Domain relationships

```mermaid
erDiagram
  USERS ||--|| WALLETS : owns
  USERS ||--o| VEHICLES : drives
  USERS ||--o{ RIDES : passenger
  USERS o|--o{ RIDES : assigned_driver
  WALLETS ||--o{ WALLET_ENTRIES : records
  RIDES o|--o{ WALLET_ENTRIES : settles
  RIDES ||--o{ RIDE_EVENTS : logs
```

## State machine

```mermaid
stateDiagram-v2
  [*] --> requested
  requested --> accepted: driver accepts
  requested --> cancelled: passenger cancels
  accepted --> in_progress: assigned driver starts
  accepted --> cancelled: passenger cancels
  in_progress --> completed: assigned driver completes
  cancelled --> [*]
  completed --> [*]
```

| Transition | Actor | Money operation |
|---|---|---|
| Request | Passenger | Reserve fare |
| Accept | Driver with vehicle | None |
| Start | Assigned driver | None |
| Complete | Assigned driver | Pay driver |
| Cancel before start | Passenger | Refund fare |

The application checks actor and state inside a write transaction. SQLite constraints provide a second line of defense for active ride uniqueness and ledger duplication. The database is a trusted local store, not a public interface.

## Future architecture (not implemented)

1. Identity: verified phone/OTP, short-lived sessions, roles, driver onboarding and audit.
2. Mapping: validated coordinates, server-derived route and distance, map provider abstraction.
3. Dispatch: driver availability/location with consent, proximity matching, timeouts and retry policies.
4. Production database: PostgreSQL migrations, transactional consistency and reconciliation; load testing before partitioning or service splitting.
5. Payment: licensed provider integration, idempotency keys, reconciliation, refunds and fraud controls. Never treat this demo wallet as real money.
6. Realtime: trip status events, authorized channels, notifications and location-retention controls.
7. UI: separate passenger/driver flows, support and accessibility; independent security and privacy review before rollout.

Start as a modular monolith. Split services only when measurable load or team boundaries require it.
