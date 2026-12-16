"""Sondeo temporal 2."""
import re, json
from bs4 import BeautifulSoup
from retro_ofertas.tiendas import sesion
s = sesion()
def get(u):
    r = s.get(u, timeout=40); print(f"\n##### {u} -> {r.status_code} len={len(r.text)}"); return r.text

# Coolgames: ver por qué todo sale sin stock
h = get("https://coolgames.com.ar/videojuegos-originales/")
soup = BeautifulSoup(h, "html.parser")
it = soup.select(".js-item-product, [data-product-id].item, .item-product")
print("items", len(it))
if it:
    x = str(it[0]); print(re.sub(r"\s+", " ", x)[:3000])
    print("VARIANTS:", (it[0].get("data-variants") or (it[0].select_one("[data-variants]") or {}).get("data-variants", ""))[:600])

# Game Center: categorías
h = get("https://gamecenterok.com/")
soup = BeautifulSoup(h, "html.parser")
links = sorted({a["href"] for a in soup.select("a[href]") if "gamecenterok.com" in a["href"] and "/productos/" not in a["href"]})
print("\n".join(links[:120]))

# Evergames (Empretienda): estructura
h = get("https://www.evergames.com.ar/")
soup = BeautifulSoup(h, "html.parser")
links = sorted({a["href"] for a in soup.select("a[href]") if "evergames" in a["href"]})
print("LINKS:", "\n".join(links[:150]))
m = re.search(r"\$236\.740", h)
if m: print("CONTEXTO PRODUCTO:", re.sub(r"\s+", " ", h[max(0, m.start()-2500):m.start()+800]))
for pat in ["window.__", "productos\s*=", "application/ld\+json", "api/", "\.json"]:
    for mm in list(re.finditer(pat, h))[:3]:
        print("PAT", pat, "::", re.sub(r"\s+", " ", h[mm.start()-100:mm.start()+300]))
