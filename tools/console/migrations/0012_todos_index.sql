-- #2721: the todos polls ORDER BY created_at DESC LIMIT 400 read every row (a full scan + sort per poll); this index lets them stop at the limit.
CREATE INDEX IF NOT EXISTS idx_todos_created ON todos(created_at);
