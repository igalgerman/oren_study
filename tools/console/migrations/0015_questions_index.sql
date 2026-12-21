-- #3419: the questions lists (open, answered, by asked_at) read every row on each poll (full scan); these indexes let them stop at the limit.
CREATE INDEX IF NOT EXISTS idx_questions_answered ON questions(answered_at);
CREATE INDEX IF NOT EXISTS idx_questions_asked ON questions(asked_at);
