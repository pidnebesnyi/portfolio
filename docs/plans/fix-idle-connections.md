# Plan: the app keeps idle connections longer than its clients do

Branch: `fix/idle-connections` · Request: the engineer (bug hunt of 2026-12-24)

## Goal

A client never sends a request on a connection the app is closing: uvicorn and httpx both dropped
idle connections after 5 s, so a test now and then failed with "Server disconnected".

## Stages

1. `--timeout-keep-alive 30` in `app/Dockerfile` and in the README's run without Docker.
2. Check: a probe that reuses connections after about 5 s, before and after; then the full suite.

## Out of scope

- Retries in the client. A permanent test: it would have to wait 5 s and fails only now and then.
