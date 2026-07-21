---
id: entity-example-api
type: entity
title: Example API
aliases:
  - Example API v2
tags:
  - api
  - migration
status: active
last_compiled: 2026-05-26T12:20:00Z
sources:
  - sha256:2222222222222222222222222222222222222222222222222222222222222222
confidence_score: 0.78
contradictions:
  - date: 2026-05-26
    source: sha256:2222222222222222222222222222222222222222222222222222222222222222
    description: v2 deprecation notice conflicts with the older recommendation to use v1 for all clients.
    status: unresolved
metadata:
  raw_paths:
    - raw/snapshots/example-api-v2-deprecation.md
---
# Example API

## Summary

Example API is the sample integration surface used by this sandbox to demonstrate sourced entity pages, wiki links, and unresolved contradiction handling.

## Timeline

- 2026-05-26: Example API v1 is deprecated for new integrations; new clients should use Example API v2. [source: sha256:2222222222222222222222222222222222222222222222222222222222222222]

## Relationships

- [[Agent Memory]] uses Example API v2 durable context fields as evidence for restored local context.

## Evidence

- The raw snapshot states that existing clients can continue using v1 during migration, while new clients should use Example API v2. [source: sha256:2222222222222222222222222222222222222222222222222222222222222222]
- The same snapshot says Example API v2 adds durable context fields for agent memory. [source: sha256:2222222222222222222222222222222222222222222222222222222222222222]

## Contradictions

- Status: unresolved. The v2 deprecation notice conflicts with the older note that v1 remained the recommended endpoint for all clients. [source: sha256:2222222222222222222222222222222222222222222222222222222222222222]

## Open Questions

- What date ends the migration window for existing v1 clients?

## Source Notes

- The sandbox keeps this contradiction unresolved so agents and CI can demonstrate warning-level guardrails.
