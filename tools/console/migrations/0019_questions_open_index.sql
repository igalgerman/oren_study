-- #3854: the open questions list (answered_at IS NULL ORDER BY asked_at DESC) reads this index in order: no temp sort. (The answered list since a time is a range on answered_at: its small sort stays.)
CREATE INDEX IF NOT EXISTS idx_questions_answered_asked ON questions(answered_at,asked_at);
