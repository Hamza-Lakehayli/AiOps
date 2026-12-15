"""Disposable metadata adapters. No live workspace or configurable connection string."""

from contextlib import closing,contextmanager,ExitStack
import json
from secrets import token_hex
import sqlite3

from ops84.extract import fingerprint
from ops93.history import SCHEMA,RETENTION,append,prune,read


TENANTS = ("alpha","beta")
START = 1700000000


def revisions(count=100):
    for key in TENANTS:
        for i in range(count):
            uid = f"case{i}"
            opened = START+10*i
            for step in range(3):
                at = opened+step
                facts = dict(id=uid,service="routing",version="v3",opened=opened,
                             contradicted=step==1,resolved=at if step==2 else None,
                             trigger=fingerprint([key,i]),fields=dict(db_used=24 if key=="alpha" else 25),
                             authority=False)
                yield key,fingerprint(key),uid,at,facts


def inventory(db):
    return [(key,ref,uid,at,json.loads(body)) for key,ref,uid,at,body in db.execute(
        "SELECT app,contract,uid,available,body FROM history ORDER BY seq")]


def checked(row,owner):
    key,ref,uid,at,facts = row
    if (key!=owner or key not in TENANTS or ref!=fingerprint(key) or facts["id"]!=uid
            or facts["authority"] is not False or facts["opened"]>at):
        raise ValueError("Wrong scope or revision")
    return row


def lookup(db,key,ref,uid,at):
    result = read(db,key,ref,at,START+2000,uid)
    return result["cases"]


@contextmanager
def local(path,rows):
    # Exclusive creation: backup targets are fresh in-memory databases.
    with path.open("xb"):
        pass
    with closing(sqlite3.connect(path)) as source,closing(sqlite3.connect(":memory:")) as restored:
        source.executescript("CREATE TABLE apps(key TEXT PRIMARY KEY);"+SCHEMA)
        with source:
            for row in rows:
                append(source,*checked(row,row[0]))
            source.executemany("INSERT INTO apps VALUES(?)",[(k,) for k in TENANTS])
        with closing(sqlite3.connect(":memory:")) as backup:
            source.backup(backup)
            backup.backup(restored)
        if inventory(restored)!=rows:
            raise ValueError("Local restore mismatch")
        yield source,restored


def local_checks(source,restored,rows):
    foreign = not lookup(restored,"alpha",fingerprint("beta"),"case0",START+2)
    try:
        checked(rows[-1],"alpha")
    except ValueError:
        blocked = True
    else:
        blocked = False
    restored.execute("DELETE FROM apps WHERE key='alpha'")
    deleted = inventory(restored)==[r for r in rows if r[0]=="beta"]
    prune(restored,"beta",START+RETENTION+2000)
    return dict(restored=True,foreign_read_blocked=foreign,foreign_write_blocked=blocked,
                deleted=deleted,expired=not inventory(restored),rollback=inventory(source)==rows)


def pg_read(conn,key,ref,uid,at):
    rows = conn.execute("""SELECT available,body FROM original.history
        WHERE app=%s AND contract=%s AND uid=%s AND available BETWEEN %s AND %s
        ORDER BY available DESC,seq DESC LIMIT 1""",(key,ref,uid,START+2000-RETENTION,at))
    return [dict(json.loads(body),available=t) for t,body in rows]


def pg_insert(conn,row):
    key,ref,uid,at,facts = row
    conn.execute("""INSERT INTO original.history(app,contract,uid,available,body)
                    VALUES(%s,%s,%s,%s,%s)""",(key,ref,uid,at,json.dumps(facts,sort_keys=True,separators=(",",":"))))


@contextmanager
def postgres(password,rows):
    import psycopg
    from psycopg import sql

    with ExitStack() as stack:
        def connect(user,secret):
            return stack.enter_context(psycopg.connect(host="127.0.0.1",port=49332,dbname="storage93",
                user=user,password=secret,connect_timeout=5,autocommit=True,options="-c statement_timeout=5000"))

        admin = connect("postgres",password)
        readers = {}
        for name in TENANTS:
            secret = token_hex(24)
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(name),sql.Literal(secret)))
            readers[name] = connect(name,secret)
        for schema in ("original","restored"):
            # Only these constant schema names are interpolated.
            admin.execute(f"""
                CREATE SCHEMA {schema};
                CREATE TABLE {schema}.history(
                    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    app text NOT NULL,contract text NOT NULL,uid text NOT NULL,
                    available double precision NOT NULL,body text NOT NULL);
                CREATE INDEX ON {schema}.history(app,contract,uid,available,seq);
                ALTER TABLE {schema}.history ENABLE ROW LEVEL SECURITY;
                CREATE POLICY own ON {schema}.history USING (app=current_user)
                    WITH CHECK (app=current_user);
                GRANT USAGE ON SCHEMA {schema} TO alpha,beta;
                GRANT SELECT,INSERT,DELETE ON {schema}.history TO alpha,beta;
            """)
        for key,conn in readers.items():
            with conn.transaction():
                for row in rows:
                    if row[0]==key:
                        pg_insert(conn,checked(row,key))
        yield admin,readers


def pg_checks(admin,readers,rows):
    from psycopg.errors import InsufficientPrivilege

    alpha = readers["alpha"]
    foreign = not pg_read(alpha,"beta",fingerprint("beta"),"case0",START+2)
    try:
        pg_insert(alpha,rows[-1])
    except InsufficientPrivilege:
        blocked = True
    else:
        blocked = False
    columns = "app,contract,uid,available,body"
    def dump(schema):
        return admin.execute(f"SELECT {columns} FROM {schema}.history ORDER BY seq").fetchall()
    backup = dump("original")
    intact = [(k,ref,uid,at,json.loads(body)) for k,ref,uid,at,body in backup]==rows
    with admin.transaction(),admin.cursor() as cursor:
        cursor.executemany(f"INSERT INTO restored.history({columns}) VALUES(%s,%s,%s,%s,%s)",backup)
        restored = intact and dump("restored")==backup
    # Both restricted roles deliberately omit a tenant predicate.
    alpha.execute("DELETE FROM restored.history")
    deleted = dump("restored")==[r for r in backup if r[0]=="beta"]
    readers["beta"].execute("DELETE FROM restored.history WHERE available<%s",(START+2000,))
    return dict(restored=restored,foreign_read_blocked=foreign,foreign_write_blocked=blocked,
                deleted=deleted,expired=not dump("restored"),rollback=intact and dump("original")==backup)
