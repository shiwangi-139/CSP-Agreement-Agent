"""
Org (tenant) registry -- the control-plane source of truth for which banks
exist and where each bank's database lives.

Isolation model: SILO (database-per-bank). Each org (bank) has its OWN
PostgreSQL database. This module holds only NON-SECRET routing metadata
(slugs, which orgs are active); the actual connection URLs come from the
environment, never the repo:

    DATABASE_URL              -> the default org's database (back-compat)
    DATABASE_URL_<SLUG>       -> that org's database, e.g. DATABASE_URL_ESAF
    ORG_SLUGS=sbi,esaf        -> which orgs are active (default: just DEFAULT_ORG)
    DEFAULT_ORG=sbi           -> the single tenant that existed before multi-tenancy

Nothing here is wired into the request path yet. db.py uses it to build one
engine (connection pool) per org; later increments resolve the org from the
logged-in session and route the database session accordingly.
"""
import os

from .config import DATABASE_URL

# The tenant that existed before multi-tenancy. Its database is the plain
# DATABASE_URL, so single-bank deployments keep working with no new config.
DEFAULT_ORG = (os.getenv("DEFAULT_ORG") or "sbi").strip().lower()


def normalize(org):
    """Canonical form of an org slug: lower-case, trimmed; None -> default."""
    if not org:
        return DEFAULT_ORG
    return str(org).strip().lower()


def known_orgs():
    """Active org slugs. DEFAULT_ORG is always included and listed first."""
    raw = os.getenv("ORG_SLUGS", "")
    slugs = [s.strip().lower() for s in raw.split(",") if s.strip()]
    if DEFAULT_ORG not in slugs:
        slugs.insert(0, DEFAULT_ORG)
    return slugs


def is_known(org):
    """True if `org` is an active, configured tenant."""
    return normalize(org) in known_orgs()


def db_url_for(org):
    """
    The database URL for one org. Looks up DATABASE_URL_<SLUG> first; the
    default org falls back to DATABASE_URL. Raises for an unconfigured org
    rather than silently handing back the wrong bank's database.
    """
    org = normalize(org)
    url = os.getenv(f"DATABASE_URL_{org.upper()}")
    if url:
        return url
    if org == DEFAULT_ORG:
        return DATABASE_URL
    raise RuntimeError(
        f"No database configured for org '{org}'. "
        f"Set DATABASE_URL_{org.upper()} in the environment."
    )
