"""The local operator inbox is both durable notification delivery and its receipt."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS inbox(
    seq INTEGER PRIMARY KEY, scope TEXT NOT NULL, incident TEXT NOT NULL,
    transition TEXT NOT NULL, revision INTEGER NOT NULL, published REAL NOT NULL,
    UNIQUE(scope,incident,transition,revision)
);
"""


def route(db, incident, transition, published):
    if transition == "reminder" and (incident["state"] != "open"
                                     or published-incident["last_page"] < 900):
        return False
    return db.execute("""INSERT OR IGNORE INTO inbox(scope,incident,transition,revision,published)
        VALUES(:scope,:id,:transition,:revision,:published)""",
                      {**incident, "transition":transition, "published":published}).rowcount == 1
