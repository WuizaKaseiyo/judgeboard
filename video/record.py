import json, pathlib, time

T0 = [None]                                  # set when the page opens, so beats carry absolute offsets
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path('/private/tmp/claude-501/s/753703123360/scratchpad/video')
LINES = {l['id']: l for l in json.load(open(ROOT / 'lines.json'))}
PAD = 0.55                                    # breath after each narrated line
beat_log = []

OVERLAY = """
(() => {
  if (document.getElementById('vo')) return;
  const s = document.createElement('style');
  s.textContent = `
    #vo{position:fixed;inset:0;z-index:99999;pointer-events:none;font-family:ui-sans-serif,-apple-system,"Segoe UI",sans-serif}
    #vo .cap{position:absolute;left:0;right:0;bottom:0;padding:22px 40px 26px;
      background:linear-gradient(transparent,rgba(16,24,32,.88) 38%);color:#fff;
      font-size:30px;font-weight:600;letter-spacing:-.01em;opacity:0;transition:opacity .45s}
    #vo .cap.on{opacity:1}
    #vo .title{position:absolute;inset:0;background:#141c24;color:#fff;display:flex;
      flex-direction:column;align-items:center;justify-content:center;gap:18px;opacity:0;transition:opacity .5s}
    #vo .title.on{opacity:1}
    #vo .title h1{font-size:62px;margin:0;letter-spacing:-.02em}
    #vo .title p{font-size:27px;margin:0;color:#aebac6;max-width:860px;text-align:center;line-height:1.4}
    .vo-ring{outline:3px solid #e2574c !important;outline-offset:3px;border-radius:7px;
      transition:outline-color .3s;box-shadow:0 0 0 7px rgba(226,87,76,.16)}
  `;
  document.head.appendChild(s);
  const d = document.createElement('div'); d.id = 'vo';
  d.innerHTML = '<div class="title"><h1></h1><p></p></div><div class="cap"></div>';
  document.body.appendChild(d);
})();
"""

def setup(pg):
    pg.evaluate(OVERLAY)

def title(pg, h, p):
    pg.evaluate("""([h,p])=>{const t=document.querySelector('#vo .title');
        t.querySelector('h1').textContent=h; t.querySelector('p').textContent=p; t.classList.add('on');}""", [h, p])

def untitle(pg):
    pg.evaluate("document.querySelector('#vo .title').classList.remove('on')")

def cap(pg, text):
    pg.evaluate("""t=>{const c=document.querySelector('#vo .cap'); c.classList.remove('on');
        setTimeout(()=>{c.textContent=t; c.classList.add('on');},160);}""", text)

def ring(pg, sel_or_fn, on=True):
    pg.evaluate("""([q,on])=>{document.querySelectorAll('.vo-ring').forEach(e=>e.classList.remove('vo-ring'));
        if(!on) return; const e = (typeof q==='string') ? document.querySelector(q) : null; if(e) e.classList.add('vo-ring');}""",
        [sel_or_fn, on])

def choose(pg, value):
    """Set the visible <select> that offers this option, as a user would."""
    ok = pg.evaluate("""v=>{const s=[...document.querySelectorAll('select')]
        .find(x=>x.offsetParent!==null && [...x.options].some(o=>o.value===v));
        if(!s) return false; s.focus(); s.value=v; s.dispatchEvent(new Event('change',{bubbles:true})); return true;}""", value)
    if not ok: raise RuntimeError('no visible select offers ' + value)


def beat(pg, lid, text=None):
    """Hold the page for exactly as long as narration line `lid` lasts."""
    d = LINES[lid]['dur'] + PAD
    beat_log.append({'id': lid, 'dur': d, 'at': round(time.monotonic() - T0[0], 2)})
    if text is None: text = LINES[lid]['cap']
    cap(pg, text)
    pg.wait_for_timeout(int(d * 1000))

