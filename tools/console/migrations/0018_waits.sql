-- #4992 (#3954) the to-do steps that wait on other work, pushed whole by owner_todo.waits_pass (POST /api/console/waits); the chat card and the console's to-do list leave them out
CREATE TABLE IF NOT EXISTS con_waits(repo TEXT NOT NULL, key TEXT NOT NULL, on_what TEXT, until_when TEXT, PRIMARY KEY(repo,key));
