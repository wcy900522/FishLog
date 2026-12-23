"""Run both commit orders with disposable rows on the existing PostgreSQL server."""
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from uuid import uuid4
from sqlalchemy.exc import IntegrityError


def exercise(engine, guard_definition):
    """Use two unlogged fixture tables. No business row, sequence or role is written."""
    suffix = uuid4().hex[:12]
    spots, logs, guard = [f"phase1_{key}_{suffix}" for key in ("spots", "logs", "guard")]
    # Use the function definition read from PostgreSQL during the real upgrade.
    ddl = guard_definition.replace("guard_catch_spot()", guard + "()").replace("FROM fishing_spots", "FROM " + spots)
    assert "FROM " + spots in ddl and guard + "()" in ddl
    with engine.begin() as db:
        db.exec_driver_sql("SET LOCAL statement_timeout='4s'")
        db.exec_driver_sql(f"CREATE UNLOGGED TABLE {spots}(id integer PRIMARY KEY, publish_status text NOT NULL)")
        db.exec_driver_sql(f"CREATE UNLOGGED TABLE {logs}(id integer PRIMARY KEY, spot_id integer REFERENCES {spots})")
        db.exec_driver_sql(ddl)
        db.exec_driver_sql(f"CREATE TRIGGER protect_catch_spot BEFORE INSERT OR UPDATE OF spot_id ON {logs} FOR EACH ROW EXECUTE FUNCTION {guard}()")
        db.exec_driver_sql(f"INSERT INTO {spots} VALUES (1,'published'),(2,'published')")
    try:
        with engine.connect() as first, engine.connect() as second, ThreadPoolExecutor(max_workers=1) as worker:
            pid = second.exec_driver_sql("SELECT pg_backend_pid()").scalar_one()
            second.rollback()

            def run(sql):
                try:
                    with second.begin():
                        second.exec_driver_sql("SET LOCAL statement_timeout='4s'")
                        second.exec_driver_sql(sql)
                except IntegrityError as exc:
                    return exc.orig.pgcode
                return "ok"

            def race(held, waiting, expected):
                with first.begin():
                    first.exec_driver_sql("SET LOCAL statement_timeout='4s'")
                    first.exec_driver_sql(held)
                    future = worker.submit(run, waiting)
                    deadline = monotonic() + 2
                    while monotonic() < deadline:
                        if first.exec_driver_sql(f"SELECT pg_backend_pid() = ANY(pg_blocking_pids({pid}))").scalar_one():
                            break
                        sleep(.025)
                    else:
                        raise AssertionError("Second writer did not block on the first one")
                assert future.result(timeout=5) == expected

            race(f"INSERT INTO {logs} VALUES (1,1)", f"UPDATE {spots} SET publish_status='archived' WHERE id=1", "ok")
            race(f"UPDATE {spots} SET publish_status='archived' WHERE id=2", f"INSERT INTO {logs} VALUES (2,2)", "23514")
            assert run(f"UPDATE {logs} SET spot_id=2 WHERE id=1") == "23514"
            with first.begin():
                assert list(first.exec_driver_sql(f"SELECT id,spot_id FROM {logs}")) == [(1,1)]
                assert first.exec_driver_sql(f"SELECT count(*) FROM {spots} WHERE publish_status='archived'").scalar_one() == 2
        print("PASS two PostgreSQL commit orders, actual lock wait, preserved link, rejected insert/rebind")
    finally:
        with engine.begin() as db:
            db.exec_driver_sql("SET LOCAL lock_timeout='3s'")
            db.exec_driver_sql(f"DROP TABLE {logs}, {spots}")
            db.exec_driver_sql(f"DROP FUNCTION {guard}()")
