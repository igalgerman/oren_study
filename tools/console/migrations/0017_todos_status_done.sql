-- #4544: the bounded todos reads (WHERE status=open OR done_at>?) use this index so D1 rows_read drops (questions(answered_at) is idx_questions_answered, 0015).
CREATE INDEX IF NOT EXISTS idx_todos_status_done ON todos(status,done_at);
