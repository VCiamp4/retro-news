"""Juegos fuera de la lista: --completar les busca precio y después entran en el análisis y en el catálogo."""
import json

import requests

from retro_ofertas.__main__ import correr
from retro_ofertas.cobertura import completar_referencias, pendientes
from retro_ofertas.exportar import exportar_catalogo
from retro_ofertas.lista import Lista
from retro_ofertas.pricecharting import PriceCharting
from retro_ofertas.servicios import BaseDatos
from tests.test_flujo import Resp, leer


def test_completar_y_analizar_juegos_fuera_de_la_lista(tmp_path, monkeypatch):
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
    (tmp_path / "lista.toml").write_text('plataformas = ["Super Nintendo"]\njuegos = []\n')
    db_ruta = str(tmp_path / "db.sqlite3")
    cfg = {
        "ofertas": {"umbral_descuento": 0.3, "min_valor_referencia_usd": 10, "min_similitud": 0.8},
        "cambio": {"tipo": "oficial"},
        "pricecharting": {"pausa_segundos": 0},
        "general": {"pausa_entre_paginas": 0, "base_de_datos": db_ruta, "lista": str(tmp_path / "lista.toml"),
                    "solo_novedades": False},
        "tiendas": [{"nombre": "T", "url": "https://tienda.test", "categorias": ["/videojuegos/snes/"], "excluir": ["amiibo"]}],
    }
    # Sin precio buscado, un juego fuera de la lista no se analiza ni se consulta.
    assert correr(cfg, enviar=False) == []
    assert consultas == []

    db = BaseDatos(db_ruta)
    lista = Lista.cargar(str(tmp_path / "lista.toml"))
    # Demon's Crest y Super Mario Kart (la figura se excluye; EarthBound está sin stock).
    assert {n.titulo for _, n, _ in pendientes(db, lista, 14)} == {"demon s crest", "super mario kart"}
    assert completar_referencias(db, PriceCharting(requests.Session(), pausa=0), lista, maximo=1) == 1
    assert len(pendientes(db, lista, 14)) == 1  # de a pocos por corrida: quedó uno para la próxima
    assert consultas[0].lower().startswith("super mario kart")  # el más caro primero
    completar_referencias(db, PriceCharting(requests.Session(), pausa=0), lista, maximo=10)
    assert pendientes(db, lista, 14) == []

    # Con el precio en caché, el juego entra en el análisis sin volver a consultar PriceCharting.
    antes = len(consultas)
    ofertas = correr(cfg, enviar=False)
    assert [o.producto.nombre for o in ofertas] == ["Demon's Crest - Videojuego SNES"]
    assert len(consultas) == antes

    # Y el catálogo del bot lo lleva, con los datos para calcular "traerlo saldría".
    exportar_catalogo(db, 1000, str(tmp_path / "cat.json"), lista, {"envio_usd": 20, "iva": 0.21})
    cat = json.loads((tmp_path / "cat.json").read_text())
    assert cat["importar"] == {"envio_usd": 20.0, "iva": 0.21}
    demon = next(p for p in cat["productos"] if "Demon" in p["n"])
    assert demon["pc"]["l"] == 95.5
