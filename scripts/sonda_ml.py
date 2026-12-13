"""Sonda temporal: ¿se puede leer Mercado Libre desde GitHub Actions?"""
import re, json, requests
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
s = requests.Session(); s.headers.update({"User-Agent": UA, "Accept-Language": "es-AR,es;q=0.9", "Accept": "text/html,application/xhtml+xml"})
def probar(url, **kw):
    try:
        r = s.get(url, timeout=30, allow_redirects=True, **kw)
        t = r.text
        print("==", url, r.status_code, r.url, len(t))
        print("   poly-card:", t.count("poly-card"), "ui-search-layout__item:", t.count("ui-search-layout__item"),
              "PRELOADED:", "__PRELOADED_STATE__" in t, "captcha/verif:", bool(re.search(r"captcha|account-verification|suspicious", t, re.I)))
        m = re.search(r'<title>(.*?)</title>', t, re.S); print("   title:", m and m.group(1)[:100])
        for k in ("available_quantity", "item_condition", "\"condition\"", "MLA"):
            print("   ", k, t.count(k))
        return t
    except Exception as e:
        print("ERR", url, e)
probar("https://api.mercadolibre.com/sites/MLA/search?q=chrono%20trigger%20snes&limit=3")
t = probar("https://listado.mercadolibre.com.ar/chrono-trigger-snes")
if t:
    i = t.find("poly-card"); print(t[i:i+3000] if i > 0 else t[:1500])
probar("https://listado.mercadolibre.com.ar/consolas-videojuegos/videojuegos/usado/super-mario-64_NoIndex_True")
probar("https://www.mercadolibre.com.ar/")
