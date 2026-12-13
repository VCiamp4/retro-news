import time

from retro_ofertas.consultas import buscar_en_catalogo, respuesta, responder_consultas
from retro_ofertas.servicios import BaseDatos
from retro_ofertas.tiendas import Producto

CAT = [
    ("Goraku", "Chrono Trigger", 300000, "https://g/ct", time.time()),
    ("Game On Retro", "Chrono Trigger - Videojuego SNES", 250000, "https://go/ct", time.time()),
    ("Akiba", "Chrono Cross Americano PS1", 90000, "https://a/cc", time.time()),
]


def test_buscar():
    r = buscar_en_catalogo("chrono trigger", CAT)
    assert [x[0] for x in r] == ["Game On Retro", "Goraku"]  # del más barato al más caro
    assert len(buscar_en_catalogo("crono trigger", CAT)) >= 1  # tolera errores de tipeo
    assert buscar_en_catalogo("zelda", CAT) == []


def test_respuesta():
    txt = respuesta("chrono trigger", buscar_en_catalogo("chrono trigger", CAT), 1000, None)
    assert "2 resultado(s)" in txt and "$250.000" in txt and "US$250,00" in txt
    assert "No encontré" in respuesta("zelda", [], 1000, None)


def test_responder_consultas(tmp_path, monkeypatch):
    import requests
    from tests.test_flujo import Resp
    db_path = str(tmp_path / "db.sqlite3")
    db = BaseDatos(db_path)
    db.guardar_catalogo("Goraku", [Producto("Goraku", "Chrono Trigger", "https://g/ct", 300000)])
    db.kv_set("telegram_chat_id", "42")
    enviados = []

    def falso_get(self, url, params=None, **k):
        if "getUpdates" in url:
            if params and params.get("offset") == 11:
                return Resp(js={"result": []})
            return Resp(js={"result": [
                {"update_id": 9, "message": {"chat": {"id": 99}, "text": "chrono trigger"}},  # otro usuario: se ignora
                {"update_id": 10, "message": {"chat": {"id": 42}, "text": "chrono trigger"}},
            ]})
        if "dolarapi" in url:
            return Resp(js={"venta": 1000})
        return Resp("<html></html>")  # PriceCharting sin resultados

    monkeypatch.setattr(requests.Session, "get", falso_get)
    monkeypatch.setattr(requests.Session, "post", lambda self, url, data=None, **k: enviados.append(data) or Resp())
    monkeypatch.setattr("time.sleep", lambda s: None)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    cfg = {"general": {"base_de_datos": db_path}, "cambio": {"tipo": "oficial"},
           "ofertas": {"min_similitud": 0.8}, "pricecharting": {"pausa_segundos": 0}}
    assert responder_consultas(cfg) == 1
    assert len(enviados) == 1 and enviados[0]["chat_id"] == "42" and "Goraku" in enviados[0]["text"]
    assert responder_consultas(cfg) == 0  # ya respondida: no repite


def test_exportar(tmp_path):
    import json
    from retro_ofertas.exportar import exportar_catalogo
    from retro_ofertas.normalizar import normalizar
    from retro_ofertas.pricecharting import Referencia
    db = BaseDatos(str(tmp_path / "d.sqlite3"))
    db.guardar_catalogo("Goraku", [Producto("Goraku", "Chrono Trigger - SNES", "https://g/ct", 300000)])
    n = normalizar("Chrono Trigger - SNES")
    db.cache_set(f"{n.titulo}|{n.consola}|", Referencia("Chrono Trigger", "Super Nintendo", "u", 200, 400, 900))
    assert exportar_catalogo(db, 1500, str(tmp_path / "c.json")) == 1
    d = json.load(open(tmp_path / "c.json"))
    assert d["dolar"] == 1500 and d["productos"][0]["pc"]["l"] == 200 and d["productos"][0]["p"] == 300000
    assert d["productos"][0]["c"] == "Super Nintendo" and "h" not in d["productos"][0]


def test_exportar_con_categoria(tmp_path):
    """Goraku no pone la consola en el nombre: sale de la categoría. Las consolas se marcan con h=1."""
    import json
    from retro_ofertas.exportar import exportar_catalogo
    from retro_ofertas.pricecharting import Referencia
    db = BaseDatos(str(tmp_path / "d.sqlite3"))
    db.guardar_catalogo("Goraku", [
        Producto("Goraku", "Majora's Mask", "https://g/mm", 90000, pista_consola="Nintendo 64 nintendo 64"),
        Producto("Goraku", "Playstation 2 Slim Blanca", "https://g/ps2", 420000, pista_consola="Consolas consolas"),
        Producto("Akiba", "Persona 3 FES Japonés PS2 CIB", "https://a/p3", 100000, pista_consola="PlayStation 2"),
    ])
    db.cache_set("majora s mask|Nintendo 64|", Referencia("Majora's Mask", "Nintendo 64", "u", 40, 90, 300))
    exportar_catalogo(db, 1500, str(tmp_path / "c.json"))
    p = {x["u"]: x for x in json.load(open(tmp_path / "c.json"))["productos"]}
    assert p["https://g/mm"]["c"] == "Nintendo 64" and p["https://g/mm"]["pc"]["cib"] == 90
    assert "e" not in p["https://g/mm"]  # la tienda no dice el estado
    assert p["https://g/ps2"]["h"] == 1 and p["https://g/ps2"]["c"] == "Playstation 2"
    assert p["https://a/p3"]["e"] == "cib" and p["https://a/p3"]["r"] == "jp"
