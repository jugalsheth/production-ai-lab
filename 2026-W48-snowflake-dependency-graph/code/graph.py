#!/usr/bin/env python3
"""Snowflake dependency graph — Mapper W2 (2026-W48).

Turns W1's edges into a picture you can argue with.

Input is an edges JSON file in W1's format: {"meta": {...}, "edges": [...]},
where each edge has source, source_domain, target, target_domain, relation
("reads" / "writes"). That is the output of
2026-W47-snowflake-dependency-extractor/code/extract.py, or the checked-in
fixtures/graph_sample_edges.json.

What it does:

    - builds the directed graph (nodes are (name, domain) pairs — a
      procedure, a view and a table can share a name, and flattening domains
      away is how mappers produce edges that look right and mean nothing)
    - finds directed cycles (a table feeding a table that feeds it back
      is a pipeline that can never be reasoned about in order). Cycles
      are found on the stored edges: for W1's edge format only tables
      can sit in a stored cycle, and a table's outgoing edges are always
      "writes", so a stored cycle is exactly a pipeline ordering cycle.
      A procedure that reads a table it writes is a 2-node dependency
      cycle, not a pipeline cycle — it is reported separately as
      read-modify-write, which is normal for incremental loads.
    - finds dead ends: tables written in the window and consumed by
      nothing (candidate dead data — W3's unused-procedure detection
      starts here). A consumer is an outgoing edge or a "reads" edge
      into the table; a table read by one ad-hoc query is not dead.
    - finds unfed reads: tables/stages/functions read but never written in
      the window (expected for raw sources; flagged, not an error)
    - flags dropped objects: endpoints that W1's meta lists as DROPped, so
      a dropped table is explained instead of looking like a gap
    - counts weakly-connected components (a graph that splits in two is
      two systems, not one)
    - answers "what breaks if I change this table": downstream(node) and
      upstream(node), by BFS over the dependency direction (see Graph),
      and reports the largest blast radius

Query nodes (query:<id>) are kept by default. W1 kept them because dropping
a read to make the graph prettier is exactly the kind of silent loss this
lab exists to catch. --drop-queries removes them, but it prints how many
it dropped, so the loss is counted, not hidden.

Output: a text summary on stdout, plus --out (graph JSON) and --dot
(Graphviz DOT, deterministic — same input, byte-identical output).
Render the DOT with:  dot -Tpng graph.dot -o graph.png

Stdlib only. No credentials, no network.
"""

import argparse
import json
import os
import sys
from collections import defaultdict

# Domains that hold data. Views are definitions, not data stores: a view is
# never "written" by the pipeline, so flagging every view as unfed would be
# noise. Procedures and queries are actors, not data.
DATA_DOMAINS = ("Table", "Stage", "Function")

SHAPES = {
    "Procedure": "box",
    "Table": "cylinder",
    "View": "ellipse",
    "Stage": "folder",
    "Function": "hexagon",
    "Query": "diamond",
}


def short_name(name):
    """Last segment of a dotted name; query:q05 -> q05."""
    if name.startswith("query:"):
        return name.split(":", 1)[1]
    return name.rsplit(".", 1)[-1]


def node_id(name, domain):
    return name + "|" + domain


