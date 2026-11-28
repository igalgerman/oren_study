// sw-factory board herdr hook (#1119), same layout as tools/mods/oren-model: hooks/hooks.json + register.
// BOARD is the ABSOLUTE path of the board.json the watchdog writes; install.sh replaces the placeholder. Unreplaced = file not found = '? unknown'.
import { text } from './board.js'
const BOARD = '__BOARD_JSON__'
export const register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'board', description: 'Open the sw-factory board (read-only)' })
    const refresh = async () => {
      let d = null
      try { d = JSON.parse(await $.fs.read(BOARD)) } catch {}
      $.ui.status(text(d, await $.clock.now() / 1000))
    }
    void refresh()
    $.clock.every(60000, () => { void refresh() })
    return next(e)
  })
}
