# Kid tone (#1560)

Everything the kid sees and hears is **positive, growth-minded and specific**.

- **Positive**: no scolding or discouraging words in kid text. A mistake is a step: "כִּמְעַט! בּוֹא נְנַסֶּה שׁוּב", "טָעוּיוֹת עוֹזְרוֹת לַמֹּחַ לִגְדֹּל". A time limit "הִסְתַּיֵּם", never "נִגְמַר".
- **Growth**: praise the effort and the strategy, not only the result ("פָּתַרְתָּ אֶת זֶה לְבַד"), never "you are smart".
- **Specific**: say what he did, in one short line with full nikud.
- **Soft wrong answers**: a quiet two-note sound (`sfx.no`), a pale fading choice, no big red ✗, no harsh buzzer. The friend encourages.
- **Few real praise moments** (`friend.js`, `posFor`): a hard question solved alone, "you improved this week", a retry that works. Each at most once per session, at most one positive line per 60 s in all (shared with the friend's own lines, #553); never blocks him.
- **Banned words**: the `BANNED` list in `oren2/tests/kidtext.test.js` (rule `tone`) fails CI on any nikud kid text that contains one (plain forms, whole words): לא נכון, טעית, נכשלת, אסור, מהר מדי, נגמר הזמן, הזמן של היום נגמר, הפסדת, לא הצלחת, שגיאה, אוי. Parent text (no nikud) is not checked. To add a word: add it to the list.
