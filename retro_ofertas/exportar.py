"""Exporta el catálogo de las tiendas a JSON para el bot de Cloudflare (respuestas al instante).

Cada producto lleva:
  t tienda · n nombre · p precio ARS · u link
  c consola (p. ej. "Playstation 2"), si se pudo detectar por el nombre o la categoría de la tienda
  h 1 si es una consola (hardware) y no un juego
  e estado ("loose", "cib", "new") solo si la tienda lo aclara
  r región ("jp" o "pal") solo si la tienda lo aclara
  pc precio de PriceCharting, si ya se buscó antes (no hace consultas nuevas)
"""
from __future__ import annotations

import json
import time

from .lista import PREFIJO_REGION, Lista
from .normalizar import _menciona_estado, detectar_region, normalizar
from .pricecharting import sigue_valida
from .servicios import BaseDatos


def _referencia(db: BaseDatos, nombre: str, n, es_consola: bool, lista: Lista | None):
    if es_consola:
        # Consolas: solo el modelo base de la lista (las variantes y modificadas no se comparan).
        nc = lista.busqueda_consola(n, nombre) if lista else None
        if not nc:
            return None
        hay, ref = db.cache_get(f"{nc.titulo}|{nc.consola}|exacto", 30)
        return ref if hay else None
    viejo = normalizar(nombre)  # el análisis diario a veces no tiene la categoría
    for m in (n, viejo):
        hay, ref = db.cache_get(f"{m.titulo}|{m.consola}|", 30)
        # La caché puede tener matches hechos con reglas anteriores: se revalidan con las actuales.
        if hay and ref and sigue_valida(m, ref):
            return ref
    return None


def exportar_catalogo(db: BaseDatos, dolar: float, ruta: str, lista: Lista | None = None,
                      importacion: dict | None = None) -> int:
    productos = []
    for tienda, nombre, precio, url, pista in db.catalogo_con_pista():
        ficha = db.kv_get(f"ficha|{url}", 30) or ""
        n = normalizar(nombre, pista, ficha)
        es_consola = Lista.es_consola(nombre, pista)
        item = {"t": tienda, "n": nombre, "p": round(precio), "u": url}
        if n.consola:
            item["c"] = PREFIJO_REGION.sub("", n.consola)
        if es_consola:
            item["h"] = 1
        if _menciona_estado(nombre) or ficha:
            item["e"] = n.estado
        if detectar_region(nombre) or (ficha and detectar_region(ficha)):
            if n.region != "usa":
                item["r"] = n.region
        ref = _referencia(db, nombre, n, es_consola, lista)
        if ref:
            item["pc"] = {"n": ref.nombre, "c": ref.consola, "l": ref.loose, "cib": ref.cib, "new": ref.new}
        productos.append(item)
    datos = {"generado": int(time.time()), "dolar": dolar, "productos": productos}
    if importacion:  # para que el bot calcule "traerlo saldría"
        datos["importar"] = {"envio_usd": float(importacion.get("envio_usd", 20)), "iva": float(importacion.get("iva", 0.21))}
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))
    return len(productos)
