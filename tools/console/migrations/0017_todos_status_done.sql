-- #4544: the todos status=open read (ORDER BY created_at DESC LIMIT) uses this index: fewer D1 rows_read, no temp sort (questions(answered_at) is idx_questions_answered, 0015).
CREATE INDEX IF NOT EXISTS idx_todos_status_created ON todos(status,created_at);
