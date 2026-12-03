"""The researched FPV catalogue rows, one module per research area (spec section 10).

Rows live in code as frozen, sourced models; `src.tools.database.fpv_seed` prices them and seeds the `fpv_*` tables.
This package imports only schemas, never the database modules (ruling PF-4).
"""
