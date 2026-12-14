CREATE ROLE reader LOGIN PASSWORD 'isolated_reader' NOINHERIT;
CREATE ROLE visitor NOLOGIN;
GRANT visitor TO reader;
CREATE SCHEMA api;
CREATE TABLE public.items(id integer PRIMARY KEY);
INSERT INTO public.items VALUES(17);
CREATE TABLE public.timing(delay_s double precision NOT NULL CHECK(delay_s BETWEEN 0 AND 0.45));
INSERT INTO public.timing VALUES(0);
CREATE VIEW api.products AS
  SELECT i.id FROM public.items i CROSS JOIN public.timing t
  CROSS JOIN LATERAL pg_sleep(t.delay_s);
GRANT USAGE ON SCHEMA api TO visitor;
GRANT SELECT ON api.products TO visitor;
