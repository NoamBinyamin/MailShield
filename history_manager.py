
import os
import json
import sqlite3

from uuid import uuid4
from pathlib import Path
from datetime import datetime
from contextlib import closing
from dataclasses import asdict

from models import RiskResult

# PostgreSQL driver: needed only when DATABASE_URL is set (on AWS, for RDS)
try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = None


class HistoryManager:

    BASE_DIR = Path(__file__).parent

    # Where history is stored:
    #   DATABASE_URL set     -> PostgreSQL (Amazon RDS on the servers)
    #   DATABASE_URL not set -> local SQLite file (development)
    DATABASE_URL = os.environ.get("DATABASE_URL")

    # Errors that mean "the database failed", for either engine
    ERRORS = (sqlite3.Error,) + ((psycopg.Error,) if psycopg else ())

    # Seconds to wait for PostgreSQL before giving up, so a database
    # outage fails fast instead of hanging requests and health checks
    CONNECT_TIMEOUT = 5

    # SQLite database file, created on first use
    DB_FILE = BASE_DIR / "history.db"

    # Table definition
    SCHEMA_FILE = BASE_DIR / "schema.sql"

    # Previous JSON Lines history, imported once into the database
    LEGACY_FILE = BASE_DIR / "history.jsonl"

    # Number of scans shown in the history list
    HISTORY_LIMIT = 50

    # Set once the table exists in this process
    _ready = False


    # ==============================
    # DATABASE
    # ==============================

    def _is_postgres(self) -> bool:
        return bool(self.DATABASE_URL)


    def _connect(self):

        # Both drivers offer the same calls (execute, fetchone, commit),
        # so the rest of the class works with either connection
        if self._is_postgres():

            if psycopg is None:
                raise RuntimeError(
                    "DATABASE_URL is set but psycopg is not installed"
                )

            conn = psycopg.connect(
                self.DATABASE_URL,
                row_factory=dict_row,
                connect_timeout=self.CONNECT_TIMEOUT
            )

        else:
            conn = sqlite3.connect(self.DB_FILE)
            conn.row_factory = sqlite3.Row

        # Create the table and import old history, once per process
        if not HistoryManager._ready:
            try:
                self._create_schema(conn)
                self._import_legacy_history(conn)
            except Exception:
                conn.close()
                raise
            HistoryManager._ready = True

        return conn


    def _create_schema(self, conn) -> None:

        script = self.SCHEMA_FILE.read_text(encoding="utf-8")

        if self._is_postgres():

            # Two servers may start at the same moment and both try to
            # create the table; this lock makes them take turns
            conn.execute("SELECT pg_advisory_xact_lock(7311)")
            conn.execute(script)
            conn.commit()

        else:
            conn.executescript(script)


    def _sql(self, query: str) -> str:

        # SQLite marks parameters with ?, PostgreSQL with %s.
        # Queries are written once, with ?, and converted here.
        return query.replace("?", "%s") if self._is_postgres() else query


    def _import_legacy_history(self, conn) -> None:

        # Only import into an empty database
        if not self.LEGACY_FILE.exists():
            return

        if conn.execute("SELECT 1 FROM scan_history LIMIT 1").fetchone():
            return

        with self.LEGACY_FILE.open("r", encoding="utf-8") as file:
            records = [
                json.loads(line)
                for line in file
                if line.strip()
            ]

        # Keep the ids the old links used, and the original order
        for index, record in enumerate(records):
            record.setdefault("id", f"legacy-{index}")
            self._insert(conn, record)

        conn.commit()


    def _insert(self, conn, record: dict) -> None:

        # ON CONFLICT DO NOTHING: saving the same id twice is ignored
        # (works the same in SQLite and PostgreSQL)
        conn.execute(
            self._sql("""
            INSERT INTO scan_history
                (id, timestamp, action, source, filename, summary, level, results)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO NOTHING
            """),
            (
                record["id"],
                record["timestamp"],
                record.get("action", "scan_email"),
                record.get("source", "file"),
                record["filename"],
                record["summary"],
                record.get("level"),
                json.dumps(record["results"], ensure_ascii=False)
            )
        )


    def _to_record(self, row) -> dict:

        record = dict(row)
        record["results"] = json.loads(record["results"])

        # Without a stored level the page derives it from the checks
        # (also covers records saved before levels existed)
        if record["level"] is None:
            del record["level"]

        return record


    # ==============================
    # PUBLIC METHODS
    # ==============================

    def create_record(
        self, filename: str, result: RiskResult, source: str = "file"
    ) -> dict:

        # Files keep only their base name; Gmail scans store the subject
        if source == "file":
            filename = Path(filename).name

        # Convert evaluated checks into dictionaries
        results = []

        for check in result.evaluated_checks:

            data = asdict(check)

            # Convert Enums to JSON-compatible values
            data["result"]["check_type"] = (
                check.result.check_type.value
            )
            data["level"] = (
                check.level.value if check.level else None
            )

            results.append(data)

        # Create a history record
        return {
            "id": uuid4().hex,
            "timestamp": datetime.now().astimezone().isoformat(
                timespec="seconds"
            ),
            "action": "scan_email",
            "source": source,
            "filename": filename,
            "summary": result.summary,
            "level": result.level.value if result.level else None,
            "results": results
        }


    def save_scan(
        self, filename: str, result: RiskResult, source: str = "file"
    ) -> dict:

        record = self.create_record(filename, result, source)

        with closing(self._connect()) as conn:
            self._insert(conn, record)
            conn.commit()

        return record


    def get_history(self) -> list[dict]:

        # Newest scans first
        with closing(self._connect()) as conn:
            rows = conn.execute(
                self._sql("""
                SELECT *
                FROM scan_history
                ORDER BY timestamp DESC, id DESC
                LIMIT ?
                """),
                (self.HISTORY_LIMIT,)
            ).fetchall()

        return [self._to_record(row) for row in rows]


    def get_scan(self, scan_id: str) -> dict | None:

        # Find a saved scan by its id
        with closing(self._connect()) as conn:
            row = conn.execute(
                self._sql("SELECT * FROM scan_history WHERE id = ?"),
                (scan_id,)
            ).fetchone()

        return self._to_record(row) if row else None


    def check_connection(self) -> None:

        # Health check: open the database and read the history table.
        # Raises one of ERRORS if the database is unreachable or broken.
        # closing() releases the connection each time.
        with closing(self._connect()) as conn:
            conn.execute("SELECT 1 FROM scan_history LIMIT 1").fetchone()


# Create the database manually (optional: it is also created on first use)
if __name__ == "__main__":

    manager = HistoryManager()

    with closing(manager._connect()) as conn:
        row = conn.execute("SELECT COUNT(*) AS total FROM scan_history").fetchone()

    # Never print DATABASE_URL: it contains the password
    where = "PostgreSQL (DATABASE_URL)" if manager._is_postgres() else manager.DB_FILE
    print(f"Database ready: {where} ({row['total']} scans)")