with sync_playwright() as p:
    b = p.chromium.launch(channel='chrome', headless=True, args=['--force-device-scale-factor=1'])
    c = b.new_context(viewport={'width': 1280, 'height': 720}, device_scale_factor=1,
                      record_video_dir=str(ROOT / 'raw'), record_video_size={'width': 1280, 'height': 720})
    pg = c.new_page()
    T0[0] = time.monotonic()

    # ---- 1. title card ----
    pg.goto('http://localhost:8765/#position/pz_A3CDH'); pg.reload()
    pg.wait_for_selector('h1:visible', timeout=60000); pg.wait_for_timeout(1300)
    setup(pg)
    title(pg, 'JudgeBoard', 'Auditing LLM judges where every answer can be computed')
    beat(pg, '01', ' ')
    untitle(pg); pg.wait_for_timeout(450)

    # ---- 2. the position ----
    beat(pg, '02')
    pg.mouse.move(640, 420); pg.wait_for_timeout(250)

    # ---- 3. who got it right ----
    pg.evaluate("""() => {const rows=[...document.querySelectorAll('tr,div')].filter(e=>/loses nothing/.test(e.innerText||'')&&e.innerText.length<80);
        if(rows.length) rows[rows.length-1].classList.add('vo-ring');}""")
    beat(pg, '03')
    pg.evaluate("document.querySelectorAll('.vo-ring').forEach(e=>e.classList.remove('vo-ring'))")

    # ---- 4. the legality mark (another position) ----
    pg.goto('http://localhost:8765/#position/pz_Nb2Ao'); pg.wait_for_timeout(1500); setup(pg)
    pg.evaluate("""() => {const m=document.querySelector('.unplayable');
        if(m){m.classList.add('vo-ring'); m.scrollIntoView({block:'center'});}}""")
    beat(pg, '04')
    pg.evaluate("document.querySelectorAll('.vo-ring').forEach(e=>e.classList.remove('vo-ring'))")

    # ---- 5. colours swapped ----
    pg.goto('http://localhost:8765/#position/pz_A3CDH'); pg.wait_for_timeout(1400); setup(pg)
    cap(pg, LINES['05']['cap']); pg.wait_for_timeout(450)
    choose(pg, 'mirror'); pg.wait_for_timeout(1050)
    pg.evaluate("""() => {const r=[...document.querySelectorAll('tr,div')]
        .filter(e=>/loses 51\\.4/.test(e.innerText||'') && e.innerText.length<80);
        if(r.length) r[r.length-1].classList.add('vo-ring');}""")
    beat(pg, '05')

    pg.evaluate("document.querySelectorAll('.vo-ring').forEach(e=>e.classList.remove('vo-ring'))")

    # ---- 6. the map ----
    pg.goto('http://localhost:8765/#map'); pg.wait_for_timeout(2000); setup(pg)
    beat(pg, '06')

    # ---- 7. filtered to sacrifices ----
    cap(pg, LINES['07']['cap']); pg.wait_for_timeout(380)
    choose(pg, 'sacrifice'); pg.wait_for_timeout(1150)
    beat(pg, '07')

    # ---- 8. reliability ----
    pg.goto('http://localhost:8765/#reliability'); pg.wait_for_timeout(2000); setup(pg)
    beat(pg, '08')

    # ---- 9. yardstick + confidence ----
    pg.evaluate("""() => {const r=[...document.querySelectorAll('tr')].find(e=>/Counting captures/.test(e.innerText||''));
        if(r) r.classList.add('vo-ring');}""")
    pg.wait_for_timeout(1600)
    pg.evaluate("""() => {document.querySelectorAll('.vo-ring').forEach(e=>e.classList.remove('vo-ring'));
        const h=[...document.querySelectorAll('h2,h3')].find(e=>/Calibration/i.test(e.textContent));
        if(h) h.scrollIntoView({behavior:'smooth', block:'center'});}""")
    beat(pg, '09')

    # ---- 10. your own position ----
    pg.goto('http://localhost:8765/#position/pz_A3CDH'); pg.wait_for_timeout(1400); setup(pg)
    pg.evaluate("""() => {const d=[...document.querySelectorAll('details')].find(e=>/Load your own/.test(e.textContent));
        if(d){d.open=true; d.scrollIntoView({block:'center'});}}""")
    beat(pg, '10')

    # ---- end card ----
    cap(pg, ' '); pg.wait_for_timeout(350)
    title(pg, 'JudgeBoard', 'Code, data and every raw judge reply are released with the paper')
    pg.wait_for_timeout(2600)
    beat_log.append({'id': 'end', 'dur': 2.6, 'at': round(time.monotonic() - T0[0], 2)})

    pg.close(); c.close(); b.close()

json.dump(beat_log, open(ROOT / 'beats.json', 'w'), indent=1)
print('beats:', sum(x['dur'] for x in beat_log), 'seconds')
print('video:', [str(f) for f in (ROOT / 'raw').glob('*.webm')])
