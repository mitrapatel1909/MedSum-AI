# Browser tests for the static site. The network is stubbed: no real backend, Supabase or PubMed is called.
# Run:  pip install playwright && playwright install chromium && python3 tests/test_site.py
import json, os, sys, time, threading, http.server, socketserver, functools
from playwright.sync_api import sync_playwright

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
PORT = 8765
OUT = os.environ.get('SHOTS_DIR', '/tmp/medsumai-shots')
os.makedirs(OUT, exist_ok=True)

handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
handler.log_message = lambda *a, **k: None
socketserver.TCPServer.allow_reuse_address = True
httpd = socketserver.TCPServer(('127.0.0.1', PORT), handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()

CORS = {'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': '*'}
calls = []          # (kind, payload)
ACCOUNT = {'id': 'u1', 'email': 'ada@example.com'}
state = {'webhook_mode': 'ok', 'webhook_delay': 0, 'password_reply': (200, ACCOUNT)}
results = []


def check(name, cond, extra=''):
    results.append((name, bool(cond), extra))
    print(('PASS ' if cond else 'FAIL ') + name + (f'  [{extra}]' if extra and not cond else ''))


def route(r):
    req = r.request
    url = req.url
    if url.startswith(f'http://127.0.0.1:{PORT}'):
        return r.continue_()
    if req.method == 'OPTIONS':
        return r.fulfill(status=204, headers=CORS)
    if '/rest/v1/rpc/' in url:
        fn = url.split('/rpc/')[1].split('?')[0]
        body = req.post_data or '{}'
        calls.append(('rpc:' + fn, json.loads(body)))
        payload = {'get_search_count': '51', 'record_search': '52', 'subscribe': ''}.get(fn, 'null')
        return r.fulfill(status=200 if payload else 204, headers={**CORS, 'content-type': 'application/json'}, body=payload)
    if '/auth/v1/user' in url:
        calls.append(('account:' + req.method, {'token': req.headers.get('authorization'), 'body': json.loads(req.post_data or 'null')}))
        status, reply = state['password_reply'] if req.method == 'PUT' else (200, ACCOUNT)
        return r.fulfill(status=status, headers={**CORS, 'content-type': 'application/json'}, body=json.dumps(reply))
    if '/auth/v1/recover' in url:
        calls.append(('new-link', json.loads(req.post_data or '{}').get('email')))
        return r.fulfill(status=200, headers={**CORS, 'content-type': 'application/json'}, body='{}')
    if 'api.medsumai.com/summarize' in url:
        calls.append(('webhook:search', json.loads(req.post_data or '{}')))
        if state['webhook_delay']:
            time.sleep(state['webhook_delay'])
        if state['webhook_mode'] == 'fail':
            return r.fulfill(status=500, headers=CORS, body='boom')
        if state['webhook_mode'] == 'limit':
            return r.fulfill(status=429, headers={**CORS, 'content-type': 'application/json'}, body=json.dumps({'error': 'Too many requests. Please wait a bit and try again.'}))
        if state['webhook_mode'] == 'daily':
            return r.fulfill(status=429, headers={**CORS, 'content-type': 'application/json'}, body=json.dumps({'error': 'MedSumAI has reached its free daily limit. Please come back tomorrow.'}))
        if state['webhook_mode'] == 'stream':
            lines = [{'event': 'stage', 'stage': 'search'}, {'event': 'stage', 'stage': 'abstracts', 'count': 3}, {'event': 'stage', 'stage': 'write'}, {'event': 'done', 'markdown': '## In plain English\n\nStreamed summary text.'}]
            return r.fulfill(status=200, headers={**CORS, 'content-type': 'application/x-ndjson'}, body='\n'.join(json.dumps(l) for l in lines) + '\n')
        if state['webhook_mode'] == 'streamerr':
            lines = [{'event': 'stage', 'stage': 'search'}, {'event': 'error', 'error': 'PubMed is not responding right now. Please try again shortly.'}]
            return r.fulfill(status=200, headers={**CORS, 'content-type': 'application/x-ndjson'}, body='\n'.join(json.dumps(l) for l in lines) + '\n')
        if state['webhook_mode'] == 'dashboard':
            md = ('## In plain English\n\nA short overview. [PMID 11111111](https://pubmed.ncbi.nlm.nih.gov/11111111/)\n\n'
                  '## Key findings\n\n- First finding.\n- Second finding.\n\n'
                  '## How strong is the evidence?\n\nMixed.\n\n'
                  '## Limitations and caveats\n\n- Short trials.\n\n'
                  '## Sources\nBased on 3 PubMed abstracts: 1 meta-analysis, 1 randomized controlled trial, 1 review. Abstracts only, not full papers. Includes pooled evidence (a meta-analysis or systematic review).\n\n'
                  '1. Title one *Journal A, 2023* · Meta-analysis · [PubMed](https://pubmed.ncbi.nlm.nih.gov/11111111/)\n'
                  '2. Title <img src=x onerror=alert(1)> two *Journal B, 2021* · Randomized controlled trial · [PubMed](https://pubmed.ncbi.nlm.nih.gov/22222222/)\n'
                  '3. Hostile link *Journal C, 2020* · Review · [PubMed](javascript:alert(1))')
            return r.fulfill(status=200, headers={**CORS, 'content-type': 'text/plain'}, body=md)
        if state['webhook_mode'] == 'paper':
            return r.fulfill(status=200, headers={**CORS, 'content-type': 'text/plain'}, body='## In plain English\n\nOne paper.\n\n## Sources\n1. Peanut trial. *NEJM, 2015* · Randomized controlled trial · [PubMed](https://pubmed.ncbi.nlm.nih.gov/25705822/)')
        if state['webhook_mode'] == 'empty':
            return r.fulfill(status=200, headers={**CORS, 'content-type': 'text/plain'}, body='## No studies found\nI could not find PubMed abstracts for **zzz**. Try a more specific medical term.')
        if state['webhook_mode'] == 'long':
            return r.fulfill(status=200, headers={**CORS, 'content-type': 'text/plain'}, body='## In plain English\n\n' + 'Vitamin D may modestly reduce depressive symptoms. ' * 8)
        return r.fulfill(status=200, headers={**CORS, 'content-type': 'text/plain'}, body='## Summary\n\nTest summary text.')
    if 'api.medsumai.com/flashcards' in url:
        calls.append(('webhook:cards', json.loads(req.post_data or '{}')))
        if state['webhook_mode'] == 'cardsfail':
            return r.fulfill(status=502, headers={**CORS, 'content-type': 'application/json'}, body=json.dumps({'error': 'The summarizer is temporarily unavailable. Please try again in a few minutes.'}))
        return r.fulfill(status=200, headers={**CORS, 'content-type': 'application/json'}, body=json.dumps({'cards': [{'front': 'What is a meta-analysis?', 'back': 'It pools\tresults\nfrom trials.'}, {'front': 'Q2 <b>x</b>? ' + 'How strong is the evidence supporting pharmacological maintenance and adjunctive psychotherapy in adults? ' * 2, 'back': 'Stronger evidence comes from systematic reviews and network meta-analyses of randomized trials, but heterogeneity and short follow-up limit confidence. ' * 2}]}))
    if 'api.medsumai.com/chat' in url:
        calls.append(('webhook:chat', json.loads(req.post_data or '{}')))
        return r.fulfill(status=200, headers={**CORS, 'content-type': 'text/plain'}, body='Follow-up answer.')
    if 'railway.app' in url or '/webhook/' in url:
        calls.append(('LEGACY_BACKEND', url))
        return r.fulfill(status=500, headers=CORS, body='legacy backend must not be called')
    if 'drive.google.com' in url:
        calls.append(('drive', url))
        return r.fulfill(status=200, body='ok', headers={'content-type': 'text/html'})
    # fonts / CDN scripts / analytics: not needed offline
    ctype = 'application/javascript' if url.split('?')[0].endswith('.js') else 'text/plain'
    return r.fulfill(status=200, body='', headers={**CORS, 'content-type': ctype})


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('CHROME_PATH') or None, headless=True, args=['--no-sandbox'])
    ctx = browser.new_context(viewport={'width': 1280, 'height': 900})
    ctx.route('**/*', route)
    page = ctx.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
    page.on('console', lambda m: errors.append('console.error: ' + m.text) if m.type == 'error' and 'Failed to load resource' not in m.text else None)

    page.goto(f'http://127.0.0.1:{PORT}/index.html')
    page.wait_for_timeout(800)
    check('1 page loads without JS errors', not errors, '; '.join(errors)[:300])
    check('1 invented stat gone', 'Researchers Helped' not in page.content())
    check('1 no counter sentence anywhere while count < 1000, so no number looks missing', page.locator('.cover-note').text_content() == 'Free, no account needed.' and 'summaries written' not in page.locator('main').text_content(), page.locator('.cover-note').text_content())
    check('1 counter fetched via get_search_count RPC', any(k == 'rpc:get_search_count' for k, _ in calls))
    check('1 skip link + main landmark present', page.locator('a.skip-link').count() == 1 and page.locator('main#main').count() == 1)
    check('1 no Daily Feed link in nav', page.locator('nav a[href="news.html"]').count() == 0)
    page.screenshot(path=f'{OUT}/home-desktop.png')

    # 2. successful search
    page.fill('#topicInput', 'immunity')
    page.click('#searchBtn')
    page.wait_for_selector('#resultBox.visible', timeout=8000)
    page.wait_for_timeout(400)
    check('2 search posts topic + default level to the new API', ('webhook:search', {'topic': 'immunity', 'level': 'undergrad'}) in calls)
    check('2 page no longer mentions the old backend', 'railway' not in page.content().lower() and 'n8n' not in page.content().lower())
    check('2 legacy n8n/Railway backend never called', not any(k == 'LEGACY_BACKEND' for k, _ in calls))
    check('2 record_search RPC called with topic', ('rpc:record_search', {'p_topic': 'immunity'}) in calls)
    check('2 disclaimer visible inside result', page.is_visible('#resultBox .result-disclaimer'))
    check('2 result box receives focus', page.evaluate("document.activeElement && document.activeElement.id") == 'resultBox')
    page.screenshot(path=f'{OUT}/result-desktop.png', full_page=False)

    # 2b. follow-up chat
    page.fill('#chatInput', 'what were the key findings?')
    page.click('.chat-input-row button')
    page.wait_for_function("document.querySelectorAll('#chatMessages .chat-msg').length >= 2 && !document.querySelector('#chatMessages .typing')", timeout=5000)
    check('2b follow-up chat works', any(k == 'webhook:chat' for k, _ in calls))

    # 3. server error shows a clear message
    state['webhook_mode'] = 'fail'
    page.fill('#topicInput', 'diabetes')
    page.click('#searchBtn')
    page.wait_for_selector('#errorBox.visible', timeout=8000)
    msg = page.inner_text('#errorBox')
    check('3 HTTP 500 -> "temporarily unavailable" message', 'temporarily unavailable' in msg, msg)
    state['webhook_mode'] = 'limit'
    page.fill('#topicInput', 'rate limited')
    page.click('#searchBtn')
    page.wait_for_function("document.getElementById('errorBox').classList.contains('visible') && document.getElementById('errorBox').textContent.includes('Too many requests')", timeout=8000)
    check('3b server 429 message shown verbatim', 'Please wait a bit and try again.' in page.inner_text('#errorBox'), page.inner_text('#errorBox'))
    state['webhook_mode'] = 'daily'
    page.click('#searchBtn')
    page.wait_for_function("document.getElementById('errorBox').textContent.includes('daily limit')", timeout=8000)
    check('3c global daily-limit message shown', 'come back tomorrow' in page.inner_text('#errorBox'), page.inner_text('#errorBox'))
    state['webhook_mode'] = 'ok'

    # 3d. reading level is sent and remembered
    page.select_option('#levelSelect', 'premed')
    page.fill('#topicInput', 'level test')
    page.click('#searchBtn')
    page.wait_for_selector('#resultBox.visible', timeout=8000)
    check('3d chosen level is sent to the API', ('webhook:search', {'topic': 'level test', 'level': 'premed'}) in calls)
    page.reload()
    page.wait_for_timeout(500)
    check('3d level is remembered after reload', page.input_value('#levelSelect') == 'premed', page.input_value('#levelSelect'))
    check('3d the example still starts at high school, whatever level was saved', page.inner_text('#exWords').startswith('Some people with lung cancer') and page.get_attribute('[data-level=high_school]', 'aria-pressed') == 'true')
    page.select_option('#levelSelect', 'undergrad')

    # 4. loading progress: last step must not show "done" while still waiting
    state['webhook_delay'] = 8
    page.fill('#topicInput', 'slow topic')
    page.click('#searchBtn')
    page.wait_for_timeout(7700)
    cls = page.get_attribute('#step4', 'class')
    check('4 last loading step still active while waiting (not falsely done)', 'active' in cls and 'done' not in cls, cls)
    page.wait_for_selector('#resultBox.visible', timeout=15000)
    state['webhook_delay'] = 0

    # 5. newsletter
    calls.clear()
    page.fill('#subscribeEmail', 'not-an-email')
    page.click('.subscribe-btn')
    page.wait_for_timeout(300)
    check('5 invalid email blocked client-side (no RPC)', not any(k == 'rpc:subscribe' for k, _ in calls))
    page.fill('#subscribeEmail', 'Student@Example.com')
    page.click('.subscribe-btn')
    page.wait_for_function("document.querySelector('.subscribe-btn').textContent.includes('Subscribed')", timeout=4000)
    check('5 subscribe goes through subscribe RPC', ('rpc:subscribe', {'p_email': 'Student@Example.com'}) in calls)

    # 6. study guide modal (soft email gate)
    calls.clear()
    page.locator('.buy-btn').first.click()
    page.wait_for_selector('#guideModal.visible')
    check('6 guide modal opens with the right title', page.inner_text('#guideTitle') == 'Get the Immune System guide', page.inner_text('#guideTitle'))
    page.wait_for_timeout(700)
    page.screenshot(path=f'{OUT}/guide-modal.png')
    with ctx.expect_page() as pop:
        page.click('.guide-skip')
    popup = pop.value
    popup.wait_for_load_state('domcontentloaded')
    check('6 skip: PDF still opens, nothing subscribed', 'drive.google.com' in popup.url and not any(k == 'rpc:subscribe' for k, _ in calls), popup.url)
    popup.close()
    check('6 modal closed after download', not page.is_visible('#guideModal'))

    page.locator('.buy-btn').nth(1).click()
    page.wait_for_selector('#guideModal.visible')
    page.click('#guideSubmitBtn')
    check('6 empty email -> inline error, modal stays', page.is_visible('#guideError') and page.is_visible('#guideModal'))
    page.fill('#guideEmail', 'bio@example.org')
    with ctx.expect_page() as pop2:
        page.click('#guideSubmitBtn')
    pop2.value.close()
    page.wait_for_timeout(400)
    check('6 with email: subscribes and opens PDF', ('rpc:subscribe', {'p_email': 'bio@example.org'}) in calls)

    # 7. keyboard + a11y
    page.locator('.buy-btn').first.click()
    page.wait_for_selector('#guideModal.visible')
    page.keyboard.press('Escape')
    page.wait_for_timeout(200)
    check('7 Escape closes the guide modal', not page.is_visible('#guideModal'))
    page.click('.faq-question >> nth=0')
    check('7 FAQ aria-expanded=true when open', page.get_attribute('.faq-question >> nth=0', 'aria-expanded') == 'true')
    page.click('.faq-question >> nth=0')
    check('7 FAQ aria-expanded=false when closed', page.get_attribute('.faq-question >> nth=0', 'aria-expanded') == 'false')
    check('7 dialogs are labelled', page.locator('[role=dialog][aria-modal=true]').count() == 4)
    check('7 close buttons have accessible names', page.locator('.modal-close:not([aria-label])').count() == 0)

    # 8. existing login modal still works
    page.click('.user-btn:has-text("Log in")')
    page.wait_for_selector('#authModal.visible')
    check('8 login modal opens', True)
    page.keyboard.press('Escape')
    page.wait_for_timeout(200)
    check('8 Escape closes login modal', not page.is_visible('#authModal'))

    # 9. counter appears once large enough
    page.evaluate("showSearchCount(1530)")
    check('9 counter shows "1.5k" when >= 1000', page.inner_text('.cover-note') == 'Free, no account needed. 1.5k summaries written so far.', page.inner_text('.cover-note'))

    # 10. mobile layout screenshot
    m = ctx.new_page()
    m.set_viewport_size({'width': 390, 'height': 844})
    m.goto(f'http://127.0.0.1:{PORT}/index.html')
    m.wait_for_timeout(800)
    m.screenshot(path=f'{OUT}/home-mobile.png')
    overflow = m.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
    check('10 no horizontal overflow on a 390px phone', not overflow)
    m.click('.ex .unfold')
    words, numbers, chart = m.evaluate("['.ex-say', '.claims', '.fp-rows'].map(s => document.querySelector('.ex ' + s).getBoundingClientRect())")
    check('10 on a phone the plain words come first, then the numbers, with the chart right under them',
          words['bottom'] <= numbers['top'] and 0 <= chart['top'] - numbers['bottom'] <= 40, f"{words['bottom']} {numbers['top']} {numbers['bottom']} {chart['top']}")

    check('11 no JS errors during the whole session', not [e for e in errors], '; '.join(errors)[:300])

    # 12. head metadata on the main page
    h = ctx.new_page()
    h.goto(f'http://127.0.0.1:{PORT}/index.html')
    attr = lambda sel, a: h.get_attribute(sel, a)
    check('12 canonical is medsumai.com', attr('link[rel=canonical]', 'href') == 'https://medsumai.com/')
    check('12 og:url + og:image + twitter:image set',
          attr('meta[property="og:url"]', 'content') == 'https://medsumai.com/'
          and attr('meta[property="og:image"]', 'content') == 'https://medsumai.com/og-image.png'
          and attr('meta[name="twitter:image"]', 'content') == 'https://medsumai.com/og-image.png')
    check('12 favicon links present', h.locator('link[rel=icon]').count() == 2)
    # Compare is a main feature, so each public description of the product (what search results and
    # link previews show) has to say so. A JSON-LD block that does not parse counts as empty.
    descriptions = {
        'meta description': attr('meta[name="description"]', 'content'),
        'og:description': attr('meta[property="og:description"]', 'content'),
        'twitter:description': attr('meta[name="twitter:description"]', 'content'),
        'JSON-LD description': h.evaluate("""(() => { try { return JSON.parse(document.querySelector('script[type="application/ld+json"]').textContent).description || ''; } catch (e) { return ''; } })()"""),
    }
    for what, text in descriptions.items():
        check(f'12 {what} mentions comparing papers', 'compar' in (text or '').lower(), (text or 'missing or unreadable')[:90])
    for f in ('favicon.svg', 'favicon.ico', 'og-image.png', 'robots.txt', 'sitemap.xml'):
        st = ctx.request.get(f'http://127.0.0.1:{PORT}/{f}').status
        check(f'12 /{f} is served (200)', st == 200, str(st))

    # 13. Daily Feed page: missing news.json must show the friendly paused message
    n = ctx.new_page()
    n.goto(f'http://127.0.0.1:{PORT}/news.html')
    n.wait_for_timeout(1200)
    txt = n.inner_text('#feedContent')
    check('13 news page shows friendly paused message', 'taking a break' in txt and 'news.json' not in txt and 'n8n' not in txt, txt[:120])
    check('13 news page is noindex', n.get_attribute('meta[name=robots]', 'content').startswith('noindex'))
    check('13 news page no longer claims "updated daily"', 'pdated daily' not in n.content())

    # 14. privacy page
    q = ctx.new_page()
    q.goto(f'http://127.0.0.1:{PORT}/privacy.html')
    body = q.inner_text('body')
    check('14 privacy page discloses hashed-IP rate limiting', 'hashed' in body and 'Last updated: December 2026' in body)
    check('14 privacy canonical is medsumai.com', q.get_attribute('link[rel=canonical]', 'href') == 'https://medsumai.com/privacy.html')
    # 15. flashcards + Anki export
    state['webhook_mode'] = 'ok'
    f = ctx.new_page()
    f.goto(f'http://127.0.0.1:{PORT}/index.html')
    f.fill('#topicInput', 'short result'); f.click('#searchBtn'); f.wait_for_selector('#resultBox.visible')
    check('15 flashcards hidden for a short/no-result summary', not f.is_visible('#cardsBox'))
    state['webhook_mode'] = 'long'
    f.fill('#topicInput', 'vitamin D'); f.click('#searchBtn'); f.wait_for_selector('#resultBox.visible')
    check('15 flashcards box shown for a real summary', f.is_visible('#cardsBox') and not f.is_visible('#ankiBtn'))
    f.click('#cardsBtn'); f.wait_for_selector('.flashcard')
    check('15 two flashcards rendered, answers hidden', f.locator('.flashcard').count() == 2 and not f.locator('.fc-a').first.is_visible())
    check('15 card text is plain text (no HTML injection)', f.locator('.flashcard').nth(1).locator('.fc-q').inner_text().startswith('Q2 <b>x</b>?') and f.locator('.flashcard b').count() == 0)
    f.locator('.flashcard').first.click()
    clipped = f.evaluate("[...document.querySelectorAll('.flashcard, .fc-q, .fc-a')].filter(e => e.scrollWidth > e.clientWidth + 1).length")
    check('15 flashcard text wraps (nothing clipped)', clipped == 0, str(clipped))
    f.locator('.flashcard').first.hover()
    bg = f.evaluate("getComputedStyle(document.querySelector('.flashcard')).backgroundColor")
    bg_other = f.evaluate("getComputedStyle(document.querySelectorAll('.flashcard')[1]).backgroundColor")
    check('15 hovered flashcard keeps a light background (text stays readable)', bg == bg_other, bg + ' vs ' + bg_other)
    check('15 clicking a card reveals the answer', f.locator('.fc-a').first.is_visible())
    check('15 flashcards request sent only the summary', calls[-1][0] == 'webhook:cards' and list(calls[-1][1].keys()) == ['summary'])
    with f.expect_download() as dl:
        f.click('#ankiBtn')
    path = dl.value.path()
    txt = open(path, encoding='utf-8').read()
    check('15 anki file name', dl.value.suggested_filename == 'medsumai-vitamin-d.txt', dl.value.suggested_filename)
    check('15 anki file has headers and tab-separated rows with no stray tabs/newlines', txt.startswith('#separator:tab\n#html:false\n#tags column:3\n') and txt.splitlines()[3].split('\t') == ['What is a meta-analysis?', 'It pools results from trials.', 'medsumai'], repr(txt[:160]))
    f.fill('#topicInput', 'again'); f.click('#searchBtn'); f.wait_for_selector('#resultBox.visible')
    check('15 new search clears old flashcards', f.locator('.flashcard').count() == 0 and not f.is_visible('#ankiBtn'))
    state['webhook_mode'] = 'cardsfail'
    f.click('#cardsBtn'); f.wait_for_selector('#cardsList.visible')
    check('15 flashcards failure shows a friendly message', 'temporarily unavailable' in f.inner_text('#cardsList') and f.locator('.flashcard').count() == 0, f.inner_text('#cardsList'))
    # 16. real loading progress (streamed stages)
    state['webhook_mode'] = 'stream'
    g = ctx.new_page()
    g.goto(f'http://127.0.0.1:{PORT}/index.html')
    g.fill('#topicInput', 'streamed topic'); g.click('#searchBtn'); g.wait_for_selector('#resultBox.visible')
    check('16 streamed summary is rendered', 'Streamed summary text.' in g.inner_text('#resultContent'))
    check('16 request asks for the stream', any(c[0] == 'webhook:search' for c in calls))
    state['webhook_mode'] = 'streamerr'
    g.fill('#topicInput', 'streamed error'); g.click('#searchBtn'); g.wait_for_selector('#errorBox.visible')
    check('16 stream error event shows the friendly message', 'PubMed is not responding' in g.inner_text('#errorBox'), g.inner_text('#errorBox'))
    state['webhook_mode'] = 'ok'
    g.fill('#topicInput', 'plain fallback'); g.click('#searchBtn'); g.wait_for_selector('#resultBox.visible')
    check('16 plain (non-stream) response still works', 'Test summary text.' in g.inner_text('#resultContent'))
    # intermediate states: feed the reader chunks with pauses and watch the steps change
    seen = g.evaluate('''async () => {
      showLoading();
      const enc = new TextEncoder();
      const parts = ['{"event":"stage","stage":"search"}\\n', '{"event":"stage","stage":"abstracts","count":3}\\n{"event":"stage",', '"stage":"write"}\\n{"event":"done","markdown":"## ok"}\\n'];
      let i = 0;
      const stream = new ReadableStream({ async pull(c) { if (i >= parts.length) return c.close(); await new Promise(r => setTimeout(r, 120)); c.enqueue(enc.encode(parts[i++])); } });
      const snap = () => ['step1','step2','step3'].map(id => document.getElementById(id).className.replace('loading-step','').trim() || 'idle');
      const first = snap();
      const p = readSummaryStream(new Response(stream));
      await new Promise(r => setTimeout(r, 300));
      const mid = snap(); const midText = document.getElementById('step2').textContent;
      const md = await p;
      return { first, mid, midText, md };
    }''')
    check('16 before any event only step 1 is active', seen['first'] == ['active', 'idle', 'idle'], str(seen['first']))
    check('16 after the abstracts event steps 1-2 are done, step 3 active, count shown', seen['mid'] == ['done', 'done', 'active'] and 'Found 3 abstracts' in seen['midText'], str(seen))
    check('16 chunks split mid-line are reassembled', seen['md'] == '## ok', str(seen['md']))
    state['webhook_mode'] = 'ok'
    # 17. homepage hierarchy: three tasks, Compare in the nav, topics grouped by category
    h = ctx.new_page()
    h.goto(f'http://127.0.0.1:{PORT}/index.html')
    check('17 one search box, above the two other tasks', h.locator('#topicInput').count() == 1 and h.evaluate("!!(document.getElementById('understand').compareDocumentPosition(document.querySelector('.task-grid')) & Node.DOCUMENT_POSITION_FOLLOWING)"))
    check('17 two task cards (compare, explore) and no scrolling banners', h.locator('.task-card').count() == 2 and h.locator('.marquee, .scroll-text-section').count() == 0 and h.locator('.task-card[href="/compare"]').count() == 1 and h.locator('.task-card[href="/topics/"]').count() == 1)
    check('17 Compare is a prominent nav item', h.locator('nav.topnav a.nav-cta[href="/compare"]').count() == 1)
    popular = h.locator('.examples > .pill').all_inner_texts()
    check('17 six popular topics up front, and no others in the page until asked for', len(popular) == 6 == h.locator('.home-cover .pill').count() and popular[:4] == ['Alzheimer’s', 'GLP-1 drugs', 'CRISPR', 'mRNA vaccines'], str(popular))
    # A first visit meets the short version: the question box, then an answer with three numbers. The rest opens when asked for.
    top = lambda sel: h.evaluate("s => document.querySelector(s).getBoundingClientRect().top - innerHeight", sel)
    check('17 the first screen is the question box alone, green to the bottom edge', top('.cover-note') < 0 and abs(top('#demoPreview')) < 1, f"{top('.cover-note')} {top('#demoPreview')}")
    check('17 the example starts with its plain words, its numbers and their caution; the study and the Compare table are folded',
          all(h.is_visible(s) for s in ('.ex-levels', '.claims', '.fp-note:last-child')) and not any(h.is_visible(s) for s in ('.fp-rows', '.paper-title', '.duo')))
    level = lambda: (h.locator('[data-level][aria-pressed=true]').all_inner_texts(), ' '.join(h.inner_text('#exWords').split()[:3]))
    check('17 the example opens at high school level, with no hazard ratios on show', level() == (['High school'], 'Some people with') and 'HR' not in h.inner_text('#demoPreview'), str(level()))
    h.click('[data-level=premed]')
    check('17 picking a level in the example swaps its text and sets the search box', level() == (['Pre-med'], 'Neoadjuvant chemoimmunotherapy vs') and 'HR 0.65 (95% CI' in h.inner_text('#exWords') and h.input_value('#levelSelect') == 'premed', str(level()))
    h.select_option('#levelSelect', 'undergrad')
    check('17 picking a level in the search box changes the example too', level() == (['College'], 'In non-small cell'), str(level()))
    for opener, parts in (('.ex .unfold', ('.fp-rows', '.paper-title', '.ex-foot')), ('.band-go .unfold', ('.duo', '.duo-note'))):
        h.click(opener)
        check(f'17 {opener} opens its part, then leaves', all(h.is_visible(s) for s in parts) and not h.is_visible(opener) and h.evaluate("document.activeElement.getAttribute('role')") == 'group')
    state['webhook_mode'] = 'fail'
    h.evaluate("scrollTo(0, 0)")
    h.fill('#topicInput', 'migraine')
    h.click('#searchBtn')
    h.wait_for_selector('#errorBox.visible', timeout=8000)
    h.wait_for_timeout(600)
    check('17 an error lands on the screen, not below the tall first screen', top('#errorBox') < -40, str(top('#errorBox')))
    state['webhook_mode'] = 'ok'
    h.reload()
    check('17 the topic list starts closed', not h.is_visible('#topicsDropdown'))
    h.click('#browseTopicsBtn')
    check('17 "Browse all topics" opens the list and reports aria-expanded', h.is_visible('#topicsDropdown') and h.get_attribute('#browseTopicsBtn', 'aria-expanded') == 'true')
    check('17 only one category of topics is visible at a time', h.locator('.topic-group:visible').count() == 1)
    everything = h.evaluate("[...document.querySelectorAll('.topic-group .pill')].map(b => b.textContent)")
    check('17 "all topics" holds every topic once, the popular ones included', len(everything) == len(set(everything)) == 53 and set(popular) <= set(everything), str(len(everything)))
    h.locator('.cat-tab').nth(2).click()
    check('17 switching category swaps the topics shown', h.locator('.cat-tab').nth(2).get_attribute('aria-pressed') == 'true' and h.locator('.topic-group:visible').count() == 1 and h.locator('.topic-group:visible').get_attribute('id') == 'topicGroup2')
    h.locator('.topic-group:visible .pill').first.click()
    check('17 picking a category topic fills the box and closes the browser', h.input_value('#topicInput') != '' and not h.is_visible('#topicsDropdown'))
    # 18. results dashboard
    state['webhook_mode'] = 'dashboard'
    h.fill('#topicInput', 'dash'); h.click('#searchBtn'); h.wait_for_selector('#resultBox.visible')
    check('18 sections become cards (big picture, findings, evidence, limits, sources)', h.locator('#resultContent .rs-card').count() == 5, str(h.locator('#resultContent .rs-card').count()))
    h.evaluate("showChatAnswer(document.getElementById('chatMessages').appendChild(document.createElement('div')), 'Yes. [PMID 11111111, PMID 22222222] [PMID 99999999]')")
    chat = h.locator('#chatMessages a.rs-cite')
    check('18 chat citations link to the listed sources and unknown ones stay as text', chat.count() == 2 and chat.nth(1).inner_text() == '2' and '99999999' in h.inner_text('#chatMessages'))
    check('18 study mix chips come from the sources', 'meta-analysis' in h.inner_text('#resultContent .rs-meta') and 'randomized controlled trial' in h.inner_text('#resultContent .rs-meta'))
    first = h.locator('.src-card').first.text_content()
    check('18 one evidence card per source with journal and study design', h.locator('.src-card').count() == 3 and 'Journal A, 2023' in first and 'Meta-analysis' in first, first)
    cite = h.locator('#resultContent .rs-body a.rs-cite')
    check('18 citations show as source numbers and still link to PubMed', cite.count() == 1 and cite.first.inner_text() == '1' and cite.first.get_attribute('href') == 'https://pubmed.ncbi.nlm.nih.gov/11111111/' and 'PMID 11111111' in cite.first.get_attribute('aria-label'))
    check('18 PubMed links open in a new tab without opener access', h.locator('#resultContent a.src-link[href^="https://pubmed.ncbi.nlm.nih.gov/"]').count() == 2 and h.evaluate("[...document.querySelectorAll('#resultContent a[href]')].every(a => a.target === '_blank' && /noopener/.test(a.rel))"))
    check('18 source titles are plain text and unsafe links are never rendered as links', h.locator('#resultContent img').count() == 0 and h.locator('#resultContent a[href^="javascript"]').count() == 0 and h.locator('.src-card').nth(2).locator('a').count() == 0)
    check('18 the Copy button still copies the visible text', 'key findings' in h.evaluate("document.getElementById('resultContent').innerText").lower())
    state['webhook_mode'] = 'paper'
    def heading(typed):
        h.evaluate("document.getElementById('resultTopic').textContent = ''")
        h.fill('#topicInput', typed); h.click('#searchBtn')
        h.wait_for_function("document.getElementById('resultTopic').textContent")
        return h.locator('#resultTopic').text_content()
    pasted = ['https://pubmed.ncbi.nlm.nih.gov/25705822/', '25705822', 'PMID: 25705822', '10.1056/NEJMoa1414850', 'https://doi.org/10.1056/NEJMoa1414850']
    check('18 a pasted link, PMID or DOI is headed by the paper’s own title', [heading(t) for t in pasted] == ['Peanut trial'] * 5)
    check('18 a typed topic keeps its own heading, even when only one study is found', heading('5-HT2A receptors') == '5-HT2A receptors')
    check('18 headings capitalise ordinary words but leave names like mRNA and eGFR as typed', [heading(t) for t in ['caffeine and sleep', 'mRNA vaccines', 'eGFR', 'p53 and cancer']] == ['Caffeine and sleep', 'mRNA vaccines', 'eGFR', 'p53 and cancer'])
    # 19. empty state and error hints
    state['webhook_mode'] = 'empty'
    h.fill('#topicInput', 'zzz'); h.click('#searchBtn'); h.wait_for_function("document.querySelector('#resultContent .rs-empty')")
    check('19 no-results state explains what to try next', 'couldn' in h.inner_text('#resultContent .rs-empty').lower() and h.locator('#resultContent .rs-empty li').count() >= 2)
    check('19 no-results state hides follow-up chat and flashcards', not h.is_visible('#chatBox') and not h.is_visible('#cardsBox'))
    state['webhook_mode'] = 'fail'
    h.click('#searchBtn'); h.wait_for_selector('#errorBox.visible')
    check('19 errors say what to do next and link to curated topics', h.locator('#errorBox .err-hint a[href="/topics/"]').count() == 1)
    state['webhook_mode'] = 'ok'
    # 20. password reset: the link in the reset email opens a form for the new password
    reset_ctx = browser.new_context(viewport={'width': 1280, 'height': 900})   # its own storage, because the link logs the person in
    reset_ctx.route('**/*', route)
    w = reset_ctx.new_page()
    w.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
    puts = lambda: [sent for kind, sent in calls if kind == 'account:PUT']
    shown = lambda: [s for s in ('#modalTabs', '#modalBack', '#authEmail', '#authPassword', '#authPasswordConfirm', '#passwordHint', '#forgotRow', '#modalSwitch button') if w.is_visible(s)]
    RESET_LINK = 'access_token=link-token&refresh_token=link-refresh&expires_in=3600&type=recovery'
    DEAD_LINK = 'error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid+or+has+expired&sb='   # expired or already used

    def open_link(answer):
        w.goto('about:blank')   # changing only the part after the # would not load the page again
        w.goto(f'http://127.0.0.1:{PORT}/index.html#{answer}')
        w.wait_for_selector('#authModal.visible')
        w.wait_for_timeout(300)

    def type_passwords(password, again):
        w.fill('#authPassword', password)
        w.fill('#authPasswordConfirm', again)

    calls.clear()
    open_link(RESET_LINK)
    check('20 a reset link opens the new-password form, with only the two password boxes', w.inner_text('#modalTitle') == 'Choose a new password' and shown() == ['#authPassword', '#authPasswordConfirm', '#passwordHint'], str(shown()))
    check('20 the cursor starts in the first box, and browsers are told it is a new password', w.evaluate("document.activeElement.id") == 'authPassword' and w.get_attribute('#authPassword', 'autocomplete') == 'new-password')
    check('20 the login token is removed from the address bar', 'access_token' not in w.url, w.url)
    w.evaluate("document.getElementById('authModal').click()")
    check('20 a click outside does not throw the one-time form away', w.is_visible('#authModal'))
    type_passwords('new-secret', 'new-secrte')
    w.press('#authPasswordConfirm', 'Enter')
    check('20 passwords that do not match are refused', w.inner_text('#modalError') == 'Passwords don’t match.' and not puts(), w.inner_text('#modalError'))
    type_passwords('short', 'short')
    w.press('#authPasswordConfirm', 'Enter')
    check('20 fewer than 6 characters is refused', 'at least 6 characters' in w.inner_text('#modalError') and not puts(), w.inner_text('#modalError'))
    for reply, message in (
        ((422, {'code': 422, 'error_code': 'same_password', 'msg': 'New password should be different from the old password.'}), 'New password should be different from the old password.'),
        ((503, {'message': 'Service unavailable'}), 'Service unavailable'),
    ):
        state['password_reply'] = reply
        type_passwords('new-secret', 'new-secret')
        w.press('#authPasswordConfirm', 'Enter')
        w.wait_for_selector('#modalError.visible')
        check(f'20 a server error ({reply[0]}) is shown, and the form is ready for another try', w.inner_text('#modalError') == message and w.locator('#modalError.success').count() == 0 and w.inner_text('#authSubmitBtn') == 'Save new password' and w.evaluate("document.activeElement.id") == 'authPassword', w.inner_text('#modalError'))
    calls.clear()
    state['password_reply'] = (200, ACCOUNT)
    type_passwords('new-secret', 'new-secret')
    w.evaluate("() => { const b = document.getElementById('authSubmitBtn'); b.click(); b.click(); }")   # a double-click
    w.wait_for_selector('#modalError.success')
    check('20 success is confirmed, and only a Done button is left', w.inner_text('#modalTitle') == 'Password changed' and 'new password is saved' in w.inner_text('#modalError') and not w.is_visible('#authPassword') and not w.is_visible('#authPasswordConfirm') and w.evaluate("document.activeElement.textContent") == 'Done', w.inner_text('#modalError'))
    w.keyboard.press('Enter')
    w.wait_for_timeout(200)
    check('20 Done closes the dialog and the person stays logged in', not w.is_visible('#authModal') and w.inner_text('.user-name') == 'ada')
    check('20 success sends exactly one PUT: the new password, with the token from the link', puts() == [{'token': 'Bearer link-token', 'body': {'password': 'new-secret'}}], str(puts()))
    open_link(DEAD_LINK)
    check('20 a link that expired or was already used says so, on the form that sends a new one', w.inner_text('#modalTitle') == 'Reset your password' and 'no longer works' in w.inner_text('#modalError') and shown() == ['#modalBack', '#authEmail'], w.inner_text('#modalError'))
    check('20 the cursor is in the email box, which carries the message for screen readers', w.evaluate("document.activeElement.id") == 'authEmail' and w.get_attribute('#authEmail', 'aria-describedby') == 'modalError')
    check('20 the error is gone from the address bar, and an earlier login is kept', 'error' not in w.url and w.inner_text('.user-name') == 'ada', w.url)
    w.fill('#authEmail', 'ada@example.com')
    w.press('#authEmail', 'Enter')
    w.wait_for_selector('#modalError.success')
    check('20 that form asks for one new link', [sent for kind, sent in calls if kind == 'new-link'] == ['ada@example.com'])
    state['password_reply'] = (403, {'code': 403, 'error_code': 'bad_jwt', 'msg': 'invalid JWT: unable to parse or verify signature, token has invalid claims: token is expired'})
    open_link(RESET_LINK)
    type_passwords('new-secret', 'new-secret')
    w.press('#authPasswordConfirm', 'Enter')
    w.wait_for_selector('#modalError.visible')
    check('20 a link that runs out while the form is open leads to the same form', w.inner_text('#modalError') == 'This reset link is no longer valid. Please ask for a new one.' and w.inner_text('#modalTitle') == 'Reset your password' and shown() == ['#modalBack', '#authEmail'] and w.evaluate("document.activeElement.id") == 'authEmail', w.inner_text('#modalError'))
    w.keyboard.press('Escape')
    w.click('.user-btn:has-text("Log out")')
    w.click('.user-btn:has-text("Log in")')
    w.wait_for_selector('#authModal.visible')
    check('20 the log-in form is back to normal afterwards', shown() == ['#modalTabs', '#authEmail', '#authPassword', '#forgotRow', '#modalSwitch button'] and w.get_attribute('#authPassword', 'autocomplete') == 'current-password' and w.inner_text('#authSubmitBtn') == 'Log in', str(shown()))
    check('20 no JS errors during the password reset', not errors, '; '.join(errors)[:300])
    browser.close()

httpd.shutdown()
fails = [r for r in results if not r[1]]
print(f'\n{len(results) - len(fails)}/{len(results)} checks passed')
sys.exit(1 if fails else 0)
