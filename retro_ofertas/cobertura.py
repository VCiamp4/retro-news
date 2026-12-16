"""Completa precios de PriceCharting para los juegos del alcance que no están en la lista.

La corrida diaria solo busca los juegos de lista.toml; acá se busca el resto de los juegos de las
plataformas permitidas, de a pocos por corrida (PriceCharting se consulta despacio), y se guardan en la
misma caché. Así el bot y el top 10 tienen precio internacional para casi todo el catálogo.
"""
from __future__ import annotations

import logging

from .lista import Lista
from .normalizar import normalizar
from .pricecharting import PriceCharting
from .servicios import BaseDatos

log = logging.getLogger(__name__)


def pendientes(db: BaseDatos, lista: Lista | None, max_dias: float) -> list:
    """Juegos (no consolas) del alcance sin precio en caché o con precio viejo, más caros primero, sin repetir."""
    vistos, out = set(), []
    for _tienda, nombre, precio, url, pista in sorted(db.catalogo_con_pista(), key=lambda f: -f[2]):
        if Lista.es_consola(nombre, pista):
            continue
        ficha = db.kv_get(f"ficha|{url}", 30) or ""
        n = normalizar(nombre, pista, ficha)
        if not n.titulo or not n.consola or (lista and not lista.plataforma_permitida(n.consola)):
            continue
        clave = f"{n.titulo}|{n.consola}|"
        if clave in vistos:
            continue
        vistos.add(clave)
        hay, _ = db.cache_get(clave, max_dias)
        if not hay:
            out.append((clave, n, nombre))
    return out


def completar_referencias(db: BaseDatos, pc: PriceCharting, lista: Lista | None, maximo: int,
                          max_dias: float = 14, min_similitud: float = 0.8) -> int:
    faltan = pendientes(db, lista, max_dias)
    log.info("PriceCharting: %d juegos del alcance sin precio; busco hasta %d", len(faltan), maximo)
    hechos = encontrados = 0
    for clave, n, nombre in faltan[:maximo]:
        try:
            ref = pc.referencia(n, min_similitud)
        except Exception as ex:  # noqa: BLE001  si PriceCharting corta, seguimos en la próxima corrida
            log.warning("PriceCharting falló para %r: %s", nombre, ex)
            if hechos == 0 or "429" in str(ex):
                break
            continue
        db.cache_set(clave, ref)
        hechos += 1
        encontrados += ref is not None
    log.info("PriceCharting: %d buscados, %d con precio, quedan %d", hechos, encontrados, len(faltan) - hechos)
    return hechos
