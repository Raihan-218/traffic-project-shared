"""Database connection and first-time setup.

Module owner: Sheikh Raihan (API, Security, Backend)
"""

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from backend.models import Approach, Base, Junction
from decision.network import Network


class Database:
    def __init__(self, url: str) -> None:
        is_sqlite = url.startswith("sqlite")
        options = {"connect_args": {"check_same_thread": False}} if is_sqlite else {}
        self.engine = create_engine(url, pool_pre_ping=True, **options)
        if is_sqlite:   # SQLite ignores foreign keys unless asked
            event.listen(self.engine, "connect",
                         lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"))
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    def create(self, network: Network) -> None:
        Base.metadata.create_all(self.engine)
        with self.sessions.begin() as session:
            for junction in network.junctions.values():
                session.merge(Junction(id=junction.id, name=junction.name))
            session.flush()
            for junction in network.junctions.values():
                for name in junction.approaches:
                    session.merge(Approach(junction_id=junction.id, name=name))

    def session(self) -> Iterator[Session]:
        with self.sessions() as session:
            yield session

    def save(self, rows: list) -> None:
        """Store rows in one transaction: all of them or none."""
        with self.sessions.begin() as session:
            session.add_all(rows)
