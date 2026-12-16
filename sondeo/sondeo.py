"""Sondeo temporal de tiendas candidatas (se borra antes del PR)."""
import logging, re, sys
import requests
from retro_ofertas.tiendas import scrapear, sesion
from retro_ofertas.normalizar import normalizar
from retro_ofertas.lista import Lista

logging.basicConfig(level=logging.INFO, format="%(message)s")
lista = Lista.cargar("lista.toml")
excl = ["repro", "reproduccion", "replica", "bootleg", "para", "emulador", "funda", "cable", "joystick", "control", "memory card"]

CANDIDATAS = [
    {"nombre": "Soy Gamer", "plataforma": "tiendanube", "url": "https://soygamerargentina.com",
     "categorias": ["/usados/juegos4/", "/usados/consolas5/", "/consolas/retro/"], "max_paginas": 30},
    {"nombre": "Coolgames", "plataforma": "tiendanube", "url": "https://coolgames.com.ar",
     "categorias": ["/videojuegos-originales/", "/consolas/"], "max_paginas": 20},
    {"nombre": "Nakama", "plataforma": "tiendanube", "url": "https://www.nakamaretrostore.com.ar",
     "categorias": ["/productos/"], "max_paginas": 3},
    {"nombre": "Dakmors", "plataforma": "tiendanube", "url": "https://www.dakmorsclub.com",
     "categorias": ["/consolas-retro/"], "max_paginas": 10},
    {"nombre": "Game City", "plataforma": "tiendanube", "url": "https://www.gamecitycomics.com.ar",
     "categorias": ["/productos1/videojuegos-informatica-y-electronica/consolas-y-accesorios/videojuegos/",
                    "/productos1/videojuegos-informatica-y-electronica/retro1/"], "max_paginas": 10},
]
s = sesion()
for c in CANDIDATAS:
    c["excluir"] = excl
    print(f"\n===== {c['nombre']} =====", flush=True)
    try:
        ps = scrapear(c, s, 0.5)
    except Exception as ex:
        print("FALLO", ex); continue
    disp = [p for p in ps if p.disponible]
    match = []
    for p in disp:
        n = normalizar(p.nombre, p.pista_consola, "")
        if not lista.plataforma_permitida(n.consola):
            continue
        if Lista.es_consola(p.nombre, p.pista_consola) or lista.juego_conocido(n.titulo):
            match.append((p, n))
    print(f"TOTAL {len(ps)}  disponibles {len(disp)}  en lista {len(match)}")
    consolas = {}
    for p in disp:
        k = normalizar(p.nombre, p.pista_consola, "").consola
        consolas[k] = consolas.get(k, 0) + 1
    print("por consola:", sorted(consolas.items(), key=lambda x: -x[1])[:15])
    for p in disp[:12]:
        print(f"  {p.precio_ars:>10.0f}  {p.nombre}  [{p.pista_consola}]")
    for p, n in match[:15]:
        print(f"  MATCH {p.precio_ars:>10.0f}  {p.nombre} -> {n.titulo} | {n.consola}")

print("\n===== HTML crudo =====")
for url in ["https://gamecenterok.com/", "https://www.evergames.com.ar/", "https://www.gameplanet.com.ar/juegos-consola/fisicos-playstation-3",
            "https://www.nakamaretrostore.com.ar/productos/"]:
    try:
        r = s.get(url, timeout=30)
        h = r.text
        pistas = [k for k in ("tiendanube", "empretienda", "shopify", "woocommerce", "wp-json", "tiendaquick", "vtex", "wix", "jumpseller", "__NEXT_DATA__", "application/ld+json") if k in h.lower()]
        precios = re.findall(r"\$\s?[\d\.]+(?:,\d\d)?", h)[:10]
        print(f"\n{url} -> {r.status_code} len={len(h)} pistas={pistas} precios={precios}")
        print(re.sub(r"\s+", " ", h[:1500]))
    except Exception as ex:
        print(url, "FALLO", ex)
