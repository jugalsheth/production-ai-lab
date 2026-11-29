#!/usr/bin/env python3
"""Snowflake dependency extractor — Mapper W1 (2026-W47).

Reads SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY and emits dependency edges:

    procedure -> table   (a procedure's statements read or write a table)
    view      -> table   (a view read through to its base tables)
    table     -> table   (a write's source tables feed its target table)
    query     -> object  (a standalone read/write with no procedure to own it)

Two modes:

    --fixture FILE   offline. No credentials, no network. Reads a JSON file
                     with the same shape as ACCESS_HISTORY rows (see
                     fixtures/access_history_sample.json).
    --live           runs the query in code/queries/access_history_extract.sql
                     against a real account. Credentials come from env vars
                     only (SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, SNOWFLAKE_PASSWORD,
                     SNOWFLAKE_ROLE, SNOWFLAKE_WAREHOUSE). Nothing is printed
                     that could leak a credential.

Output is a JSON file: {"meta": {...}, "edges": [...]}. The file is fully
deterministic — same input, byte-identical output. No wall-clock timestamps
inside the file; the run summary goes to stdout instead.

Procedure attribution: a stored procedure's CALL is one ACCESS_HISTORY row,
and every SQL statement the procedure runs carries root_query_id = the CALL's
query_id (Snowflake docs, ACCESS_HISTORY view: parent_query_id / root_query_id,
populated since Jan 2024). So attribution is a join on root_query_id, not
CALL parsing. A CALL row itself emits no edge — it defines the actor.

objectDomain is kept on every edge. W3 needs to tell procedures apart from
tables, and flattening domains away is how mappers go wrong.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone


def norm_domain(domain):
    """Snowflake returns mixed case ('Table', 'FUNCTION'). Normalize to Title."""
    d = (domain or "").strip()
    return d[:1].upper() + d[1:].lower() if d else "Unknown"


def short_query_id(query_id):
    """Stable short label for query nodes. Real ids are UUIDs; fixture ids are short."""
    q = str(query_id)
    return q if len(q) <= 12 else q[:8]


class EdgeSet:
    """Deduped edges, keyed by (source, source_domain, target, target_domain, relation)."""

    def __init__(self):
        self._edges = {}

    def add(self, source, source_domain, target, target_domain, relation,
            seen_at, query_id):
        if source == target and source_domain == target_domain:
            return  # self-edge: a table feeding itself is not a dependency
        key = (source, source_domain, target, target_domain, relation)
        e = self._edges.get(key)
        if e is None:
            self._edges[key] = {
                "source": source,
                "source_domain": source_domain,
                "target": target,
                "target_domain": target_domain,
                "relation": relation,
                "first_seen": seen_at,
                "last_seen": seen_at,
                "query_count": 1,
                "query_ids": [query_id],
            }
        else:
            e["first_seen"] = min(e["first_seen"], seen_at)
            e["last_seen"] = max(e["last_seen"], seen_at)
            e["query_count"] += 1
            if query_id not in e["query_ids"]:
                e["query_ids"].append(query_id)

    def sorted_edges(self):
        edges = list(self._edges.values())
        for e in edges:
            e["query_ids"] = sorted(e["query_ids"])
        edges.sort(key=lambda e: (e["source"], e["target"], e["relation"],
                                 e["source_domain"], e["target_domain"]))
        return edges


def objects_of(row, column):
    """Yield (name, domain) pairs from an ACCESS_HISTORY array column."""
    value = row.get(column) or []
    if isinstance(value, str):
        value = json.loads(value)
    for obj in value:
        name = obj.get("objectName")
        if name:
            yield name, norm_domain(obj.get("objectDomain"))


def extract_edges(rows):
    """Core pipeline: ACCESS_HISTORY rows -> (edges, run summary)."""
    rows = sorted(rows, key=lambda r: (r.get("query_start_time") or "",
                                       str(r.get("query_id"))))

    # 1. Procedure actors: a CALL row names its procedure in direct objects.
    #    Every statement the procedure runs points back at it via root_query_id.
    proc_by_root = {}
    for row in rows:
        for name, domain in objects_of(row, "direct_objects_accessed"):
            if domain == "Procedure":
                proc_by_root[str(row.get("query_id"))] = name

    edges = EdgeSet()
    ddl_seen = []
    for row in rows:
        qid = str(row.get("query_id"))
        seen_at = row.get("query_start_time") or ""
        root = row.get("root_query_id")
        actor = proc_by_root.get(str(root)) if root else None
        actor_domain = "Procedure" if actor else "Query"
        actor_label = actor if actor else "query:" + short_query_id(qid)

        # A CALL row defines its procedure. It emits no edge of its own.
        if qid in proc_by_root and not root:
            continue

        if row.get("object_modified_by_ddl"):
            ddl = row["object_modified_by_ddl"]
            ddl_seen.append({
                "query_id": qid,
                "operation": ddl.get("operationType"),
                "object": ddl.get("objectName"),
                "object_domain": norm_domain(ddl.get("objectDomain")),
            })

        direct = list(objects_of(row, "direct_objects_accessed"))
        base = list(objects_of(row, "base_objects_accessed"))
        direct_set = set(direct)
        accessed = {(n, d) for n, d in direct + base}
        modified = list(objects_of(row, "objects_modified"))
        modified_names = {n for n, _ in modified}
        has_direct_view = any(d == "View" for _, d in direct)

        # View -> base tables. The view is the thing the query named; the base
        # tables are where the data actually lives. If a view lists no base
        # tables, fall through and record the view itself as read.
        for name, domain in direct:
            if domain != "View":
                continue
            base_tables = [(n, d) for n, d in base if d == "Table"]
            if base_tables:
                for t_name, t_domain in base_tables:
                    edges.add(name, "View", t_name, t_domain, "reads",
                              seen_at, qid)
            else:
                edges.add(actor_label, actor_domain, name, "View", "reads",
                          seen_at, qid)

        # Actor/query -> each accessed object (skip views already covered above,
        # and skip base-only tables when a direct view explains them — the
        # view -> table edges already represent that access).
        for name, domain in sorted(accessed):
            if domain == "View":
                continue
            if (domain == "Table" and (name, domain) not in direct_set
                    and has_direct_view):
                continue
            relation = "writes" if name in modified_names else "reads"
            edges.add(actor_label, actor_domain, name, domain, relation,
                      seen_at, qid)

        # Table -> table lineage: the sources a write drew from feed its target.
        # Prefer the write's own baseSources/directSources; fall back to the
        # row's base tables. Also record the writer -> written object: a CTAS
        # target, for example, is not in the accessed lists, so without this
        # the write would have lineage but no writer.
        for m_name, m_domain in modified:
            # The accessed loop above already emitted writer -> M when M was
            # named in the query. Only add it here when M was not accessed
            # directly (a CTAS target, for example).
            if (m_name, m_domain) not in accessed:
                edges.add(actor_label, actor_domain, m_name, m_domain,
                          "writes", seen_at, qid)
            sources = set()
            for obj in (row.get("objects_modified") or []):
                if isinstance(obj, str):
                    obj = json.loads(obj)
                if obj.get("objectName") != m_name:
                    continue
                for key in ("baseSources", "directSources"):
                    for src in obj.get(key) or []:
                        sources.add((src.get("objectName"),
                                     norm_domain(src.get("objectDomain"))))
            if not sources:
                sources = {(n, d) for n, d in base if d == "Table"}
            for s_name, s_domain in sorted(sources):
                if s_name:
                    edges.add(s_name, s_domain, m_name, m_domain, "writes",
                              seen_at, qid)

    times = [r.get("query_start_time") for r in rows if r.get("query_start_time")]
    summary = {
        "rows_read": len(rows),
        "edges": len(edges.sorted_edges()),
        "procedures_seen": len(proc_by_root),
        "ddl_operations": ddl_seen,
        "window_covered": {
            "start": min(times) if times else None,
            "end": max(times) if times else None,
        },
        "max_query_start_time": max(times) if times else None,
    }
    return edges.sorted_edges(), summary


def load_fixture(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and "access_history" in data:
        return data["access_history"], data.get("meta", {}).get("window")
    if isinstance(data, list):
        return data, None
    raise ValueError("fixture must be a JSON object with an access_history list")


def run_live(account, user, password, role, warehouse, window_days):
    """Live mode. Reads the worksheet query from code/queries/ and runs it.

    The snowflake-connector import is lazy so --fixture works with stdlib only.
    """
    try:
        import snowflake.connector
    except ImportError:
        print("live mode needs snowflake-connector-python:\n"
              "  pip install snowflake-connector-python",
              file=sys.stderr)
        raise SystemExit(2)

    sql_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "queries", "access_history_extract.sql")
    with open(sql_path, "r", encoding="utf-8") as f:
        sql_text = f.read()

    # The file holds two statements: the extract query, then the
    # QUERY_HISTORY count query used by parity check 1. Split on the marker.
    extract_sql, count_sql = sql_text.split("-- QUERY_HISTORY COUNT --")

    conn = snowflake.connector.connect(
        account=account, user=user, password=password,
        role=role or None, warehouse=warehouse or None,
    )
    try:
        cur = conn.cursor()
        cur.execute(extract_sql, {"window_days": window_days})
        cols = [c[0].lower() for c in cur.description]
        rows = []
        for rec in cur.fetchall():
            row = dict(zip(cols, rec))
            for key in ("direct_objects_accessed", "base_objects_accessed",
                        "objects_modified", "object_modified_by_ddl"):
                if isinstance(row.get(key), str):
                    row[key] = json.loads(row[key])
            rows.append(row)
        cur.execute(count_sql, {"window_days": window_days})
        qh_count = cur.fetchone()[0]
    finally:
        conn.close()
    return rows, qh_count


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fixture", help="offline JSON fixture file")
    ap.add_argument("--live", action="store_true",
                    help="run against a real Snowflake account")
    ap.add_argument("--account", default=os.environ.get("SNOWFLAKE_ACCOUNT"))
    ap.add_argument("--user", default=os.environ.get("SNOWFLAKE_USER"))
    ap.add_argument("--role", default=os.environ.get("SNOWFLAKE_ROLE"))
    ap.add_argument("--warehouse", default=os.environ.get("SNOWFLAKE_WAREHOUSE"))
    ap.add_argument("--window-days", type=int, default=7)
    ap.add_argument("--out", default="edges.json",
                    help="output file for the edge JSON (default: edges.json)")
    ap.add_argument("--dump-rows", default=None,
                    help="also write the raw ACCESS_HISTORY rows as JSON")
    args = ap.parse_args(argv)

    if bool(args.fixture) == bool(args.live):
        ap.error("pick exactly one mode: --fixture FILE or --live")

    qh_count = None
    if args.fixture:
        rows, window = load_fixture(args.fixture)
        mode = "fixture"
    else:
        password = os.environ.get("SNOWFLAKE_PASSWORD")
        if not args.account or not args.user or not password:
            ap.error("live mode needs SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER and "
                     "SNOWFLAKE_PASSWORD (env vars).")
        rows, qh_count = run_live(args.account, args.user, password,
                                  args.role, args.warehouse, args.window_days)
        mode = "live"
        window = None

    edges, summary = extract_edges(rows)

    if args.dump_rows:
        with open(args.dump_rows, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=2, sort_keys=True, default=str)
            f.write("\n")

    out = {
        "meta": {
            "mode": mode,
            "window_days": args.window_days,
            "fixture_window": window,
            "rows_read": summary["rows_read"],
            "edges": summary["edges"],
            "procedures_seen": summary["procedures_seen"],
            "window_covered": summary["window_covered"],
            "max_query_start_time": summary["max_query_start_time"],
            "query_history_count": qh_count,
            "ddl_operations": summary["ddl_operations"],
        },
        "edges": edges,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, sort_keys=True)
        f.write("\n")

    print(f"mode: {mode}")
    print(f"rows read from ACCESS_HISTORY: {summary['rows_read']}")
    if qh_count is not None:
        print(f"queries in QUERY_HISTORY over the same window: {qh_count}")
    print(f"edges written to {args.out}: {summary['edges']}")
    print(f"procedures seen: {summary['procedures_seen']}")
    print(f"window actually covered: {summary['window_covered']['start']} "
          f"to {summary['window_covered']['end']}")
    print(f"max QUERY_START_TIME seen: {summary['max_query_start_time']}")
    for ddl in summary["ddl_operations"]:
        print(f"DDL in window: {ddl['operation']} {ddl['object']} "
              f"({ddl['object_domain']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
