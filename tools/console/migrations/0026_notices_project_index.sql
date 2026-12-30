-- #6671 the silent-PC alarm (conPcWatch, every few minutes) read the whole notices table to find its own two rows
CREATE INDEX IF NOT EXISTS idx_notices_project ON notices(project,id);
