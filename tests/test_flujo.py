from pathlib import Path

from retro_ofertas.__main__ import correr
from retro_ofertas.pricecharting import parsear_resultados
from retro_ofertas.tiendas import parsear_listado_tiendanube, parsear_precio_ars

FIX = Path(__file__).parent / "fixtures"


def leer(n):
    return (FIX / n).read_text()


def test_precio_ars():
    assert parsear_precio_ars("$1.317.500") == 1317500
    assert parsear_precio_ars("$25.000,00") == 25000


def test_listado_tiendanube():
    prods, cat = parsear_listado_tiendanube(leer("tiendanube_listado.html"), "https://tienda.test/", "T")
    assert cat == "Super Nintendo"
    assert [p.nombre for p in prods][:3] == ["Demon's Crest - Videojuego SNES", "EarthBound - Videojuego SNES", "Super Mario Kart (CIB)"]
    assert prods[0].precio_ars == 40000 and prods[0].disponible  # etiqueta "Sin stock" oculta no cuenta
    assert prods[0].url == "https://tienda.test/productos/demons-crest-videojuego-snes/"
    assert not prods[1].disponible
    assert prods[2].precio_ars == 1317500


def test_listado_tiendanube_sin_stock_otros_temas():
    prods, _ = parsear_listado_tiendanube(leer("tiendanube_stock_temas.html"), "https://tienda.test/", "T")
    estado = {p.nombre: (p.disponible, p.precio_ars) for p in prods}
    assert estado["Silent Hill 3 PS2"] == (False, 80000)        # etiqueta "Sin stock" visible
    assert estado["Resident Evil 4 PS2"] == (True, 30000)       # etiqueta oculta: hay stock
    assert estado["Pilotwings - Videojuego SNES"][0] is False   # variantes en un hijo, sin stock
    assert estado["Gradius III - Videojuego SNES"] == (True, 45000)


def test_pricecharting_parsers():
    refs = parsear_resultados(leer("pc_busqueda.html"))
    assert len(refs) == 2 and refs[0].loose == 95.5 and refs[0].new == 1250 and refs[1].new is None
    prod = parsear_resultados(leer("pc_producto.html"))
    assert prod[0].nombre == "Super Mario Kart" and prod[0].consola == "Super Nintendo" and prod[0].cib == 92.10


class Resp:
    def __init__(self, text="", js=None, status=200):
        self.text, self._js, self.status_code = text, js, status
        self.ok = status < 400

    def json(self):
        return self._js

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def test_flujo_completo(tmp_path, monkeypatch, capsys):
    llamadas = []

    def falso_get(self, url, params=None, **kw):
        llamadas.append((url, params))
        if "dolarapi" in url:
            return Resp(js={"compra": 1000, "venta": 1000})
        if "pricecharting" in url:
            q = params["q"].lower()
            if "demon" in q:
                return Resp(leer("pc_busqueda.html"))
            if "mario kart" in q:
                return Resp(leer("pc_producto.html"))
            return Resp("<html></html>")
        if params and params.get("page", 1) > 1:
            return Resp("<html></html>")
        return Resp(leer("tiendanube_listado.html"))

    import requests
    monkeypatch.setattr(requests.Session, "get", falso_get)
    monkeypatch.setattr("time.sleep", lambda s: None)
    cfg = {
        "ofertas": {"umbral_descuento": 0.3, "min_valor_referencia_usd": 10, "min_similitud": 0.8},
        "cambio": {"tipo": "oficial", "valor_fijo": 1450},
        "pricecharting": {"pausa_segundos": 0, "cache_dias": 3},
        "general": {"pausa_entre_paginas": 0, "base_de_datos": str(tmp_path / "db.sqlite3")},
        "tiendas": [{"nombre": "Tienda Test", "plataforma": "tiendanube", "url": "https://tienda.test",
                     "categorias": ["/videojuegos/super-nintendo/"], "excluir": ["figura", "amiibo"]}],
    }
    ofertas = correr(cfg, enviar=False)
    # Demon's Crest: 40.000 ARS = 40 USD vs 95,50 loose -> 58% abajo -> oferta.
    # Mario Kart CIB: 1.317,50 USD vs 92,10 -> no es oferta. EarthBound sin stock. Figura excluida.
    assert [o.producto.nombre for o in ofertas] == ["Demon's Crest - Videojuego SNES"]
    assert round(ofertas[0].descuento, 2) == 0.58
    salida = capsys.readouterr().out
    assert "US$95,50" in salida and "58% por debajo" in salida

    # Segunda corrida: PriceCharting sale de la caché; en modo --sin-enviar no se marca como avisado.
    n_pc = sum("pricecharting" in u for u, _ in llamadas)
    correr(cfg, enviar=False)
    assert sum("pricecharting" in u for u, _ in llamadas) == n_pc


