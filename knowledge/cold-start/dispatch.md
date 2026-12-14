# Parcel dispatch

## Service portal v2

The portal calls routing.
P95 latency must be below 800 ms.
Error rate must not exceed 2%.
Error UPSTREAM_TIMEOUT: The routing request timed out.
Check: Compare request identifiers at the portal and routing service.

## Service routing v3

Routing calls geocoder. Routing writes to routes-db.
P95 latency must be below 0.5 s.
Database pool size: 24.
Connection acquisition timeout: 1200 ms.
CPU usage must not exceed 90%.
Error DB_ACQUIRE_TIMEOUT: No connection was acquired before the deadline.
Check: Compare acquisition waits with the number of occupied connections.

## Service geocoder v1

P95 latency must not exceed 250 ms.
Error LOOKUP_TIMEOUT: Address lookup timed out.
Check: Inspect the duration of address lookups on the affected requests.

## Database routes-db v5

Route storage is independent of the public portal.
