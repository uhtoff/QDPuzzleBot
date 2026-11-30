"""Every DAO shares one per-thread MySQLReconnector.

Production MariaDB is shared (Plesk + test bot + live bot, max_connections=151).
Each MySQLReconnector opens one connection per thread (event loop + up to 16
asyncio.to_thread workers), so every extra instance adds ~17 connections per
process. Five instances meant a worst case of ~85; one means ~17. This pins the
connection names and every DAO to the single `mydb` so the count can't creep back.
"""
import bot.store as store
from bot.store import MySQLReconnector


_CONNECTION_NAMES = ("mydb", "activity_db", "sheet_activity_conn", "message_db_conn",
                     "bridge_channels_conn")


def test_connection_names_are_one_object():
    objs = [getattr(store, name) for name in _CONNECTION_NAMES]
    assert all(o is store.mydb for o in objs), {
        n: id(o) for n, o in zip(_CONNECTION_NAMES, objs)}


def test_only_one_reconnector_in_the_store_module():
    reconnectors = {id(v) for v in vars(store).values() if isinstance(v, MySQLReconnector)}
    assert reconnectors == {id(store.mydb)}


def test_every_dao_uses_mydb():
    daos = {name: v for name, v in vars(store).items()
            if isinstance(getattr(v, "mydb", None), MySQLReconnector)}
    assert len(daos) >= 20, sorted(daos)  # sanity: the scan actually found the DAOs
    stray = sorted(n for n, d in daos.items() if d.mydb is not store.mydb)
    assert stray == []
