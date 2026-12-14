# Catalogue de démonstration

## The storefront service runs version v1
It forwards requests to catalog.
The request timeout is 350 milliseconds.

## The catalog API runs version v14.1
The request timeout is 300 milliseconds.
Database lock wait is limited to 150 ms.
Check: Compare HTTP duration against observed PostgreSQL relation waits before attributing a slowdown.

## Service inventory v17
Le délai de requête est fixé à 300 ms.

Catalog reads from products.
Inventory reads from products.

## Database products v17
