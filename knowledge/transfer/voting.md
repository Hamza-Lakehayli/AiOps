# Vote recording journey

The service names below identify observed interfaces. The objectives are laboratory assumptions, not upstream guarantees.

## Service vote v1
Vote calls redis.
Vote produces to votes.
Request timeout: 450 ms.
Error rate must not exceed 2%.
Check: Compare submission latency with messaging round trips.

## Service redis v7.4
Request timeout: 350 ms.
Check: Compare a direct messaging round trip with the time taken to accept a ballot.

## Queue votes v1

## Worker worker v1
Worker consumes from votes.
Worker writes to ballots.
Queue depth: 12 jobs.
Oldest age: 2 seconds.
Check: Inspect pending messages, worker progress and write contention separately.

## Database ballots v17

## Service db v17
Db reads from ballots.
Request timeout: 350 ms.
Check: Compare the count query with pending writes and database lock waits.

## Service result v1
Result reads from ballots.
Request timeout: 450 ms.
Check: Serving the HTML page does not demonstrate current vote totals.

## Service cache v7.4
Cache reads from ballots.
Request timeout: 350 ms.
Check: Compare cache hits and misses. This auxiliary read-through path is a laboratory extension.
