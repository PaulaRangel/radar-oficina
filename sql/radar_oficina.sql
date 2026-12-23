-- Cópia da camada ouro no Supabase (SPEC, seção 10).
-- Schema fora da API pública. As senhas dos usuários são definidas à parte.

create schema radar_oficina;
comment on schema radar_oficina is
    'Radar da Oficina: cópia da camada ouro. Emplacamentos: Fenabrave. Estoque: fictício.';

create table radar_oficina.saida_garantia (
    ordem integer not null unique,
    cenario text not null,
    modelo text not null,
    categoria text,
    potencial_2027 bigint,
    potencial_2028 bigint,
    potencial bigint,
    anos_listados text,
    situacao text,
    posicao integer,
    anos_garantia text,
    anos_ausentes text,
    primary key (cenario, modelo)
);

create table radar_oficina.contraste (
    ordem integer not null unique,
    modelo text primary key,
    posicao_novos_2026 integer,
    posicao_oficina integer,
    tipo text
);

create table radar_oficina.preparo_estoque (
    ordem integer not null unique,
    modelo text primary key,
    posicao_oficina integer,
    potencial bigint,
    situacao text,
    kits_estoque bigint,
    part_demanda double precision,
    part_estoque double precision,
    indice double precision,
    sinal text,
    ficticio boolean
);
comment on table radar_oficina.preparo_estoque is
    'Estoque FICTÍCIO, criado para demonstração, comparado com emplacamentos reais.';

create table radar_oficina.fonte (
    ordem integer not null unique,
    ano_ref integer primary key,
    mes_ref integer,
    parcial boolean,
    url text,
    coletado_em text
);

-- Usuário do painel: só lê.
create role radar_oficina_leitura login connection limit 10;
alter role radar_oficina_leitura set default_transaction_read_only = on;
alter role radar_oficina_leitura set statement_timeout = '15s';
grant usage on schema radar_oficina to radar_oficina_leitura;
grant select on all tables in schema radar_oficina to radar_oficina_leitura;

-- Usuário do publicar.py: troca as linhas, sem mudar a estrutura.
create role radar_oficina_carga login connection limit 3;
grant usage on schema radar_oficina to radar_oficina_carga;
grant select, insert, delete on all tables in schema radar_oficina to radar_oficina_carga;