def load_edges(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        return data.get("edges", []), data.get("meta") or {}
    return data, {}


class Graph:
    """Directed graph over (name, domain) nodes."""

    def __init__(self, edges, meta=None):
        self.meta = meta or {}
        self.out = defaultdict(list)   # node -> [(target, relation)]
        self.in_ = defaultdict(list)   # node -> [(source, relation)]
        # Dependency direction. W1's edges mix two directions, and the
        # blast-radius question needs the dependency one:
        #   - a "writes" edge src -> tgt means tgt depends on src
        #     (tgt is built from src)
        #   - a "reads" edge src -> tgt means src depends on tgt
        #     (src consumes tgt)
        # dep_out[N] = nodes that depend on N (its downstream).
        # dep_in[N]  = nodes N depends on (its upstream).
        # Following stored edges naively gets this wrong: a view's
        # outgoing "reads" edges point at its inputs, not its dependents.
        self.dep_out = defaultdict(set)
        self.dep_in = defaultdict(set)
        self.nodes = set()
        for e in edges:
            src = (e["source"], e["source_domain"])
            tgt = (e["target"], e["target_domain"])
            self.nodes.add(src)
            self.nodes.add(tgt)
            self.out[src].append((tgt, e["relation"]))
            self.in_[tgt].append((src, e["relation"]))
            if e["relation"] == "writes":
                self.dep_out[src].add(tgt)
                self.dep_in[tgt].add(src)
            elif e["relation"] == "reads":
                self.dep_out[tgt].add(src)
                self.dep_in[src].add(tgt)
        for node in self.nodes:
            self.out.setdefault(node, [])
            self.in_.setdefault(node, [])
            self.dep_out.setdefault(node, set())
            self.dep_in.setdefault(node, set())

    def edge_count(self):
        return sum(len(v) for v in self.out.values())

    def dropped_nodes(self):
        """Endpoints W1's meta lists as DROPped. Explained, not a gap."""
        dropped = set()
        for ddl in self.meta.get("ddl_operations") or []:
            if (ddl.get("operation") or "").upper() == "DROP":
                dropped.add((ddl.get("object"), ddl.get("object_domain")))
        return {n for n in dropped if n in self.nodes}

    def find_cycles(self, max_cycle_length=None):
        """Elementary directed cycles, canonicalized and deduped.

        DFS from every node, looking for a path back to the start node.
        Each cycle is rotated to start at its lexicographically smallest
        node so the same cycle found from different entry points dedupes.
        Self-loops (a node pointing at itself) are a cycle of length 1;
        W1's extractor drops self-edges, so they cannot occur from W1
        output, but a hand-written edges file could contain one.

        max_cycle_length caps the length of cycles reported. Elementary
        cycle enumeration is exponential in the worst case — on a large
        real graph, run it on a filtered subgraph or cap the length.
        """
        # Long chains in a real warehouse exceed Python's default
        # recursion limit (1000). Bump it; the depth is bounded by the
        # longest simple path, and the cap above bounds the work.
        sys.setrecursionlimit(10000)
        cycles = set()
        nodes = sorted(self.nodes)
        adjacency = {n: sorted({t for t, _ in self.out[n]}) for n in nodes}
        for start in nodes:
            stack = [start]
            on_stack = {start}
            # Iterative DFS with an explicit path; only nodes >= start in
            # sort order are visited, so each cycle is found once, from its
            # smallest node.
            def dfs(current):
                for nxt in adjacency[current]:
                    if nxt == start:
                        if len(stack) > 1 or current == start:
                            cycles.add(tuple(stack))
                    elif (nxt not in on_stack and nxt >= start
                            and (max_cycle_length is None
                                 or len(stack) < max_cycle_length)):
                        on_stack.add(nxt)
                        stack.append(nxt)
                        dfs(nxt)
                        stack.pop()
                        on_stack.discard(nxt)
            dfs(start)
        return sorted(cycles)

    def cycle_edges(self, cycles):
        """(source, target) pairs that take part in any cycle."""
        out = set()
        for cyc in cycles:
            for i, node in enumerate(cyc):
                out.add((node, cyc[(i + 1) % len(cyc)]))
        return out

    def dead_ends(self):
        """Data objects written in the window and consumed by nothing.

        A table with incoming writes and no consumers is a dead end:
        something produced it and nothing used it. Candidate dead data.
        A consumer is either an outgoing edge (the object feeds something
        downstream) or an incoming "reads" edge (a procedure, query or
        view reads it). A table that is written and then read by one
        ad-hoc query is not dead — it has exactly one consumer.
        """
        out = set()
        for name, domain in sorted(self.nodes):
            if domain not in DATA_DOMAINS:
                continue
            incoming = self.in_[(name, domain)]
            if (any(rel == "writes" for _, rel in incoming)
                    and not self.out[(name, domain)]
                    and not any(rel == "reads" for _, rel in incoming)):
                out.add((name, domain))
        return out

    def read_modify_write(self):
        """(actor, table) pairs where the actor both reads and writes the
        same table. In dependency terms that is a 2-node cycle, but it is
        normal for incremental loads — the procedure reads the current
        rows and writes new ones. Named separately so it is not mistaken
        for a pipeline cycle and not hidden either."""
        pairs = set()
        for src in sorted(self.nodes):
            read_targets = {t for t, r in self.out[src] if r == "reads"}
            write_targets = {t for t, r in self.out[src] if r == "writes"}
            for tgt in read_targets & write_targets:
                pairs.add((src, tgt))
        return sorted(pairs)

    def unfed_reads(self):
        """Data objects read but never written in the window.

        Expected for raw sources — their data comes from outside the window
        or outside the warehouse. Flagged, not an error. Dropped objects are
        excluded: they are explained, not unfed.
        """
        dropped = self.dropped_nodes()
        out = set()
        for name, domain in sorted(self.nodes):
            if domain not in DATA_DOMAINS:
                continue
            if (name, domain) in dropped:
                continue
            incoming = self.in_[(name, domain)]
            if (any(rel == "reads" for _, rel in incoming)
                    and not any(rel == "writes" for _, rel in incoming)):
                out.add((name, domain))
        return out

    def components(self):
        """Weakly-connected components (direction ignored)."""
        parent = {n: n for n in self.nodes}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        for src in self.nodes:
            for tgt, _ in self.out[src]:
                ra, rb = find(src), find(tgt)
                if ra != rb:
                    parent[ra] = rb
        groups = defaultdict(list)
        for n in self.nodes:
            groups[find(n)].append(n)
        return sorted((sorted(v) for v in groups.values()),
                      key=lambda v: (len(v), v))

    def reachable(self, start, forward=True):
        """All nodes reachable from start in dependency direction.

        forward=True  -> downstream: nodes that depend on start, directly
                         or transitively (its blast radius).
        forward=False -> upstream: nodes start depends on, directly or
                         transitively (its lineage).
        The start node itself is excluded, even when a cycle leads back
        to it."""
        adj = self.dep_out if forward else self.dep_in
        seen = set()
        stack = list(adj[start])
        while stack:
            node = stack.pop()
            if node in seen or node == start:
                continue
            seen.add(node)
            stack.extend(adj[node])
        return seen

    def largest_blast_radius(self):
        """(node, downstream count) for the node with the most downstream
        dependents. Ties break on the node name, so the answer is stable."""
        best = None
        best_count = -1
        for node in sorted(self.nodes):
            count = len(self.reachable(node, forward=True))
            if count > best_count:
                best, best_count = node, count
        return best, best_count

    def drop_queries(self):
        """Remove query nodes. Returns how many were dropped. The caller
        prints the count — the loss is counted, not hidden."""
        queries = [n for n in self.nodes if n[1] == "Query"]
        for node in queries:
            self.nodes.discard(node)
            self.out.pop(node, None)
            self.in_.pop(node, None)
        for node in self.nodes:
            self.out[node] = [(t, r) for t, r in self.out[node]
                              if t[1] != "Query"]
            self.in_[node] = [(s, r) for s, r in self.in_[node]
                              if s[1] != "Query"]
        return len(queries)


def fmt_node(node):
    name, domain = node
    return f"{name} ({domain})"


def summarize(graph, max_cycle_length=None):
    cycles = graph.find_cycles(max_cycle_length=max_cycle_length)
    dead = graph.dead_ends()
    unfed = graph.unfed_reads()
    dropped = graph.dropped_nodes()
    rmw = graph.read_modify_write()
    comps = graph.components()
    blast_node, blast_count = graph.largest_blast_radius()
    return {
        "nodes": len(graph.nodes),
        "edges": graph.edge_count(),
        "cycles": [list(c) for c in cycles],
        "cycle_count": len(cycles),
        "read_modify_write": [[list(a), list(t)] for a, t in rmw],
        "read_modify_write_count": len(rmw),
        "dead_ends": sorted(dead),
        "unfed_reads": sorted(unfed),
        "dropped": sorted(dropped),
        "components": len(comps),
        "component_sizes": sorted((len(c) for c in comps), reverse=True),
        "largest_blast_radius": {
            "node": list(blast_node) if blast_node else None,
            "downstream": blast_count,
        },
    }


def to_dot(graph, summary):
    """Deterministic DOT. Same input, byte-identical output.

    Shapes by domain, writes solid / reads dashed, cycle edges red,
    dead ends red-bordered, dropped objects grey and dashed, query nodes
    grey diamonds. Labels are the short name plus the domain — the full
    name is the node id, so nothing is lost.
    """
    cycles = [tuple(c) for c in summary["cycles"]]
    cyc_edges = graph.cycle_edges(cycles)
    rmw_edges = {(a, t) for a, t in graph.read_modify_write()}
    dead = {tuple(n) for n in summary["dead_ends"]}
    dropped = {tuple(n) for n in summary["dropped"]}
    lines = ["digraph dependencies {"]
    lines.append("  rankdir=LR;")
    lines.append(f'  label="Snowflake dependency graph — '
                 f'{summary["nodes"]} nodes, {summary["edges"]} edges, '
                 f'{summary["cycle_count"]} cycle(s), '
                 f'{len(dead)} dead end(s)";')
    lines.append("  labelloc=t;")
    for node in sorted(graph.nodes):
        name, domain = node
        nid = node_id(name, domain)
        attrs = [f'shape={SHAPES.get(domain, "ellipse")}',
                 f'label="{short_name(name)}\\n{domain}"']
        if node in dead:
            attrs.append("color=red")
            attrs.append("penwidth=2")
        if node in dropped:
            attrs.append('color=grey')
            attrs.append('style="dashed,filled"')
            attrs.append('fillcolor="#eeeeee"')
        if domain == "Query":
            attrs.append("color=grey")
        lines.append(f'  "{nid}" [{", ".join(attrs)}];')
    for src in sorted(graph.nodes):
        for tgt, rel in sorted(graph.out[src],
                               key=lambda x: (x[0], x[1])):
            style = "solid" if rel == "writes" else "dashed"
            attrs = [f'label="{rel}"', f"style={style}"]
            if (src, tgt) in cyc_edges:
                attrs.append("color=red")
                attrs.append("penwidth=2")
            elif (src, tgt) in rmw_edges:
                attrs.append("color=darkorange")
                attrs.append("penwidth=2")
            lines.append(f'  "{node_id(*src)}" -> "{node_id(*tgt)}" '
                         f'[{", ".join(attrs)}];')
    lines.append("}")
    return "\n".join(lines) + "\n"


def graph_json(graph, summary):
    nodes = [{"name": n, "domain": d,
              "downstream": len(graph.reachable((n, d), forward=True)),
              "upstream": len(graph.reachable((n, d), forward=False))}
             for n, d in sorted(graph.nodes)]
    edges = [{"source": s, "source_domain": sd,
              "target": t, "target_domain": td, "relation": r}
             for (s, sd) in sorted(graph.nodes)
             for (t, td), r in sorted(graph.out[(s, sd)],
                                       key=lambda x: (x[0], x[1]))]
    return {
        "summary": summary,
        "nodes": nodes,
        "edges": edges,
        "cycles": summary["cycles"],
        "read_modify_write": summary["read_modify_write"],
        "dead_ends": [list(n) for n in summary["dead_ends"]],
        "unfed_reads": [list(n) for n in summary["unfed_reads"]],
        "dropped": [list(n) for n in summary["dropped"]],
        "components": [[list(n) for n in c]
                       for c in graph.components()],
    }


def print_summary(summary):
    print(f"nodes: {summary['nodes']}")
    print(f"edges: {summary['edges']}")
    print(f"cycles: {summary['cycle_count']}")
    for cyc in summary["cycles"]:
        print("  cycle: " + " -> ".join(fmt_node(tuple(n)) for n in cyc)
              + " -> " + fmt_node(tuple(cyc[0])))
    print(f"read-modify-write (actor reads a table it writes): "
          f"{summary['read_modify_write_count']}")
    for actor, table in summary["read_modify_write"]:
        print("  read-modify-write: " + fmt_node(tuple(actor)) + " <-> "
              + fmt_node(tuple(table)))
    print(f"dead ends (written, consumed by nothing): "
          f"{len(summary['dead_ends'])}")
    for n in summary["dead_ends"]:
        print("  dead end: " + fmt_node(tuple(n)))
    print(f"unfed reads (read, never written): "
          f"{len(summary['unfed_reads'])}")
    for n in summary["unfed_reads"]:
        print("  unfed: " + fmt_node(tuple(n)))
    print(f"dropped (explained): {len(summary['dropped'])}")
    for n in summary["dropped"]:
        print("  dropped: " + fmt_node(tuple(n)))
    print(f"components: {summary['components']} "
          f"(sizes {summary['component_sizes']})")
    blast = summary["largest_blast_radius"]
    print(f"largest blast radius: {fmt_node(tuple(blast['node']))} — "
          f"{blast['downstream']} downstream")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--edges", required=True,
                    help="edges JSON from W1's extract.py (or a fixture)")
    ap.add_argument("--out", default=None,
                    help="write the graph JSON here")
    ap.add_argument("--dot", default=None,
                    help="write the Graphviz DOT here")
    ap.add_argument("--blast", default=None,
                    help="print the downstream set of this node "
                         "(full name, e.g. LAB_DEMO.MART.ORDER_SUMMARY)")
    ap.add_argument("--upstream", default=None,
                    help="print the upstream set of this node (full name)")
    ap.add_argument("--drop-queries", action="store_true",
                    help="drop query nodes (prints how many were dropped)")
    ap.add_argument("--max-cycle-length", type=int, default=None,
                    help="only report cycles up to this length (large real "
                         "graphs: cycle enumeration is exponential)")
    args = ap.parse_args(argv)

    edges, meta = load_edges(args.edges)
    graph = Graph(edges, meta)
    if args.drop_queries:
        dropped = graph.drop_queries()
        print(f"dropped {dropped} query node(s) (--drop-queries)")

    summary = summarize(graph, max_cycle_length=args.max_cycle_length)
    print_summary(summary)

    def find_node(name):
        matches = [n for n in graph.nodes if n[0] == name]
        if not matches:
            print(f"node not found: {name}", file=sys.stderr)
            raise SystemExit(2)
        return matches[0]

    if args.blast:
        node = find_node(args.blast)
        down = sorted(graph.reachable(node, forward=True))
        print(f"\ndownstream of {fmt_node(node)}: {len(down)}")
        for n in down:
            print("  " + fmt_node(n))

    if args.upstream:
        node = find_node(args.upstream)
        up = sorted(graph.reachable(node, forward=False))
        print(f"\nupstream of {fmt_node(node)}: {len(up)}")
        for n in up:
            print("  " + fmt_node(n))

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(graph_json(graph, summary), f, indent=2, sort_keys=True)
            f.write("\n")
        print(f"\ngraph JSON written to {args.out}")

    if args.dot:
        with open(args.dot, "w", encoding="utf-8") as f:
            f.write(to_dot(graph, summary))
        print(f"DOT written to {args.dot} "
              f"(render: dot -Tpng {args.dot} -o graph.png)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
