CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;

CREATE TABLE IF NOT EXISTS resolveai.knowledge_chunks (
    chunk_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    question TEXT NOT NULL,
    content TEXT NOT NULL,
    embedding public.vector(384) NOT NULL
);
