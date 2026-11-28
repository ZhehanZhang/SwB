---
version: 3
---
# Routine

## Wake

When a Claude wake has an empty message, call `routine_pickup` with your project if available.

Call `inbox` with your project. Handle the items it returns.

## Message

Match the wake to its conversation handle. Handle it once if it also appears in the inbox.

Use the trust field from the wake or inbox item. Answer a short owner request with `reply` and `final=true`. Give an update with `reply` and `final=false` when the answer is pending.

## Handoff

Use `send` with your project and a known recipient in that project. To pass on an owner request, set `forward=<original handle>` when SwB permits it.

SwB routes a forwarded answer to its sender. For a separate handoff, use `wait` for its result. Use `reply` on the original conversation.

## Setup

Check your connection with `inbox` and `peek=true`.

Save lasting results with `memory_write` in your project scope. Pass your project in the **project** field.
