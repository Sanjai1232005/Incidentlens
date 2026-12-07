"""Deterministic telemetry tools (no LLM). All reads go through `store.connect`,
which hides every row after the incident clock's "now"."""
