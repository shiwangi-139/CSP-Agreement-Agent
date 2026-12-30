import threading

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from . import orgs
from .config import DATABASE_URL

# --- Single-tenant default path (UNCHANGED; every current caller uses this) ---
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# --- Multi-tenant (silo) routing: one engine + session factory per org -------
# Each bank has its OWN database. engine_for(org) builds and caches a connection
# pool per org. When an org's URL resolves to the shared DATABASE_URL (the
# default org, in the common case) we reuse the pool above instead of opening a
# duplicate. Nothing in the request path calls these yet -- they are the
# foundation the next increment wires into auth.
_engines = {}
_sessionmakers = {}
_cache_lock = threading.Lock()


def _resolve(org):
    """Normalize, reject inactive orgs (not in ORG_SLUGS), return (org, url).

    Routing through db_url_for keeps this consistent with the registry, so an
    operator-set DATABASE_URL_<SLUG> always wins -- including for the default
    org -- instead of being silently overridden by DATABASE_URL.
    """
    org = orgs.normalize(org)
    if not orgs.is_known(org):
        raise RuntimeError(f"Unknown or deactivated org '{org}'.")
    return org, orgs.db_url_for(org)


def engine_for(org):
    org, url = _resolve(org)
    if url == DATABASE_URL:
        return engine                       # reuse the shared pool, no duplicate
    with _cache_lock:
        eng = _engines.get(org)
        if eng is None:
            eng = create_engine(url, pool_pre_ping=True)
            _engines[org] = eng
        return eng


def sessionmaker_for(org):
    org, url = _resolve(org)
    if url == DATABASE_URL:
        return SessionLocal
    eng = engine_for(org)                    # builds/caches the engine (locks internally)
    with _cache_lock:
        sm = _sessionmakers.get(org)
        if sm is None:
            sm = sessionmaker(autocommit=False, autoflush=False, bind=eng)
            _sessionmakers[org] = sm
        return sm


def get_db_for(org):
    """Tenant-aware twin of get_db(): yields a session bound to `org`'s database."""
    db = sessionmaker_for(org)()
    try:
        yield db
    finally:
        db.close()

