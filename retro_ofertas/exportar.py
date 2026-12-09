"""Exporta el catálogo de las tiendas a JSON para el bot de Cloudflare (respuestas al instante)."""
from __future__ import annotations

import json
import time

from .normalizar import normalizar
from .servicios import BaseDatos


def exportar_catalogo(db: BaseDatos, dolar: float, ruta: str) -> int:
    productos = []
    for tienda, nombre, precio, url, _ in db.catalogo():
        item = {"t": tienda, "n": nombre, "p": round(precio), "u": url}
        # Precio de PriceCharting si ya se buscó antes (no hace consultas nuevas).
        n = normalizar(nombre)
        for sufijo in ("", "exacto"):
            hay, ref = db.cache_get(f"{n.titulo}|{n.consola}|{sufijo}", 30)
            if hay and ref:
                item["pc"] = {"n": ref.nombre, "c": ref.consola, "l": ref.loose, "cib": ref.cib, "new": ref.new}
                break
        productos.append(item)
    datos = {"generado": int(time.time()), "dolar": dolar, "productos": productos}
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))
    return len(productos)