def test_no_repite_avisos(tmp_path):
    from retro_ofertas.servicios import BaseDatos
    db = BaseDatos(str(tmp_path / "d.sqlite3"))
    db.marcar_avisado("u", "t", "n", 40000, 40)
    assert db.ya_avisado("u", 40000)
    assert db.ya_avisado("u", 41000)
    assert not db.ya_avisado("u", 30000)  # bajó de precio: vuelve a avisar


def test_telegram(monkeypatch):
    import requests
    from retro_ofertas.servicios import Telegram
    enviados = []
    monkeypatch.setattr(requests.Session, "post", lambda self, url, data=None, **k: enviados.append((url, data)) or Resp())
    Telegram(requests.Session(), "TOKEN", "123").enviar("hola")
    assert enviados[0][0].endswith("/botTOKEN/sendMessage") and enviados[0][1]["chat_id"] == "123"


def test_lista(tmp_path):
    from retro_ofertas.lista import Lista
    from retro_ofertas.normalizar import normalizar
    l = Lista.cargar(str(Path(__file__).parents[1] / "lista.toml"))
    assert l.juego_conocido(normalizar("Super Mario 64 - N64").titulo)
    assert l.juego_conocido(normalizar("Final Fantasy VII Greatest Hits - PS1").titulo)
    assert not l.juego_conocido(normalizar("Bubsy - SNES").titulo)
    assert Lista.es_consola("Consola Super Nintendo completa en caja")
    assert Lista.es_consola("Sega Saturn Japonesa", "Consolas consolas")
    n = l.busqueda_consola(normalizar("Consola Nintendo 64 completa en caja"))
    assert n.titulo == "nintendo 64 system" and n.consola == "Nintendo 64" and n.estado == "cib"
    assert l.busqueda_consola(normalizar("Consola Playstation 2 Slim NTSC-J")).consola == "JP Playstation 2"
    assert l.plataforma_permitida("Nintendo 64") and l.plataforma_permitida("JP Playstation 2")
    assert l.plataforma_permitida("Playstation") and l.plataforma_permitida("GameBoy Advance")
    # Alcance 16/12: de N64 y PS1 para arriba.
    for vieja in ("Super Nintendo", "Super Famicom", "GameBoy", "GameBoy Color", "Virtual Boy"):
        assert not l.plataforma_permitida(vieja), vieja
    assert not l.plataforma_permitida("NES") and not l.plataforma_permitida("Sega Saturn")
    assert not l.plataforma_permitida(None)


def test_flujo_con_lista(tmp_path, monkeypatch):
    import requests
    consultas = []

    def falso_get(self, url, params=None, **kw):
        if "dolarapi" in url:
            return Resp(js={"venta": 1000})
        if "pricecharting" in url:
            consultas.append(params["q"])
            return Resp(leer("pc_busqueda.html") if "demon" in params["q"].lower() else "<html></html>")
        if params and params.get("page", 1) > 1:
            return Resp("<html></html>")
        return Resp(leer("tiendanube_listado.html"))

    monkeypatch.setattr(requests.Session, "get", falso_get)
    monkeypatch.setattr("time.sleep", lambda s: None)
    (tmp_path / "lista.toml").write_text('juegos = ["Demon\'s Crest"]\n')
    cfg = {
        "ofertas": {"umbral_descuento": 0.3, "min_valor_referencia_usd": 10, "min_similitud": 0.8},
        "cambio": {"tipo": "oficial"},
        "pricecharting": {"pausa_segundos": 0},
        "general": {"pausa_entre_paginas": 0, "base_de_datos": str(tmp_path / "db.sqlite3"),
                    "lista": str(tmp_path / "lista.toml")},
        "tiendas": [{"nombre": "T", "url": "https://tienda.test", "categorias": ["/videojuegos/snes/"]}],
    }
    ofertas = correr(cfg, enviar=False)
    assert len(ofertas) == 1
    assert all("demon" in q.lower() for q in consultas)  # Mario Kart y la figura no se buscaron


