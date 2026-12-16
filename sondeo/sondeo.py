import re
from retro_ofertas.tiendas import sesion
s = sesion()
js = s.get("https://d2op8dwcequzql.cloudfront.net/assets/1.38.0/templates/elegant/js/modules/category.js", timeout=40).text
print("LEN", len(js))
print(js[:6000])
h = s.get("https://www.evergames.com.ar/sony-playstation/playstation-3/juegos-ps3-usados", timeout=40).text
for k in ["idCategorias\":", "categoria_actual", "var categoria", "category_id", "var id_categoria", "products_feed", "filtros"]:
    for m in list(re.finditer(re.escape(k), h))[:2]:
        print("==", k, "::", re.sub(r"\s+", " ", h[max(0, m.start()-200):m.start()+300]))
