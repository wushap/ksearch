---
id: concept-agent-memory
type: concept
title: Agent Memory
aliases:
  - Durable Agent Context
tags:
  - llm-wiki
  - memory
status: active
last_compiled: 2026-05-26T12:15:00Z
sources:
  - sha256:1111111111111111111111111111111111111111111111111111111111111111
  - sha256:2222222222222222222222222222222222222222222222222222222222222222
confidence_score: 0.84
contradictions: []
metadata:
  raw_paths:
    - raw/snapshots/example-api-v2-deprecation.md
---
# Agent Memory

## Summary

Agent Memory is durable local context that lets an agent restore relevant state across sessions while keeping Markdown wiki pages as the inspectable source of truth.

## Key Claims

- Agent memory stores durable context for later local retrieval. [source: sha256:1111111111111111111111111111111111111111111111111111111111111111]
- Example API v2 adds durable context fields that support restoring agent memory across local sessions. [source: sha256:2222222222222222222222222222222222222222222222222222222222222222]

## Evidence

- The raw snapshot says Example API v2 adds durable context fields for restoring agent memory across local sessions. [source: sha256:2222222222222222222222222222222222222222222222222222222222222222]
- Runtime queries should prefer local wiki evidence before web expansion when the wiki has enough confidence. [source: sha256:1111111111111111111111111111111111111111111111111111111111111111]

## Related Concepts

- [[Example API]] provides the entity context for the API version that exposes durable context fields.

## Contradictions

- None currently recorded on this concept page.

## Open Questions

- Which context fields should be mandatory for all future API-backed agent memory stores?

## Source Notes

- This page is a hand-curated compiled example for the offline sandbox.
