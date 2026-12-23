"""Rehearse Phase 1 against revision 0011. All DDL and fixture writes roll back."""
import os
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from alembic.migration import MigrationContext
from alembic.operations import Operations

from pathlib import Path
from runpy import run_path
from scripts.verify_sea_archive_race import exercise
migration = run_path(str(Path(__file__).resolve().parents[1] / "alembic/versions/20261202_0012_sea_foundation.py"))


def snapshot(conn):
    def digest(table, exclude):
        return conn.execute(text(f"""SELECT count(*), md5(coalesce(string_agg(
            (to_jsonb(t) - :exclude)::text, '|' ORDER BY id), '')) FROM {table} t"""),
            {"exclude": exclude}).one()
    return (digest("fishing_spots", "water_environment"), digest("catch_logs", "water_environment"),
            conn.exec_driver_sql("SELECT count(*) FROM catch_logs l LEFT JOIN fishing_spots s ON s.id=l.spot_id WHERE s.id IS NULL").scalar_one(),
            tuple(conn.exec_driver_sql("SELECT sequencename,last_value FROM pg_sequences WHERE schemaname=current_schema() AND sequencename IN ('fishing_spots_id_seq','catch_logs_id_seq') ORDER BY 1")))


def rejected(conn, sql, code):
    try:
        with conn.begin_nested():
            conn.exec_driver_sql(sql)
    except DBAPIError as exc:
        assert exc.orig.pgcode == code, exc.orig.pgcode
    else:
        raise AssertionError("Expected SQLSTATE " + code)


def verify(url):
    engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    with engine.connect() as conn, engine.connect() as competing:
        with conn.begin():
            assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == migration["down_revision"]
            before = snapshot(conn)
            spot_id = conn.exec_driver_sql("SELECT id FROM fishing_spots ORDER BY id LIMIT 1 FOR UPDATE NOWAIT").scalar_one()
            with competing.begin():
                competing.exec_driver_sql("SET LOCAL lock_timeout = '150ms'")
                rejected(competing, f"SELECT id FROM fishing_spots WHERE id={int(spot_id)} FOR UPDATE", "55P03")
        outer = conn.begin()
        try:
            with Operations.context(MigrationContext.configure(conn)):
                migration["upgrade"]()
                guard = conn.exec_driver_sql("SELECT pg_get_functiondef('guard_catch_spot()'::regprocedure)").scalar_one()
                assert conn.exec_driver_sql("SELECT count(*) FROM fishing_spots WHERE water_environment IS NOT NULL").scalar_one() == 0
                assert snapshot(conn) == before
                with conn.begin_nested() as fixtures:
                    conn.exec_driver_sql("INSERT INTO fishing_spots(id,name,publish_status) VALUES (-2001001,'phase1','archived')")
                    rejected(conn, "DELETE FROM fishing_spots WHERE id=-2001001", "23503")
                    rejected(conn, "INSERT INTO catch_logs(id,user_id,spot_id,fishing_at,duration) SELECT -2001001,id,-2001001,now(),1 FROM users LIMIT 1", "23514")
                    conn.exec_driver_sql("INSERT INTO sea_areas(id,name,code) VALUES (-2001001,'phase1','phase1-rehearsal')")
                    try:
                        migration["downgrade"]()
                    except RuntimeError as exc:
                        assert "Retain schema" in str(exc)
                    else:
                        raise AssertionError("Nonempty downgrade must be refused")
                    fixtures.rollback()
                migration["downgrade"]()
                assert snapshot(conn) == before
        finally:
            outer.rollback()
        with competing.begin():
            assert snapshot(competing) == before
            assert competing.exec_driver_sql("SELECT to_regclass('sea_spot_profiles') IS NULL").scalar_one()
            assert competing.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == migration["down_revision"]
            print(f"Revision {migration['down_revision']} | spots {before[0][0]} {before[0][1]} | logs {before[1][0]} {before[1][1]} | orphan logs {before[2]}")
            print("PASS upgrade/downgrade, row and sequence equality, row-lock contention, removal/archived writes, guarded downgrade, independent rollback verification")
    exercise(engine, guard)
    engine.dispose()


if __name__ == "__main__":
    verify(os.environ["SEA_VERIFY_DATABASE_URL"])
