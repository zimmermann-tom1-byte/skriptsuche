-- Bereits angewendet (23.10.2026): Seitenarten (titel/struktur/organisatorisch/inhalt),
-- Regel-Einordnung classify_pages(doc) und Abwertung in search_pages.
-- Vollständige Definitionen: siehe Supabase-Migrationen "page_kind_classification"
-- und "page_kind_v2_and_search_weighting".
alter table public.pages add column if not exists page_kind text not null default 'inhalt';
alter table public.pages add column if not exists page_kind_source text not null default 'regel';
