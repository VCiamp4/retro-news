"""Sondeo temporal 3."""
import re, logging
from bs4 import BeautifulSoup
from retro_ofertas.tiendas import scrapear, sesion
from retro_ofertas.normalizar import normalizar
from retro_ofertas.lista import Lista
logging.basicConfig(level=logging.INFO, format="%(message)s")
lista = Lista.cargar("lista.toml")
s = sesion()
excl = ["repro", "reproduccion", "replica", "bootleg", "para", "emulador", "funda", "cable", "joystick", "control", "memory card"]
for c in [
    {"nombre": "Coolgames", "plataforma": "tiendanube", "url": "https://coolgames.com.ar",
     "categorias": ["/videojuegos-originales/", "/consolas/"], "max_paginas": 20},
    {"nombre": "Game Center", "plataforma": "tiendanube", "url": "https://gamecenterok.com",
     "categorias": ["/juegos-fisicos7/juegos-semi-nuevos/", "/retro/consolas-retro/", "/todas-las-consolas/consolas-retro-y-portatiles/",
                    "/todas-las-consolas/playstation-3-reacondicionadas/", "/todas-las-consolas/playstation-4-reacondiconadas/"], "max_paginas": 40},
]:
    c["excluir"] = excl
    print(f"\n===== {c['nombre']} =====", flush=True)
    ps = scrapear(c, s, 0.5)
    disp = [p for p in ps if p.disponible]
    match = []
    cons = {}
    for p in disp:
        n = normalizar(p.nombre, p.pista_consola, "")
        cons[n.consola] = cons.get(n.consola, 0) + 1
        if lista.plataforma_permitida(n.consola) and (Lista.es_consola(p.nombre, p.pista_consola) or lista.juego_conocido(n.titulo)):
            match.append((p, n))
    print(f"TOTAL {len(ps)} disponibles {len(disp)} en lista {len(match)}")
    print("por consola:", sorted(cons.items(), key=lambda x: -x[1])[:15])
    for p in disp[:10]: print(f"  {p.precio_ars:>10.0f}  {p.nombre}  [{p.pista_consola}]")
    for p, n in match[:20]: print(f"  MATCH {p.precio_ars:>10.0f}  {p.nombre} -> {n.titulo} | {n.consola}")

def get(u):
    r = s.get(u, timeout=40); print(f"\n##### {u} -> {r.status_code} len={len(r.text)} final={r.url}"); return r.text
h = get("https://www.evergames.com.ar/")
print("SONY:", sorted({a['href'] for a in BeautifulSoup(h, 'html.parser').select('a[href]') if 'sony-playstation' in a['href'] and a['href'].count('/') <= 6}))
for u in ["https://www.evergames.com.ar/nintendo/nintendo-64/juegos-fisicos", "https://www.evergames.com.ar/nintendo/wii/juegos-fisicos"]:
    h = get(u)
    soup = BeautifulSoup(h, "html.parser")
    cards = soup.select("[class*=product]")
    clases = {}
    for c in cards:
        for k in c.get("class", []): clases[k] = clases.get(k, 0) + 1
    print("CLASES:", sorted(clases.items(), key=lambda x: -x[1])[:25])
    i = h.find("juego-usado-original")
    print("CARD:", re.sub(r"\s+", " ", h[max(0, i-1500):i+1500]))
    pag = [a['href'] for a in soup.select('a[href*=page], a[href*=pagina], .uk-pagination a')]
    print("PAGINACION:", pag[:10])
    print("SIN STOCK menciones:", len(re.findall(r"(?i)sin stock|agotado", h)))
