#!/usr/bin/env python3
"""Build the game: core.html + the parts (talents.css/.js and the other packs) -> index.html and the website copy cf/public/.
#791: the sources hold the kid-name tokens (kidname.py); this build fills them. KID_NAME unset -> the dummy name (the committed
copies, tests, previews); the deploy and pregen jobs set the secret (and KID_NAME_REQUIRED=1: no secret -> the build stops).
Edit core.html, never index.html: index.html is a build output (a hand edit there is caught below and never silently lost)."""
import hashlib,json,os,pathlib,subprocess,sys
import kidname
d=pathlib.Path(__file__).parent
try: FORMS,KIND=kidname.forms()
except RuntimeError as e: sys.exit('build stopped: '+str(e))
idx=(d/'core.html').read_text(encoding='utf-8')
css=(d/'talents.css').read_text(encoding='utf-8')
js=(d/'talents.js').read_text(encoding='utf-8')


def require_token(source, token):
    if token not in source:
        sys.exit(f'build stopped: missing replace token {token}')
    return source.index(token)


def replace_token(source, token, value):
    require_token(source, token)
    return source.replace(token, value)


def read_required(name):
    path = d / name
    if not path.is_file():
        sys.exit(f'build stopped: missing {name}')
    return path.read_text(encoding='utf-8')


# The panel token is required in both scripts that use the catalog.
require_token(js,'/*PA_PANEL*/{}')
for extra in ['arcade','runner','jump','invent','trip','airhockey','pinball','chase','reading','health','story','friend','trio','ship','garden','bag','moments','build','lessoncard','know','gaps','read-bank2','music2','chess','checkers','backgammon','four','explore2','english2','think-bank','think','learn','shop','bridge','pizza','place','arrays','fractions','help','topic','goals','daylog','pday','again','shots','wire','trials']:
    style, script = d / (extra + '.css'), d / (extra + '.js')
    if not style.is_file() and not script.is_file():
        sys.exit(f'build stopped: missing pack {extra} (expected {extra}.js or {extra}.css)')
    if style.is_file(): css += '\n' + style.read_text(encoding='utf-8')
    if script.is_file():
        pack_js = script.read_text(encoding='utf-8')
        if extra == 'health':
            require_token(pack_js,'/*PA_PANEL*/{}')
        js += '\n' + pack_js
# #1082 the trial registry (oren2/trials.json: id, start, days only) goes into trials.js at its token
trials=json.loads(read_required('trials.json'))['trials']
trials=[{k:t[k] for k in ('id','start','days')} for t in trials]
# #2397 the parent panel's log labels come from the one typed catalog (parent_actions.json)
import pa_catalog
js=replace_token(js,'/*PA_LABELS*/{}',json.dumps(pa_catalog.panel_labels(),ensure_ascii=False,separators=(',',':')))
_pab=json.dumps({k:e.get('buttons',{}) for k,e in pa_catalog.DATA['panel_actions'].items()},ensure_ascii=False,separators=(',',':'))
js=replace_token(js,'/*PA_PANEL*/{}',_pab)
js=replace_token(js,'/*TRIALS*/[]',json.dumps(trials,separators=(',',':')))
# #5760 the client spelling rules read their words from the one list
_vw=json.loads(read_required('voice-words.json'))
for _tok,_key in (('/*VOICE_SPELL*/{}','spell'),('/*VOICE_CMD*/{}','cmd')):
    idx=replace_token(idx,_tok,json.dumps(_vw[_key],ensure_ascii=False,separators=(',',':')))
assert '</script' not in js and '</style' not in css
# #5765 numbers.js goes into the core before its first use (nw, fullSpell)
nb=read_required('numbers.js')
i0,i1=require_token(idx,'/*NUMBERS*/'),require_token(idx,'/*/NUMBERS*/')
idx=idx[:i0]+'/*NUMBERS*/'+chr(10)+nb+idx[i1:]
# gaps-math goes into the core before WORLDS (it needs the core's own helpers)
if (d/'gaps-math.js').exists():
    gm=(d/'gaps-math.js').read_text(encoding='utf-8')
    i0,i1=require_token(idx,'/*GAPSMATH*/'),require_token(idx,'/*/GAPSMATH*/')
    idx=idx[:i0]+'/*GAPSMATH*/'+chr(10)+gm+chr(10)+idx[i1:]
