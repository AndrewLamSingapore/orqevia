# Bounded contradiction-core audit — offline candidate

The existing ORQEVIA constraint engine searches for a witness or returns a bounded search result; the hybrid path checks untrusted model proposals. This supplementary qualification tool audits small typed integer problems independently of search pruning, using complete Cartesian assignment enumeration and the existing direct predicate checker. It never invokes a model or dispatches a tool. It accepts at most 16 variables and 32 constraints, with at most 10,000 complete assignment checks shared across the original problem and deletion trials, also respecting the supplied max_nodes as a conservative additional cap. These assignment checks are not the search engine's visited-node metric.

A found valid assignment establishes SAT for the stipulated mathematical problem. Exhaustive failure establishes UNSAT in that finite domain. Budget exhaustion before exhaustive failure stays UNKNOWN. After UNSAT, remove a constraint only if complete re-enumeration still establishes UNSAT. A finished deletion pass produces a deletion-minimal core (each retained constraint is necessary for that core); it is not necessarily the smallest possible core. When the remaining budget runs out, retain only the last established UNSAT subset without claiming minimality. Indices bind to the caller's original constraint order; no authentication of the problem is implied.

Run from repository root:
```sh
python -m pytest -q tests/test_constraint_core_audit.py
```

The tests include 120 fixed-seed independent pairwise-predicate oracle cases, invalid budgets and exhaustion boundaries. This is a source qualification candidate, not an independent real-world result or production reasoning capability. No new coordinator, model call, runtime permission, worker admission, Academy/Library mutation or ABEX/DELL changes. The existing hybrid path and semantic qualification remain unchanged. Future evaluation should compare completed audit results against the owning symbolic engine on separately frozen cases, preserving UNKNOWN outcomes and measuring distinct resource units.
