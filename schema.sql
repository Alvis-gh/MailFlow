create table if not exists accounts(
 id serial primary key, owner text not null, email text unique not null, kind text not null, secret text not null,
 checked float8 default 0, status text default '等待同步', created float8 default extract(epoch from now()), cursorval text default '');
create table if not exists sessions(sid text primary key, owner text, expires float8, flow text);
create table if not exists rules(id serial primary key, aid int references accounts on delete cascade, data jsonb, changed float8);
create table if not exists messages(id bigserial primary key, aid int references accounts on delete cascade, remoteid text, sender text, subject text, received float8, unique(aid,remoteid));
create table if not exists events(id bigserial primary key, aid int references accounts on delete cascade, mid text, sender text, name text, result text, ts float8, reserved boolean, unique(aid,mid));
create index if not exists event_window on events(aid,ts);
create index if not exists recent on messages(aid,received);
create table if not exists attempts(email text,ts float8);
alter table rules add column if not exists file_blob text;
