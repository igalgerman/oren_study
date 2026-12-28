-- #6386 the one-time code purge (DELETE FROM con_otc WHERE exp<?) read the whole table on every card refresh
CREATE INDEX IF NOT EXISTS idx_con_otc_exp ON con_otc(exp);