a,b='<!--TALENTS-->','<!--/TALENTS-->'
i,j=require_token(idx,a),require_token(idx,b)
idx=idx[:i+len(a)]+'\n<style>\n'+css+'</style>\n<script>\n'+js+'\n</script>\n'+idx[j:]
# #1456 build id: 7 hex of the page source BEFORE the kid-name fill (a preview and the live site of the same sources get the same id).
# Filled only in a deploy build: the real name, or BUILD_ID=1 (cf/tools/deploy.sh, also for PR previews). The committed dummy copies
# keep @@BUILD@@ (the page then shows no id and logs ver 'dev'), else every merge of main into a lane conflicts on that line (#1447).
idx=idx.replace(chr(13),'')
if KIND=='real' or os.environ.get('BUILD_ID')=='1': idx=replace_token(idx,'@@BUILD@@',hashlib.sha256(idx.encode('utf-8')).hexdigest()[:7])
idx=kidname.fill(idx,FORMS)

# #791 guard: index.html is an output. Unchanged since the last build (stamp) or since the commit = fine; else it was edited by hand.
STAMP=d/'.build-stamp'
out=d/'index.html'
if out.exists() and '--force' not in sys.argv:
    have=out.read_bytes(); h=hashlib.sha256(have).hexdigest()
    try: last=STAMP.read_text().split()[0]
    except (OSError,IndexError): last=''
    def committed(ref):
        try: return subprocess.run(['git','show',ref+':./index.html'],cwd=d,capture_output=True,timeout=30).stdout
        except (OSError,subprocess.SubprocessError): return None
    head=committed('HEAD')
    # #1447: in a merge, main's built copy (MERGE_HEAD) is a legit copy too (git checkout --theirs leaves it)
    merge=committed('MERGE_HEAD')   # no merge in progress: git fails, empty output, never equal to a built copy
    if head is not None and h!=last and have!=head and have!=merge and have!=idx.encode('utf-8'):
        sys.exit('build stopped: oren2/index.html was edited by hand (it is a build output since #791). Move the change into '
                 'core.html (or a part .js), take the committed copy back (from the repo root: git checkout HEAD -- oren2/index.html oren2/cf/public/index.html; '
                 'works in a merge too), then build again. --force overwrites it.')
out.write_bytes(idx.encode('utf-8'))
STAMP.write_text(hashlib.sha256(idx.encode('utf-8')).hexdigest()+' '+KIND+'\n')
print('injected',len(css),len(js),'name:',KIND)

# standalone website copy for Cloudflare Pages (cf/public)
head=('<!doctype html><html lang="he" dir="rtl" translate="no"><head><meta charset="utf-8"><meta name="google" content="notranslate"><meta name="robots" content="noindex,nofollow">'
 '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
 '<title>הַמַּסָּע שֶׁל {{KID_NAME_NIKUD}}</title><meta name="theme-color" content="#6aa84f">'
 '<link rel="manifest" href="/manifest.webmanifest"><link rel="icon" href="/icon-192.png">'
 '<script>window.__site=1</script>'
 '<link rel="apple-touch-icon" href="/icon-192.png"><meta name="apple-mobile-web-app-capable" content="yes">'
 '</head><body>')
pub=d/'cf'/'public'
if pub.is_dir():
    (pub/'index.html').write_bytes(kidname.fill(head+idx+'</body></html>',FORMS).replace(chr(13),'').encode('utf-8'))
    man=(d/'cf'/'manifest.webmanifest').read_text(encoding='utf-8')
    (pub/'manifest.webmanifest').write_bytes(kidname.fill(man,FORMS).replace(chr(13),'').encode('utf-8'))
    print('website copy written')
