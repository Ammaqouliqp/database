PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    phone TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('passenger','driver')),
    token_hash TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS vehicles (
    id INTEGER PRIMARY KEY,
    driver_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
    plate TEXT NOT NULL UNIQUE,
    model TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS wallets (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    balance INTEGER NOT NULL DEFAULT 0 CHECK(balance >= 0)
);
CREATE TABLE IF NOT EXISTS rides (
    id INTEGER PRIMARY KEY,
    passenger_id INTEGER NOT NULL REFERENCES users(id),
    driver_id INTEGER REFERENCES users(id),
    pickup TEXT NOT NULL,
    destination TEXT NOT NULL,
    distance_m INTEGER NOT NULL CHECK(distance_m BETWEEN 100 AND 200000),
    fare INTEGER NOT NULL CHECK(fare > 0),
    status TEXT NOT NULL CHECK(status IN ('requested','accepted','in_progress','completed','cancelled')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK(status NOT IN ('accepted','in_progress','completed') OR driver_id IS NOT NULL),
    CHECK(driver_id IS NULL OR passenger_id <> driver_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS passenger_active_ride ON rides(passenger_id)
    WHERE status IN ('requested','accepted','in_progress');
CREATE UNIQUE INDEX IF NOT EXISTS driver_active_ride ON rides(driver_id)
    WHERE driver_id IS NOT NULL AND status IN ('accepted','in_progress');
CREATE TABLE IF NOT EXISTS wallet_entries (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES wallets(user_id),
    ride_id INTEGER REFERENCES rides(id),
    kind TEXT NOT NULL CHECK(kind IN ('demo_credit','reserve','refund','payout')),
    amount INTEGER NOT NULL CHECK(amount <> 0),
    created_at TEXT NOT NULL,
    CHECK((kind='reserve' AND amount<0) OR (kind<>'reserve' AND amount>0)),
    CHECK((kind='demo_credit' AND ride_id IS NULL) OR (kind<>'demo_credit' AND ride_id IS NOT NULL)),
    UNIQUE(ride_id, kind)
);
CREATE INDEX IF NOT EXISTS wallet_entries_user ON wallet_entries(user_id,id);
CREATE TABLE IF NOT EXISTS ride_events (
    id INTEGER PRIMARY KEY,
    ride_id INTEGER NOT NULL REFERENCES rides(id),
    actor_id INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ride_events_ride ON ride_events(ride_id,id);
