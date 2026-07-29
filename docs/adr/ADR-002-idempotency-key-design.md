# ADR-002: Idempotency Key Design for Graph API Webhook Events

**Date:** 2026
**Status:** Adapted for current build — see note below

> **Adaptation note (2026-07-28):** This ADR was written for Microsoft
> Graph webhook events (Phase 2, PIM activation), which is deferred to
> Phase 7 per ADR-006. The current build (Phase 4, Okta + AWS + GCP
> reconciliation) has no webhook — it's a scheduled poll, not an event
> push — so the specific key (`clientState + resource object ID`) doesn't
> apply as written. The underlying idempotency *pattern*
> (`INSERT OR REPLACE` on a composite key, single SQL statement, no
> separate existence check) carries over directly. For the current build,
> the key becomes **`run_timestamp + finding_id`** instead. This document
> is preserved unchanged below for Phase 7, when the original Graph webhook
> context becomes relevant again.

## Context

Microsoft Graph change notification subscriptions deliver PIM activation
events to the Flask webhook listener. Graph guarantees at-least-once delivery
— the same notification may be POSTed multiple times on retry. Without an
idempotency mechanism, the SQLite ledger accumulates duplicate rows for the
same PIM activation event, corrupting audit evidence and producing false
alert counts.

The idempotency key must be stable across retries (same value on every
delivery attempt for the same event) and unique across distinct events.

## Decision

**Composite key: `clientState + resource object ID`**

- `clientState` is a secret string set at subscription creation time and
  echoed back in every notification — provides subscription-level namespace
- `resource object ID` is the Graph object ID of the role assignment request
  — unique per activation event

Implemented as SQLite `PRIMARY KEY` on the `event_id` column with
`INSERT OR REPLACE` semantics — duplicate delivery silently overwrites
the existing row with identical data, producing no observable effect.

## Consequences

**Positive:**
- Graph retries are handled without any additional logic or state tracking
- `INSERT OR REPLACE` is a single SQL statement — no separate existence check
- Idempotency key is verifiable in the raw payload for debugging

**Negative:**
- If the resource object ID is reused by Graph for a different event (not
  observed in practice), a collision would silently overwrite a legitimate row
- `clientState` must be kept consistent — changing it without updating the key
  construction logic would break idempotency across subscription renewals
