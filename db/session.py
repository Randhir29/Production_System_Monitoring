from core.config import settings
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

#The engine is responsible for managing database connectivity and the connection pool.engine = one database connection.

engine = create_async_engine(
    settings.database_url,
)

#sessionmaker is a factory for creating SQLAlchemy Session objects.

AsyncSessionLocal= async_sessionmaker(
    bind=engine,
    autoflush=False, #so SQLAlchemy doesn't unexpectedly flush pending changes during an unrelated query.
    expire_on_commit = False,
)