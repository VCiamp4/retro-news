import re
from retro_ofertas.tiendas import sesion, parsear_listado_empretienda
s = sesion()
u = "https://www.evergames.com.ar/sony-playstation/playstation-3/juegos-ps3-usados"
h = s.get(u, timeout=40).text
for k in ["products-feed__extra", "pagination", "page=", "pagina", "load", "more", "ajax", "fetch(", "/api/", "offset", "uk-pagination"]:
    for m in list(re.finditer(re.escape(k), h, re.I))[:4]:
        print("==", k, "::", re.sub(r"\s+", " ", h[max(0, m.start()-300):m.start()+500]))
scripts = re.findall(r'<script[^>]*src="([^"]+)"', h)
print("SCRIPTS", scripts)
for v in ["?page=2", "?pagina=2", "?p=2", "/2", "/page/2", "?offset=12", "?product_order=0&page=2", "?pag=2"]:
    try:
        r = s.get(u + v, timeout=40)
        ps = parsear_listado_empretienda(r.text, "E")
        print("VAR", v, r.status_code, len(ps), [p.nombre[:30] for p in ps[:2]])
    except Exception as ex:
        print("VAR", v, ex)
