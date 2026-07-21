"""Tests for wiki graph expansion."""

from ksearch.wiki.graph import WikiGraph
from tests.test_wiki_lint import VALID_BODY, bootstrap_store, write_page


def test_wiki_graph_builds_adjacency_and_neighbors(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        body=VALID_BODY.replace("Evidence.", "See [[Vector Index]]."),
    )
    write_page(
        root,
        "wiki/concepts/vector-index.md",
        page_id="concept-vector-index",
        title="Vector Index",
        body=VALID_BODY,
    )

    graph = WikiGraph(resolver)

    assert graph.build_adjacency_map() == {"concept-agent-memory": ["concept-vector-index"], "concept-vector-index": []}
    neighbors = graph.get_neighbors("concept-agent-memory", hops=1)
    assert neighbors[0].page_id == "concept-vector-index"
    assert neighbors[0].hops == 1


def test_wiki_graph_cluster_includes_linked_pages_with_explanations(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        body=VALID_BODY.replace("Evidence.", "See [[Vector Index]]."),
    )
    write_page(
        root,
        "wiki/concepts/vector-index.md",
        page_id="concept-vector-index",
        title="Vector Index",
        body=VALID_BODY,
    )

    cluster = WikiGraph(resolver).get_entity_cluster(["Agent Memory"], max_hops=1)

    assert [item.page.page_id for item in cluster] == ["concept-agent-memory", "concept-vector-index"]
    linked = next(item for item in cluster if item.page.page_id == "concept-vector-index")
    assert linked.hops == 1
    assert "linked within 1 hop" in linked.explanation
