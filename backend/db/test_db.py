"""Unit tests for async MySQL connection management and health reporting."""

from __future__ import annotations

from contextlib import asynccontextmanager
import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from sqlalchemy.dialects import mysql
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.schema import CreateTable

from backend import config
from backend.db import connection, models
from main import app


async def asgi_get(path: str) -> tuple[int, dict]:
    scope = {
        "type": "http",
        "method": "GET",
        "path": path,
        "query_string": b"",
        "headers": [],
    }
    receive = AsyncMock(return_value={"type": "http.request", "body": b"", "more_body": False})
    events: list[dict] = []

    async def send(event: dict) -> None:
        events.append(event)

    await app(scope, receive, send)
    start = next(e for e in events if e["type"] == "http.response.start")
    body = b"".join(e.get("body", b"") for e in events if e["type"] == "http.response.body")
    return start["status"], json.loads(body)


class DatabaseConnectionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self) -> None:
        await connection.close_db()

    def test_orm_models_define_all_ten_mysql_tables(self) -> None:
        expected = {
            "client_devices",
            "camera_devices",
            "camera_roi_profiles",
            "detection_configs",
            "spot_references",
            "detection_runs",
            "defect_frames",
            "spot_defects",
            "app_settings",
            "report_exports",
        }
        self.assertEqual(set(models.Base.metadata.tables.keys()), expected)
        dialect = mysql.dialect()
        for table in models.Base.metadata.sorted_tables:
            ddl = str(CreateTable(table).compile(dialect=dialect))
            self.assertIn("ENGINE=InnoDB", ddl)
            self.assertIn("utf8mb4", ddl)

    def test_build_database_url_uses_aiomysql_utf8mb4_and_masks_password(self) -> None:
        with (
            patch.object(config, "DB_HOST", "127.0.0.1"),
            patch.object(config, "DB_PORT", 3306),
            patch.object(config, "DB_USER", "hik_user"),
            patch.object(config, "DB_PASSWORD", "p@ss:word/1#"),
            patch.object(config, "DB_NAME", "hik_detect"),
        ):
            self.assertTrue(connection.is_db_configured())
            url = connection.build_database_url()
            self.assertEqual(url.drivername, "mysql+aiomysql")
            self.assertEqual(url.host, "127.0.0.1")
            self.assertEqual(url.port, 3306)
            self.assertEqual(url.username, "hik_user")
            self.assertEqual(url.password, "p@ss:word/1#")
            self.assertEqual(url.database, "hik_detect")
            self.assertEqual(dict(url.query), {"charset": "utf8mb4"})
            self.assertNotIn("p@ss:word/1#", repr(url))

    async def test_unconfigured_db_returns_none_and_rejects_session_request(self) -> None:
        with (
            patch.object(config, "DB_USER", ""),
            patch.object(config, "DB_NAME", ""),
        ):
            self.assertFalse(connection.is_db_configured())
            self.assertIsNone(connection.init_db())
            self.assertEqual(await connection.ping_db(), (False, "unconfigured"))
            self.assertEqual(await connection.database_status(), "unconfigured")
            with self.assertRaises(connection.DatabaseNotConfiguredError):
                async for _ in connection.get_db_session():
                    pass

    async def test_init_ping_session_and_close_lifecycle(self) -> None:
        fake_conn = AsyncMock()
        fake_engine = MagicMock()
        fake_engine.dispose = AsyncMock()

        @asynccontextmanager
        async def ok_connect():
            yield fake_conn

        fake_engine.connect = ok_connect

        with (
            patch.object(config, "DB_HOST", "127.0.0.1"),
            patch.object(config, "DB_PORT", 3306),
            patch.object(config, "DB_USER", "root"),
            patch.object(config, "DB_PASSWORD", "secret"),
            patch.object(config, "DB_NAME", "hik_detect"),
            patch.object(connection, "create_async_engine", return_value=fake_engine) as mock_create,
        ):
            engine = connection.init_db()
            self.assertIs(engine, fake_engine)
            self.assertIs(connection.init_db(), fake_engine)
            mock_create.assert_called_once()
            self.assertEqual(await connection.ping_db(), (True, None))
            fake_conn.execute.assert_awaited_once()
            self.assertEqual(await connection.database_status(), "connected")
            self.assertEqual(fake_conn.execute.await_count, 2)

            async for session in connection.get_db_session():
                self.assertIsInstance(session, AsyncSession)

            status, body = await asgi_get("/api/health")
            self.assertEqual(status, 200)
            self.assertEqual(body, {"status": "ok", "database": "connected"})

            # Simulate temporary MySQL outage.
            @asynccontextmanager
            async def failing_connect():
                raise OperationalError("SELECT 1", {}, Exception("Can't connect to MySQL server"))
                yield

            fake_engine.connect = failing_connect
            ok, err = await connection.ping_db()
            self.assertFalse(ok)
            self.assertIsNotNone(err)
            self.assertEqual(await connection.database_status(), "disconnected")

            status, body = await asgi_get("/api/health")
            self.assertEqual(status, 200)
            self.assertEqual(body, {"status": "ok", "database": "disconnected"})

            await connection.close_db()
            fake_engine.dispose.assert_awaited_once()
            self.assertIsNone(connection.current_engine())
            self.assertEqual(await connection.database_status(), "unconfigured")


if __name__ == "__main__":
    unittest.main()
