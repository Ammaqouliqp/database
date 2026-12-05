# Ride Platform Lab

An educational backend for a ride-hailing service, evolving the original Safir (driver), Mosafer (passenger), car and wallet SQLite sketches into a transactional, role-scoped API.

## Quick start

Python 3.10–3.12 recommended.

```sh
python -m venv .venv
# Activate the virtual environment before installing dependencies.
python -m pip install -r requirements.txt
python seed_demo.py
python -m uvicorn api:app_factory --factory --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/ for the Persian, mobile-first Hamsir web app, or http://127.0.0.1:8000/docs for interactive Swagger UI. The seed command prints two fictional accounts and their bearer tokens. Keep tokens private. In Swagger, use Authorize with the passenger token first, then switch to the driver token for driver actions.

1. Passenger: GET /fare?distance_m=1000, then POST /rides with {"pickup":"Origin","destination":"Destination","distance_m":1000}.
2. Driver: GET /rides/available, POST /rides/{id}/accept, then /start and /complete.
3. Either participant: GET /rides/{id}, /rides/{id}/events and /wallet. Passenger may cancel before the trip starts.

The first default run uses data/rides.db, not example.db. For a different DB, pass --db to seed_demo.py and set RIDE_DB to the same path for the server. An existing unrelated DB is rejected. Original files and example.db are preserved as historical sketches; do not run the old scripts as part of this backend.

## Architecture

Client → FastAPI (validation, bearer authentication) → RideStore (authorization and state transitions) → SQLite (constraints and transactions).

- users: passenger/driver identity and hashed random access token
- vehicles: one registered vehicle per driver
- rides: pickup/destination labels, supplied distance, fare and state
- wallets + wallet_entries: simulated integer IRR balance and ledger
- ride_events: state transition history

Trip lifecycle: requested → accepted → in_progress → completed. Passenger may cancel in requested or accepted state. At request, the demo fare is reserved (debited) from the passenger wallet. Cancellation refunds it; completion credits the assigned driver. All related writes are atomic using BEGIN IMMEDIATE. Partial unique indexes prohibit simultaneous active rides per passenger or driver; duplicate ledger entries are blocked by database constraints. No commission or real money.

The tariff is purely illustrative: 10,000 IRR + 3,500 IRR/km (rounded up to the nearest rial). Distance is supplied by the passenger, not independently verified. Unassigned drivers see only ride ID, distance, fare and timestamp, not passenger identity or detailed location labels.

## Scope and limitations

Local educational MVP only. Bind to localhost; do not expose it to the internet or use real personal/payment data. Tokens are random and hashed at rest, but there is no OTP, expiration, revocation UI, identity verification, TLS termination, rate limiting or production security audit. Demo provisioning is operator-only via CLI, not an HTTP endpoint. Driver acceptance is a first-claim simulation, not location-based dispatch. There is no real map, route estimation, geolocation tracking, payment provider, driver availability scheduling, cancellation penalties or customer support. Histories return the latest 100 records; there is no pagination yet. SQLite is appropriate for this small local prototype, not high-throughput production dispatch. No new license is asserted.

## Tests

```sh
python -m unittest discover -s tests -v
```

Tests use temporary databases and fictional accounts; no real service or network is required. See docs/architecture.md for boundaries and future development.

## Hamsir web app

The responsive RTL web interface is served by FastAPI on the same origin. Paste the token from seed_demo.py into the matching passenger or driver tab. Both sessions can be retained in page memory for switching roles during a demo; reloading the page clears them. No token is embedded in the code or persisted in browser storage. The UI offers server-generated fare quotes, confirmed requests, accept/start/complete/cancel actions, wallet ledger, trip history and status refresh every five seconds. The map-like illustration is decorative, not a real map. No frontend build step or external assets are needed.

Use fictional location labels, not personal data. This is a local demonstration; do not expose it on a public host. Run the existing tests with the command above. Browser tests (optional) use Playwright and a temporary database: install playwright, run python -m playwright install chromium, then python -m unittest discover -s browser_tests -v.
