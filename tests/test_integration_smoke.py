#!/usr/bin/env python3
"""Verify all parent feature modules import cleanly and integrate."""
import sys
sys.path.insert(0, "src")

# Test imports from parent task 1 (BM25/indexing)
from ksearch.knowledge.bm25_index import BM25Index
from ksearch.cache_layer.repository import CacheRepository
from ksearch.knowledge.vector_store import KnowledgeVectorStore

# Test imports from parent task 2 (query processing)
from ksearch.searching.query_parser import parse_query, ParsedQuery, matches_title_filter, matches_filetype_filter
from ksearch.web.search_client import SearXNGClient

# Test the combined search service
from ksearch.searching.service import SearchEngine

print("All modules import cleanly")

# Verify parse_query functionality
print("\nQueryParser (parse_query) operator tests:")
all_ok = True
tests = [
    ("site:github.com python async",),
    ("filetype:pdf machine learning",),
    ('"exact phrase" -exclude term',),
    ("intitle:test lang:en",),
    ("python OR java",),
]
for (query,) in tests:
    try:
        result = parse_query(query)
        assert isinstance(result, ParsedQuery), f"Expected ParsedQuery, got {type(result)}"
        print(f"  PASS  {query!r} -> terms={result.terms}, site={result.site_filter!r}")
    except Exception as e:
        print(f"  FAIL  {query!r}: {e}")
        all_ok = False

# Verify BM25Index can be constructed
print("\nBM25Index:")
try:
    bm = BM25Index()
    print(f"  PASS  constructed OK")
except Exception as e:
    print(f"  FAIL  {e}")
    all_ok = False

# Verify CacheRepository
print("\nCacheRepository:")
try:
    import tempfile, os
    db_path = os.path.join(tempfile.mkdtemp(), "test.db")
    repo = CacheRepository(db_path)
    print(f"  PASS  constructed OK at {db_path}")
except Exception as e:
    print(f"  FAIL  {e}")
    all_ok = False

# Verify SearXNGClient can be constructed
print("\nSearXNGClient:")
try:
    client = SearXNGClient(base_url="http://localhost:8888")
    print(f"  PASS  constructed OK")
except Exception as e:
    print(f"  FAIL  {e}")
    all_ok = False

if all_ok:
    print("\n=== ALL INTEGRATION CHECKS PASSED ===")
else:
    print("\n=== SOME CHECKS FAILED ===")
    sys.exit(1)
