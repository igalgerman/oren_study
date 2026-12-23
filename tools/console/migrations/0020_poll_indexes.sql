-- #4989: the console polls scanned whole tables. merge_cards newest first and the factory read's lookup by key; to-dos done in the last 24 h.
CREATE INDEX IF NOT EXISTS idx_merge_cards_at ON merge_cards(at);
CREATE INDEX IF NOT EXISTS idx_merge_cards_key ON merge_cards(key);
CREATE INDEX IF NOT EXISTS idx_todos_done_at ON todos(done_at);
