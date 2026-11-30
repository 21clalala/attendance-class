import os, json, time
from playwright.sync_api import sync_playwright
os.makedirs("probe_out", exist_ok=True)
CODE = int(os.environ.get("SC", "34653"))
with sync_playwright() as pw:
    b = pw.chromium.launch(); p = b.new_page(locale="ko-KR", viewport={"width": 1300, "height": 1600})
    p.on("dialog", lambda d: (print("DIALOG", d.message), d.dismiss()))
    p.goto("http://comci.net:4082/st", wait_until="networkidle", timeout=60000)
    time.sleep(2)
    p.screenshot(path="probe_out/0_start.png", full_page=True)
    ids = p.evaluate("() => [...document.querySelectorAll('[id]')].map(e => e.tagName + '#' + e.id + (e.tagName==='SELECT' ? '(' + e.options.length + ')' : '')).join(' ')")
    print("IDS", ids)
    # search school through the UI
    sc_input = p.query_selector("#sc")
    print("has #sc", bool(sc_input))
    if sc_input:
        sc_input.fill("용인고")
        p.keyboard.press("Enter"); time.sleep(3)
        p.screenshot(path="probe_out/1_search.png", full_page=True)
        links = p.evaluate("() => [...document.querySelectorAll('#학교명단검색 a')].map(a => a.outerHTML).slice(0,10)")
        print("LINKS", links)
        a = p.query_selector("#학교명단검색 a:has-text('용인고등학교')")
        if a:
            a.click(); time.sleep(5)
    p.screenshot(path="probe_out/2_loaded.png", full_page=True)
    info = p.evaluate("""() => ({
      ba: document.getElementById('ba') ? [...document.getElementById('ba').options].map(o => o.value + '|' + o.text).slice(0, 50) : null,
      nal: document.getElementById('nal') ? [...document.getElementById('nal').options].map(o => o.value + '|' + o.text) : null,
      yo: document.getElementById('yo') ? [...document.getElementById('yo').options].map(o => o.value + '|' + o.text) : null,
      hour: (document.getElementById('hour') || {}).innerHTML || null,
      hour2: (document.getElementById('hour2') || {}).innerHTML || null,
      selects: [...document.querySelectorAll('select')].map(s => s.id + ':' + s.options.length),
      body: document.body.innerText.slice(0, 3000)
    })""")
    open("probe_out/info.json", "w", encoding="utf-8").write(json.dumps(info, ensure_ascii=False, indent=1))
    print("BA", (info["ba"] or [])[:5], "NAL", info["nal"], "YO", info["yo"], "SELECTS", info["selects"])
    print("HOURLEN", len(info["hour"] or ""))
    for k in range(0, len(info["hour"] or ""), 900): print("HOURHTML", info["hour"][k:k+900])
    print("BODY", info["body"][:1500].replace("\n", " / "))
    # second class render to see switching
    if info["ba"] and len(info["ba"]) > 3:
        p.select_option("#ba", info["ba"][3].split("|")[0]); time.sleep(1)
        h3 = p.inner_html("#hour"); open("probe_out/hour_class3.html", "w", encoding="utf-8").write(h3)
        for k in range(0, len(h3), 900): print("H3", h3[k:k+900])
        # cell styles of changed lessons
        print("STYLES", p.evaluate("() => [...new Set([...document.querySelectorAll('#hour td, #hour td *')].map(e => e.tagName + '.' + e.className + '[' + (e.getAttribute('style')||'') + ']' + getComputedStyle(e).color + '/' + getComputedStyle(e).backgroundColor))].slice(0,40)"))
        p.select_option("#nal", "2"); time.sleep(4); p.select_option("#ba", info["ba"][3].split("|")[0]); time.sleep(1)
        h4 = p.inner_html("#hour"); print("H4LEN", len(h4), "SAME", h4 == h3)
        p.screenshot(path="probe_out/3_class.png", full_page=True)
    open("probe_out/page.html", "w", encoding="utf-8").write(p.content())
    b.close()
