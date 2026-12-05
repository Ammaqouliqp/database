"""Transactional local ride-hailing domain model."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import re
import secrets
import sqlite3

SCHEMA = Path(__file__).with_name("schema.sql")
ACTIVE = ("requested", "accepted", "in_progress")


class DomainError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def token_hash(token):
    return sha256(token.encode("utf-8")).hexdigest()


def fare_for(distance_m):
    """Illustrative tariff, integer IRR; not a real market price."""
    if type(distance_m) is not int or not 100 <= distance_m <= 200000:
        raise DomainError("Distance must be 100–200000 meters.", 422)
    return 10000 + (distance_m * 3500 + 999) // 1000


class RideStore:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connection(self, write=False):
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            if write:
                db.commit()
        except BaseException:
            if write:
                db.rollback()
            raise
        finally:
            db.close()

    def initialize(self):
        with self.connection() as db:
            # Never initialize over the old example.db or an unrelated database.
            db.execute("BEGIN IMMEDIATE")
            try:
                app_id=db.execute("PRAGMA application_id").fetchone()[0]
                version=db.execute("PRAGMA user_version").fetchone()[0]
                tables=db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
                if app_id == 1380533317 and version == 1:
                    db.commit()
                    return
                if app_id or version or tables:
                    raise DomainError("Database is not an empty or supported Ride Platform database.",422)
                # Execute the known schema one statement at a time in this transaction.
                for statement in SCHEMA.read_text(encoding="utf-8").split(";"):
                    if statement.strip():
                        db.execute(statement)
                db.execute("PRAGMA application_id=1380533317")
                db.execute("PRAGMA user_version=1")
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def provision(self, phone, name, role, balance=0, plate=None, model=None):
        """Local operator/demo provisioning, never exposed as a public API."""
        phone, name = phone.strip(), name.strip()
        if not re.fullmatch(r"\+?[0-9]{7,15}", phone) or not name or len(name)>100:
            raise DomainError("Invalid phone or display name.", 422)
        if role not in ("passenger", "driver") or type(balance) is not int or not 0 <= balance <= 1000000000:
            raise DomainError("Invalid role or demo balance.", 422)
        if role == "driver" and (not plate or not model or not plate.strip() or not model.strip()):
            raise DomainError("Driver requires a vehicle.", 422)
        token = secrets.token_urlsafe(32)
        try:
            with self.connection(True) as db:
                uid = db.execute("INSERT INTO users(phone,display_name,role,token_hash) VALUES(?,?,?,?)",
                                 (phone,name,role,token_hash(token))).lastrowid
                db.execute("INSERT INTO wallets(user_id) VALUES(?)",(uid,))
                if role == "driver":
                    db.execute("INSERT INTO vehicles(driver_id,plate,model) VALUES(?,?,?)",
                               (uid,plate.strip(),model.strip()))
                if balance:
                    self._money(db,uid,None,"demo_credit",balance)
        except sqlite3.IntegrityError as exc:
            raise DomainError("Phone or vehicle already registered.") from exc
        return {"id":uid,"role":role,"token":token}

    def authenticate(self, token):
        if not token or len(token)>256:
            raise DomainError("Invalid credentials.",401)
        with self.connection() as db:
            row=db.execute("SELECT id,display_name,role FROM users WHERE token_hash=?",
                           (token_hash(token),)).fetchone()
            if row is None:
                raise DomainError("Invalid credentials.",401)
            return dict(row)

    @staticmethod
    def _role(db, uid, role):
        row=db.execute("SELECT role FROM users WHERE id=?",(uid,)).fetchone()
        if row is None or row["role"] != role:
            raise DomainError(f"{role.capitalize()} role required.",403)

    @staticmethod
    def _money(db, uid, ride_id, kind, amount):
        cursor=db.execute("UPDATE wallets SET balance=balance+? WHERE user_id=? AND balance+?>=0",
                          (amount,uid,amount))
        if cursor.rowcount != 1:
            raise DomainError("Insufficient wallet funds.")
        db.execute("INSERT INTO wallet_entries(user_id,ride_id,kind,amount,created_at) VALUES(?,?,?,?,?)",
                   (uid,ride_id,kind,amount,now()))

    @staticmethod
    def _event(db, ride_id, actor, status):
        db.execute("INSERT INTO ride_events(ride_id,actor_id,status,created_at) VALUES(?,?,?,?)",
                   (ride_id,actor,status,now()))

    @staticmethod
    def _ride(db, ride_id):
        row=db.execute("SELECT * FROM rides WHERE id=?",(ride_id,)).fetchone()
        if row is None:
            raise DomainError("Ride not found.",404)
        return row

    @staticmethod
    def _owns(row, uid):
        return uid in (row["passenger_id"],row["driver_id"])

    def request(self, uid, pickup, destination, distance_m):
        pickup,destination=pickup.strip(),destination.strip()
        if not pickup or not destination or max(len(pickup),len(destination))>200 or pickup.casefold()==destination.casefold():
            raise DomainError("Enter distinct pickup and destination labels (1–200 characters).",422)
        fare=fare_for(distance_m)
        with self.connection(True) as db:
            self._role(db,uid,"passenger")
            if db.execute("SELECT 1 FROM rides WHERE passenger_id=? AND status IN (?,?,?)",(uid,*ACTIVE)).fetchone():
                raise DomainError("Passenger already has an active ride.")
            stamp=now()
            ride_id=db.execute("""INSERT INTO rides(passenger_id,pickup,destination,distance_m,fare,status,created_at,updated_at)
                                 VALUES(?,?,?,?,?,'requested',?,?)""",
                               (uid,pickup,destination,distance_m,fare,stamp,stamp)).lastrowid
            self._money(db,uid,ride_id,"reserve",-fare)
            self._event(db,ride_id,uid,"requested")
            return dict(self._ride(db,ride_id))

    def available(self, uid):
        with self.connection() as db:
            self._role(db,uid,"driver")
            if not db.execute("SELECT 1 FROM vehicles WHERE driver_id=?",(uid,)).fetchone():
                raise DomainError("Driver has no registered vehicle.")
            # Do not expose passenger identity or detailed pickup/destination before assignment.
            return [dict(r) for r in db.execute("""SELECT id,distance_m,fare,created_at
                                                 FROM rides WHERE status='requested' ORDER BY id LIMIT 100""")]

    def accept(self, uid, ride_id):
        with self.connection(True) as db:
            self._role(db,uid,"driver")
            row=self._ride(db,ride_id)
            if row["status"]!="requested":
                raise DomainError("Ride is no longer available.")
            if not db.execute("SELECT 1 FROM vehicles WHERE driver_id=?",(uid,)).fetchone():
                raise DomainError("Driver has no registered vehicle.")
            if db.execute("SELECT 1 FROM rides WHERE driver_id=? AND status IN ('accepted','in_progress')",(uid,)).fetchone():
                raise DomainError("Driver already has an active ride.")
            db.execute("UPDATE rides SET driver_id=?,status='accepted',updated_at=? WHERE id=?",(uid,now(),ride_id))
            self._event(db,ride_id,uid,"accepted")
            return dict(self._ride(db,ride_id))

    def advance(self, uid, ride_id, action):
        with self.connection(True) as db:
            row=self._ride(db,ride_id)
            if not self._owns(row,uid):
                raise DomainError("Ride not found.",404)
            status=row["status"]
            if action=="cancel":
                if uid!=row["passenger_id"]:
                    raise DomainError("Only the passenger may cancel in this demo.",403)
                if status not in ("requested","accepted"):
                    raise DomainError("Ride cannot be cancelled in this state.")
                next_status="cancelled"
                self._money(db,row["passenger_id"],ride_id,"refund",row["fare"])
            elif action in ("start","complete"):
                self._role(db,uid,"driver")
                if uid!=row["driver_id"]:
                    raise DomainError("Assigned driver required.",403)
                expected,next_status=("accepted","in_progress") if action=="start" else ("in_progress","completed")
                if status!=expected:
                    raise DomainError("Invalid ride state transition.")
                if action=="complete":
                    self._money(db,uid,ride_id,"payout",row["fare"])
            else:
                raise DomainError("Unknown action.",422)
            db.execute("UPDATE rides SET status=?,updated_at=? WHERE id=?",(next_status,now(),ride_id))
            self._event(db,ride_id,uid,next_status)
            return dict(self._ride(db,ride_id))

    def get(self,uid,ride_id):
        with self.connection() as db:
            row=self._ride(db,ride_id)
            if not self._owns(row,uid):
                raise DomainError("Ride not found.",404)
            return dict(row)

    def history(self,uid):
        with self.connection() as db:
            return [dict(r) for r in db.execute("""SELECT * FROM rides WHERE passenger_id=? OR driver_id=?
                                                 ORDER BY id DESC LIMIT 100""",(uid,uid))]

    def events(self,uid,ride_id):
        with self.connection() as db:
            row=self._ride(db,ride_id)
            if not self._owns(row,uid):
                raise DomainError("Ride not found.",404)
            return [dict(r) for r in db.execute("SELECT status,created_at FROM ride_events WHERE ride_id=? ORDER BY id",(ride_id,))]

    def wallet(self,uid):
        with self.connection() as db:
            # One read transaction gives a consistent balance/history snapshot.
            db.execute("BEGIN")
            row=db.execute("SELECT balance FROM wallets WHERE user_id=?",(uid,)).fetchone()
            if row is None:
                raise DomainError("Wallet not found.",404)
            entries=[dict(r) for r in db.execute("""SELECT ride_id,kind,amount,created_at FROM wallet_entries
                                                   WHERE user_id=? ORDER BY id DESC LIMIT 100""",(uid,))]
            return {"currency":"IRR","balance":row["balance"],"entries":entries}
