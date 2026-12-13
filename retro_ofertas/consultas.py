"""Responde consultas por Telegram: le mandás el nombre de un juego y te devuelve los precios en las tiendas.

Se corre cada pocos minutos (python -m retro_ofertas --consultas). Busca en el catálogo guardado en la
última lectura de las tiendas, así que no vuelve a recorrerlas.
"""
from __future__ import annotations

import html
import logging
import time
from difflib import SequenceMatcher

from .normalizar import normalizar, simplificar
from .pricecharting import PriceCharting
from .servicios import BaseDatos, Telegram, cotizacion
from .tiendas import sesion

log = logging.getLogger(__name__)

AYUDA = (
    "🎮 Mandame el nombre de un juego o consola y te digo en qué tiendas está y a cuánto.\n"
    "Ejemplos: <i>chrono trigger</i>, <i>zelda ocarina</i>, <i>pokemon red</i>, <i>consola ps2</i>"
)

MAX_RESULTADOS = 12


def num(x: float, dec: int = 0) -> str:
    return f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def buscar_en_catalogo(consulta: str, catalogo: list[tuple]) -> list[tuple]:
    """Devuelve los productos (tienda, nombre, precio, url, actualizado) que coinciden, del más barato al más caro."""
    q = simplificar(consulta)
    palabras = set(q.split())
    if not palabras:
        return []
    encontrados = []
    for fila in catalogo:
        nombre = simplificar(fila[1])
        pn = set(nombre.split())
        # Coincide si todas las palabras de la consulta están en el nombre, o si se parecen mucho
        # (para tolerar errores de tipeo: "crono trigger").
        if palabras <= pn or SequenceMatcher(None, q, normalizar(fila[1]).titulo).ratio() >= 0.85:
            encontrados.append(fila)
    return sorted(encontrados, key=lambda f: f[2])


def respuesta(consulta: str, resultados: list[tuple], dolar: float, ref_txt: str | None) -> str:
    e = html.escape
    if not resultados:
        return (f"🔍 No encontré <b>{e(consulta)}</b> en ninguna de las tiendas.\n"
                "Probá con menos palabras (por ejemplo solo <i>ocarina</i>).")
    tiendas = sorted({r[0] for r in resultados})
    lineas = [f"🔍 <b>{e(consulta)}</b>: {len(resultados)} resultado(s) en {', '.join(map(e, tiendas))}"]
    if ref_txt:
        lineas.append(ref_txt)
    lineas.append("")
    for tienda, nombre, precio, url, _ in resultados[:MAX_RESULTADOS]:
        lineas.append(f'• <a href="{e(url)}">{e(nombre)}</a>\n   {e(tienda)}: ${num(precio)} (≈ US${num(precio / dolar, 2)})')
    if len(resultados) > MAX_RESULTADOS:
        lineas.append(f"\n…y {len(resultados) - MAX_RESULTADOS} más. Probá una búsqueda más precisa.")
    antiguedad = (time.time() - min(r[4] for r in resultados)) / 86400
    if antiguedad >= 1:
        lineas.append(f"\n<i>Precios de hace {antiguedad:.0f} día(s).</i>")
    return "\n".join(lineas)


def referencia_pc(pc: PriceCharting, db: BaseDatos, nombre: str, min_similitud: float) -> str | None:
    """Precio de PriceCharting del resultado más barato, si se puede identificar (usa la caché)."""
    n = normalizar(nombre)
    if not n.consola or not n.titulo:
        return None
    clave = f"{n.titulo}|{n.consola}|"
    hay, ref = db.cache_get(clave, 7)
    if not hay:
        try:
            ref = pc.referencia(n, min_similitud)
        except Exception as ex:  # noqa: BLE001
            log.warning("PriceCharting falló: %s", ex)
            return None
        db.cache_set(clave, ref)
    if not ref:
        return None
    partes = [f"{t} US${num(v, 2)}" for t, v in (("suelto", ref.loose), ("completo", ref.cib), ("nuevo", ref.new)) if v]
    return f"📈 PriceCharting ({html.escape(ref.nombre)} [{html.escape(ref.consola)}]): " + " · ".join(partes)


def responder_consultas(cfg: dict) -> int:
    gen = cfg.get("general", {})
    s = sesion()
    db = BaseDatos(gen.get("base_de_datos", "ofertas.sqlite3"))
    tg = Telegram(s)
    try:
        tg.resolver_chat_id(db)
    except RuntimeError as ex:
        log.warning("%s", ex)
    if not tg.configurado:
        raise SystemExit("Falta TELEGRAM_BOT_TOKEN")

    offset = int(db.kv_get("telegram_offset", 36500) or 0)
    r = s.get(f"https://api.telegram.org/bot{tg.token}/getUpdates",
              params={"offset": offset + 1 if offset else None, "timeout": 0}, timeout=30)
    if r.status_code == 409:
        log.info("El bot ya responde desde Cloudflare (webhook activo): no hay nada que hacer acá.")
        return 0
    r.raise_for_status()
    updates = r.json().get("result", [])
    if not updates:
        log.info("Sin consultas nuevas")
        return 0

    catalogo = db.catalogo()
    dolar = None
    pc = PriceCharting(s, pausa=float(cfg.get("pricecharting", {}).get("pausa_segundos", 2.0)))
    respondidas = 0
    for u in updates:
        db.kv_set("telegram_offset", str(u["update_id"]))
        msg = u.get("message") or {}
        texto = (msg.get("text") or "").strip()
        # Solo se responde al dueño del bot.
        if not texto or str(msg.get("chat", {}).get("id")) != str(tg.chat_id):
            continue
        if texto.startswith("/start") or texto.startswith("/ayuda") or texto.lower() in {"hola", "ayuda"}:
            tg.enviar(AYUDA)
            continue
        comando = texto.split(maxsplit=1)
        consulta = comando[1] if texto.startswith(("/buscar", "/juego", "/consola")) and len(comando) > 1 else texto.lstrip("/")
        if dolar is None:
            dolar = cotizacion(s, cfg["cambio"].get("tipo", "oficial"), cfg["cambio"].get("valor_fijo"))
        resultados = buscar_en_catalogo(consulta, catalogo)
        ref = referencia_pc(pc, db, resultados[0][1], float(cfg["ofertas"].get("min_similitud", 0.8))) if resultados else None
        tg.enviar(respuesta(consulta, resultados, dolar, ref))
        respondidas += 1
    log.info("Consultas respondidas: %d", respondidas)
    return respondidas
