---
title: Graph view
description: Interactive view of the knowledge graph. Datasets, problems, findings, evidence, tasks and capabilities, and how they connect.
hide:
  - navigation
  - toc
---

# Graph view

The overview links each dataset to the problems it has findings for. Click a node to see its neighbours: from a dataset to its findings, from a finding to its evidence and the MEDS-DEV tasks it affects, from a task to the capabilities it requires. The panel on the right lists every neighbour with a link to its page. Scroll to zoom and drag the background to pan. The address bar keeps the current view, so you can share a link to it.

<div id="kg-app" data-root="../../"><p>The graph view needs JavaScript. The same information is in the <a href="../../problems/matrix/">dataset × problem matrix</a> and on each finding's page.</p></div>

The data comes from [`api/graph.json`](../api/graph.json). The [graph model](index.md) page describes the node and edge types and the JSON-LD and N-Triples exports.
