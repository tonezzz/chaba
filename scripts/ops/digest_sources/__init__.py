"""digest-engine sources — one module per digest tenant.

Contract documented in scripts/ops/digest-engine.py. Modules are loaded
by path (importlib), not as a package — keep imports self-contained
(sys.path inserts for scripts/lib, scripts/board, sibling ops modules).
"""