def test_novedades_diarias(tmp_path, monkeypatch):
    import requests
    listado = {"html": leer("tiendanube_listado.html")}
    enviados, consultas = [], []

    def falso_get(self, url, params=None, **kw):
        if "dolarapi" in url:
            return Resp(js={"venta": 1000})
        if "pricecharting" in url:
            consultas.append(params["q"])
            q = params["q"].lower()
            if "demon" in q:
                return Resp(leer("pc_busqueda.html"))
            if "mario kart" in q:
                return Resp(leer("pc_producto.html"))
            return Resp("<html></html>")
        if params and params.get("page", 1) > 1:
            return Resp("<html></html>")
        return Resp(listado["html"])

    monkeypatch.setattr(requests.Session, "get", falso_get)
    monkeypatch.setattr(requests.Session, "post", lambda self, url, data=None, **k: enviados.append(data["text"]) or Resp())
    monkeypatch.setattr("time.sleep", lambda s: None)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    cfg = {
        "ofertas": {"umbral_descuento": 0.3, "min_valor_referencia_usd": 10, "min_similitud": 0.8, "max_por_resumen": 10},
        "cambio": {"tipo": "oficial"},
        "pricecharting": {"pausa_segundos": 0},
        "general": {"pausa_entre_paginas": 0, "base_de_datos": str(tmp_path / "db.sqlite3"), "solo_novedades": True},
        "tiendas": [{"nombre": "T", "url": "https://tienda.test", "categorias": ["/videojuegos/snes/"]}],
    }
    # Día 1: primera corrida, analiza todo y manda resumen con Demon's Crest.
    correr(cfg, enviar=True)
    assert len(enviados) == 1 and "Top 1 mejores precios" in enviados[0] and "🆕" in enviados[0] and "Demon" in enviados[0]

    # Día 2: nada nuevo -> no manda nada y ni siquiera consulta PriceCharting.
    consultas.clear()
    correr(cfg, enviar=True, forzar=True)
    assert len(enviados) == 1 and consultas == []

    # Día 3: entra un Super Mario Kart barato -> solo se analiza ese y se avisa.
    listado["html"] = listado["html"].replace("</body>", """
    <div class="js-item-product" data-variants='[{"price_number":10000,"available":true}]'>
      <a class="item-link" href="/productos/smk-2/"></a><div class="js-item-name">Super Mario Kart - SNES</div></div></body>""")
    correr(cfg, enviar=True, forzar=True)
    assert len(enviados) == 2 and "Super Mario Kart - SNES" in enviados[1] and "Demon" not in enviados[1]
    assert all("mario kart" in q.lower() for q in consultas)  # (sale de la caché del día 1)
    # Sin forzar y con cada_dias = 4: no manda nada, solo actualiza el catálogo.
    cfg["general"].update({"cada_dias": 4, "actualizar_catalogo_diario": True})
    listado["html"] = listado["html"].replace("</body>", """
    <div class="js-item-product" data-variants='[{"price_number":5000,"available":true}]'>
      <a class="item-link" href="/productos/dc-2/"></a><div class="js-item-name">Demon's Crest - SNES</div></div></body>""")
    assert correr(cfg, enviar=True) == [] and len(enviados) == 2
    from retro_ofertas.servicios import BaseDatos
    assert any("dc-2" in f[3] for f in BaseDatos(cfg["general"]["base_de_datos"]).catalogo())


def test_consola_solo_modelo_base():
    from retro_ofertas.normalizar import Normalizado
    from retro_ofertas.pricecharting import Referencia, elegir
    n = Normalizado("playstation 2 console", "Playstation 2", "usa", "loose")
    especial = Referencia("PlayStation 2 Console [Astral Blue]", "Playstation 2", "u", 1492, None, None)
    base = Referencia("PlayStation 2 Console", "Playstation 2", "u", 90, None, None)
    assert elegir(n, [especial], 0.8, exacto=True) is None
    assert elegir(n, [especial, base], 0.8, exacto=True) is base


def test_chat_id_automatico(tmp_path, monkeypatch):
    import requests
    from retro_ofertas.servicios import BaseDatos, Telegram
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setattr(requests.Session, "get", lambda self, url, **k: Resp(js={"result": [{"message": {"chat": {"id": 777}, "text": "hola"}}]}))
    db = BaseDatos(str(tmp_path / "d.sqlite3"))
    tg = Telegram(requests.Session(), "T", None)
    tg.resolver_chat_id(db)
    assert tg.chat_id == "777" and db.kv_get("telegram_chat_id", 1) == "777"



