-- Rodar uma vez no Supabase, antes de publicar.py, para receber o prazo de cada modelo.
-- As colunas novas são ignoradas pela versão anterior do painel.
alter table radar_oficina.saida_garantia
    add column if not exists anos_garantia text,
    add column if not exists anos_ausentes text;
