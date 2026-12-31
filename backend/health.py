from .db.connection import database_status


async def health() -> dict[str, str]:
    return {"status": "ok", "database": await database_status()}