def test_listado_empretienda():
    from retro_ofertas.tiendas import parsear_listado_empretienda
    html = (Path(__file__).parent / "fixtures" / "empretienda_listado.html").read_text()
    ps = parsear_listado_empretienda(html, "Evergames", "wii juegos fisicos")
    assert [(p.nombre, p.precio_ars, p.disponible) for p in ps] == [
        ("Trackmania Build To Race Juego Usado Original Nintendo Wii", 53300.0, True),
        ("Rampage World Tour Juego Usado Nintendo 64 USA", 45000.0, False),
    ]
    assert ps[0].url.endswith("/trackmania") and ps[0].pista_consola == "wii juegos fisicos"


def test_listado_tiendanube_variantes_vacias():
    html = """<div class="js-item-product" data-variants="[]">
      <a class="item-link" href="/productos/god-of-war/"></a><div class="js-item-name">God of War PS3 --- USADO</div>
      <span class="js-price-display">$22.000,00</span></div>"""
    ps, _ = parsear_listado_tiendanube(html, "https://coolgames.com.ar/", "Coolgames")
    assert len(ps) == 1 and ps[0].disponible and ps[0].precio_ars == 22000.0

def test_top_repite_avisadas_y_ordena(tmp_path, monkeypatch):
    """Modo top (config actual): las ofertas ya avisadas vuelven a entrar al top, sin 🆕, ordenadas por descuento."""
    import requests
    enviados = []

    def falso_get(self, url, params=None, **kw):
        if "dolarapi" in url:
            return Resp(js={"venta": 1000})
        if "pricecharting" in url:
            return Resp(leer("pc_busqueda.html") if "demon" in params["q"].lower() else "<html></html>")
        if params and params.get("page", 1) > 1:
            return Resp("<html></html>")
        return Resp(leer("tiendanube_listado.html"))

    monkeypatch.setattr(requests.Session, "get", falso_get)
    monkeypatch.setattr(requests.Session, "post", lambda self, url, data=None, **k: enviados.append(data["text"]) or Resp())
    monkeypatch.setattr("time.sleep", lambda s: None)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    cfg = {
        "ofertas": {"umbral_descuento": 0.15, "min_valor_referencia_usd": 10, "min_similitud": 0.8,
                    "max_por_resumen": 10, "repetir_avisadas": True},
        "cambio": {"tipo": "oficial"},
        "pricecharting": {"pausa_segundos": 0},
        "general": {"pausa_entre_paginas": 0, "base_de_datos": str(tmp_path / "db.sqlite3"),
                    "solo_novedades": False, "cada_dias": 2},
        "tiendas": [{"nombre": "T", "url": "https://tienda.test", "categorias": ["/videojuegos/snes/"]}],
    }
    correr(cfg, enviar=True)
    assert len(enviados) == 1 and "<b>1.</b> 🎮" in enviados[0] and "🆕" in enviados[0].split("\n", 2)[2]
    # Al día siguiente no toca (cada 2 días): no manda nada.
    correr(cfg, enviar=True)
    assert len(enviados) == 1
    # Forzado (o pasados 2 días): la misma oferta vuelve a salir en el top, ya sin 🆕.
    correr(cfg, enviar=True, forzar=True)
    assert len(enviados) == 2 and "Demon" in enviados[1] and "🆕" not in enviados[1].split("\n", 2)[2]


def test_sin_umbral_muestra_por_encima():
    from retro_ofertas.__main__ import evaluar, mensaje
    from retro_ofertas.pricecharting import Referencia
    from retro_ofertas.tiendas import Producto
    o = evaluar(Producto("T", "Metroid Prime - GC", "https://x", 90000), Referencia("Metroid Prime", "Gamecube", "u", 40, 60, 200),
                "loose", 1500, {"min_valor_referencia_usd": 10})
    assert o is not None and "50% por encima" in mensaje(o, 1500, "oficial", puesto=3)
    assert evaluar(o.producto, o.ref, "loose", 1500, {"min_valor_referencia_usd": 10, "umbral_descuento": 0.3}) is None


def test_mensaje_traerlo_saldria():
    from retro_ofertas.__main__ import evaluar, mensaje
    from retro_ofertas.pricecharting import Referencia
    from retro_ofertas.tiendas import Producto
    o = evaluar(Producto("T", "Metroid Prime - GC", "https://x", 90000), Referencia("Metroid Prime", "Gamecube", "u", 40, 60, 200),
                "loose", 1500, {"min_valor_referencia_usd": 10})
    # (40 + 20 de envío) × 1,21 × 1500 = 108.900
    assert "✈️ Traerlo saldría ≈ $108.900 (con envío e IVA)" in mensaje(o, 1500, "oficial", importacion={"envio_usd": 20, "iva": 0.21})
    assert "Traerlo" not in mensaje(o, 1500, "oficial")
