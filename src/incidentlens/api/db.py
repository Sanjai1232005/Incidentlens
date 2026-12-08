"""Postgres connection helpers for the API and the LangGraph checkpointer."""

from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit


def conninfo_for_schema(url: str, schema: str | None) -> str:
    """The database URL with search_path set to `schema` (tests use a throwaway one)."""
    if not schema:
        return url
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    query["options"] = f"-c search_path={schema},public"
    # quote (not the default quote_plus): libpq reads %20 as a space but not '+'
    return urlunsplit(parts._replace(query=urlencode(query, quote_via=quote)))
