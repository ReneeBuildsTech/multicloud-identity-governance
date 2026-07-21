# ADR-002: Idempotency Key Design for Graph API Webhook Events

**Date:** 2026
**Status:** Accepted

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
