"""Punto de entrada: python -m retro_ofertas [--config config.toml] [--sin-enviar] [--tienda NOMBRE]"""
from __future__ import annotations

import argparse
import html
import logging
import re
import sys
import time

import requests
import tomllib
from dataclasses import dataclass

from .lista import Lista
from .normalizar import normalizar
from .pricecharting import PriceCharting, Referencia, sigue_valida
from .servicios import BaseDatos, Telegram, cotizacion
from .tiendas import Producto, scrapear, sesion, texto_ficha_tiendanube

log = logging.getLogger("retro_ofertas")

ESTADO_TXT = {"loose": "suelto", "cib": "completo (CIB)", "new": "nuevo/sellado"}


@dataclass
class Oferta:
    producto: Producto
    ref: Referencia
    estado: str
    precio_usd: float
    ref_usd: float
    es_consola: bool = False
    nueva: bool = True   # False si ya salió en un resumen anterior al mismo precio

    @property
    def descuento(self) -> float:
        return 1 - self.precio_usd / self.ref_usd


def evaluar(p: Producto, ref: Referencia | None, estado: str, dolar: float, cfg: dict) -> Oferta | None:
    if ref is None or not p.disponible:
        return None
    ref_usd = ref.precio(estado) or (ref.loose if estado != "loose" else None)
    if not ref_usd or ref_usd < cfg["min_valor_referencia_usd"]:
        return None
    precio_usd = p.precio_ars / dolar
    oferta = Oferta(p, ref, estado, precio_usd, ref_usd)
    umbral = cfg.get("umbral_descuento")  # sin umbral: entra todo y el top se queda con los de mejor relación
    return oferta if umbral is None or oferta.descuento >= umbral else None


def num(x: float, dec: int = 0) -> str:
    """Formato argentino: 1.317.500 / 95,50"""
    return f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def costo_importar_ars(ref_usd: float, dolar: float, importacion: dict) -> float:
    """Traerlo de afuera: (precio PriceCharting + envío) × IVA, al dólar del config."""
    return (ref_usd + float(importacion.get("envio_usd", 20))) * (1 + float(importacion.get("iva", 0.21))) * dolar


def mensaje(o: Oferta, dolar: float, tipo: str, sospechoso: float = 0.85, puesto: int | None = None,
            importacion: dict | None = None) -> str:
    e = html.escape
    icono = "🕹️" if o.es_consola else "🎮"
    return (
        (f"<b>{puesto}.</b> " if puesto else "")
        + f"{icono} <b>{e(o.producto.nombre)}</b>" + (" 🆕" if o.nueva else "") + "\n"
        f"🏪 {e(o.producto.tienda)}: ${num(o.producto.precio_ars)} ARS ≈ US${num(o.precio_usd, 2)}\n"
        f"📈 PriceCharting ({ESTADO_TXT[o.estado]}): US${num(o.ref_usd, 2)} · {e(o.ref.nombre)} [{e(o.ref.consola)}]\n"
        + (f"💸 {o.descuento:.0%} por debajo" if o.descuento >= 0.005 else
           f"↗️ {-o.descuento:.0%} por encima" if o.descuento <= -0.005 else "⚖️ igual")
        + f" de PriceCharting (dólar {tipo} ${num(dolar)})\n"
        + (f"✈️ Traerlo saldría ≈ ${num(costo_importar_ars(o.ref_usd, dolar, importacion))} (con envío e IVA)\n"
           if importacion else "")
        + ("⚠️ Precio muy bajo: revisá que no sea repro, solo manual o un error\n"
           if o.descuento >= float(sospechoso) else "")
        + f'<a href="{e(o.producto.url)}">Ver en la tienda</a> · <a href="{e(o.ref.url)}">Ver en PriceCharting</a>'
    )


def leer_ficha(db: BaseDatos, s, url: str, pausa: float) -> str:
    """Descripción de la ficha del producto, con caché de 7 días."""
    import time
    texto = db.kv_get(f"ficha|{url}", 7)
    if texto is None:
        try:
            r = s.get(url, timeout=30)
            r.raise_for_status()
            texto = texto_ficha_tiendanube(r.text)
        except Exception as ex:  # noqa: BLE001
            log.warning("No pude leer la ficha %s: %s", url, ex)
            return ""
        db.kv_set(f"ficha|{url}", texto)
        time.sleep(pausa)
    return texto


def resumen(ofertas: list[Oferta], dolar: float, tipo: str, max_items: int,
            importacion: dict | None = None) -> list[str]:
    """Arma el mensaje diario (partido en trozos de menos de 4.000 caracteres, el límite de Telegram)."""
    if not ofertas:
        return []
    mejores = sorted(ofertas, key=lambda o: o.descuento, reverse=True)[:max_items]
    consolas = sum(o.es_consola for o in mejores)
    encabezado = (f"🏆 <b>Top {len(mejores)} mejores precios retro</b> "
                  f"({len(mejores) - consolas} juego(s) y {consolas} consola(s), los de mejor precio vs PriceCharting "
                  f"entre {len(ofertas)} analizados)\n"
                  f"Dólar {tipo} ${num(dolar)} · 🆕 = no estaba en el resumen anterior")
    trozos, actual = [], encabezado
    for i, o in enumerate(mejores, 1):
        bloque = mensaje(o, dolar, tipo, puesto=i, importacion=importacion)
        if len(actual) + len(bloque) + 2 > 4000:
            trozos.append(actual)
            actual = bloque
        else:
            actual += "\n\n" + bloque
    trozos.append(actual)
    return trozos


def correr(cfg: dict, enviar: bool, solo_tienda: str | None = None, forzar: bool = False) -> list[Oferta]:
    s = sesion()
    gen, ofer_cfg, cambio, pc_cfg = cfg.get("general", {}), cfg["ofertas"], cfg["cambio"], cfg["pricecharting"]
    db = BaseDatos(gen.get("base_de_datos", "ofertas.sqlite3"))
    pc = PriceCharting(s, pausa=float(pc_cfg.get("pausa_segundos", 2.0)))
    tg = Telegram(s)
    if enviar:
        tg.resolver_chat_id(db)
        if not tg.configurado:
            sys.exit("Falta TELEGRAM_BOT_TOKEN (o usá --sin-enviar).")
    pausa = float(gen.get("pausa_entre_paginas", 1.0))
    solo_novedades = bool(gen.get("solo_novedades", True))
    tipo = cambio.get("tipo", "oficial")

    # El resumen sale cada `cada_dias` días (la tarea corre todos los días y los demás días no manda nada).
    cada_dias = float(gen.get("cada_dias", 1))
    ultimo = db.kv_get("ultimo_resumen", 36500)
    resumir = forzar or not enviar or ultimo is None or time.time() - float(ultimo) >= (cada_dias - 0.1) * 86400
    if not resumir:
        faltan = cada_dias - (time.time() - float(ultimo)) / 86400
        if not gen.get("actualizar_catalogo_diario"):
            log.info("Hoy no toca resumen (faltan %.1f días). Nada que hacer.", faltan)
            return []
        log.info("Hoy no toca resumen (faltan %.1f días): solo actualizo el catálogo.", faltan)

    dolar = cotizacion(s, tipo, cambio.get("valor_fijo"))
    log.info("Dólar %s: $%.2f", tipo, dolar)

    lista = Lista.cargar(gen["lista"]) if gen.get("lista") else None  # ruta ya resuelta en main()
    if lista:
        log.info("Analizando solo la lista: %d juegos y %d consolas", len(lista.juegos), len(lista.consolas))

    ofertas: list[Oferta] = []
    pc_fallos_seguidos = 0  # si PriceCharting bloquea (403), dejar de insistir y usar solo la caché
    for tienda in cfg.get("tiendas", []):
        if solo_tienda and solo_tienda.lower() not in tienda["nombre"].lower():
            continue
        tienda = {**tienda, "excluir": list(tienda.get("excluir", [])) + list(gen.get("excluir_siempre", []))}
        try:
            productos = scrapear(tienda, s, pausa)
        except Exception as ex:  # noqa: BLE001  una tienda caída no frena al resto
            log.error("Falló %s: %s", tienda["nombre"], ex)
            if isinstance(ex, requests.ConnectionError):
                import socket
                from urllib.parse import urlparse
                host = urlparse(tienda["url"]).hostname
                try:
                    ips = sorted({a[4][0] for a in socket.getaddrinfo(host, 443)})
                except OSError as e:
                    ips = [f"DNS falló: {e}"]
                log.error("  %s resuelve a: %s", host, ", ".join(ips))
            continue
        db.guardar_catalogo(tienda["nombre"], productos)
        if not resumir:
            log.info("%s: catálogo actualizado (%d productos)", tienda["nombre"], len(productos))
            continue
        primera_vez = not db.tienda_conocida(tienda["nombre"])
        novedades = 0

        for p in productos:
            if not p.disponible:
                continue
            # Novedad = producto que no estaba en la corrida anterior, o que bajó de precio.
            # La primera vez que se ve una tienda se analiza todo su catálogo (resumen inicial).
            anterior = db.precio_visto(p.url)
            es_novedad = anterior is None or p.precio_ars < anterior * 0.99
            if enviar:
                db.marcar_visto(p.url, p.tienda, p.precio_ars)
            if solo_novedades and not primera_vez and not es_novedad:
                continue
            novedades += es_novedad

            if tienda.get("leer_ficha") and (not lista or Lista.es_consola(p.nombre, p.pista_consola)
                                             or lista.juego_conocido(normalizar(p.nombre).titulo)):
                p.descripcion = leer_ficha(db, s, p.url, pausa)
            n = normalizar(p.nombre, p.pista_consola, p.descripcion)
            es_consola = False
            if lista:
                if not lista.plataforma_permitida(n.consola):
                    continue
                if Lista.es_consola(p.nombre, p.pista_consola):
                    es_consola = True
                    n = lista.busqueda_consola(n, p.nombre)
                elif not lista.juego_conocido(n.titulo):
                    # Fuera de la lista: solo si ya tiene precio buscado por --completar (no se consulta acá).
                    hay, ref = db.cache_get(f"{n.titulo}|{n.consola}|", float(pc_cfg.get("completar_cache_dias", 14)))
                    if not (hay and ref and sigue_valida(n, ref)):
                        continue
                if n is None:
                    continue
            clave = f"{n.titulo}|{n.consola}|{'exacto' if es_consola else ''}"
            hay, ref = db.cache_get(clave, float(pc_cfg.get("cache_dias", 3)))
            if not hay:
                if pc_fallos_seguidos >= 5:
                    continue
                try:
                    ref = pc.referencia(n, float(ofer_cfg.get("min_similitud", 0.8)), exacto=es_consola)
                except Exception as ex:  # noqa: BLE001
                    pc_fallos_seguidos += 1
                    log.warning("PriceCharting falló para %r: %s", p.nombre, ex)
                    if pc_fallos_seguidos == 5:
                        log.error("PriceCharting falló 5 veces seguidas: el resto de la corrida usa solo la caché.")
                    continue
                pc_fallos_seguidos = 0
                db.cache_set(clave, ref)
            if ref is None:
                log.debug("Sin match: %r -> %s", p.nombre, clave)
                continue
            o = evaluar(p, ref, n.estado, dolar, ofer_cfg)
            if o:
                o.es_consola = es_consola or Lista.es_consola(p.nombre, p.pista_consola)
                o.nueva = not db.ya_avisado(p.url, p.precio_ars)
                # Modo top: las ofertas ya avisadas vuelven a competir por el top (marcadas sin 🆕).
                if o.nueva or ofer_cfg.get("repetir_avisadas"):
                    ofertas.append(o)
        log.info("%s: %d productos, %s", tienda["nombre"], len(productos),
                 "primera corrida (se analizó todo)" if primera_vez else f"{novedades} novedades")

    if not resumir:
        return []
    max_items = len(ofertas) if not enviar else int(ofer_cfg.get("max_por_resumen", 15))
    trozos = resumen(ofertas, dolar, tipo, max_items, cfg.get("importacion"))
    if enviar:
        db.kv_set("ultimo_resumen", str(time.time()))
        for t in trozos:
            tg.enviar(t)
        if not trozos and gen.get("avisar_si_no_hay"):
            tg.enviar("🕘 Esta vez no aparecieron buenos precios en las tiendas.")
        mostradas = sorted(ofertas, key=lambda o: o.descuento, reverse=True)[:int(ofer_cfg.get("max_por_resumen", 15))]
        for o in mostradas:
            db.marcar_avisado(o.producto.url, o.producto.tienda, o.producto.nombre, o.producto.precio_ars, o.precio_usd)
    else:
        for t in trozos:
            print(re.sub(r"</?b>", "", t), end="\n\n")
    log.info("Ofertas encontradas: %d", len(ofertas))
    return ofertas


def main(argv=None):
    ap = argparse.ArgumentParser(description="Busca juegos retro baratos vs PriceCharting y avisa por Telegram.")
    ap.add_argument("--config", default="config.toml")
    ap.add_argument("--sin-enviar", action="store_true", help="Muestra las ofertas en pantalla, sin Telegram")
    ap.add_argument("--tienda", help="Correr solo la tienda cuyo nombre contenga este texto")
    ap.add_argument("--forzar", action="store_true", help="Mandar el resumen aunque no hayan pasado los días configurados")
    ap.add_argument("--exportar", metavar="ARCHIVO", help="Guardar el catálogo en JSON (para el bot de Cloudflare) y salir")
    ap.add_argument("--consultas", action="store_true", help="Responder las consultas que le mandaron al bot y salir")
    ap.add_argument("--completar", action="store_true",
                    help="Buscar en PriceCharting juegos del alcance que no están en la lista (de a pocos) y salir")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    with open(a.config, "rb") as f:
        cfg = tomllib.load(f)
    # Rutas relativas (lista, base de datos) se toman desde la carpeta del config.
    import os
    carpeta = os.path.dirname(os.path.abspath(a.config))
    gen = cfg.setdefault("general", {})
    for k in ("lista", "base_de_datos"):
        if gen.get(k) and not os.path.isabs(gen[k]):
            gen[k] = os.path.join(carpeta, gen[k])
    if a.exportar:
        from .exportar import exportar_catalogo
        from .servicios import BaseDatos, cotizacion
        c = cfg["cambio"]
        from .lista import Lista
        lista = Lista.cargar(gen["lista"]) if gen.get("lista") else None
        n = exportar_catalogo(BaseDatos(gen["base_de_datos"]), cotizacion(sesion(), c.get("tipo", "oficial"), c.get("valor_fijo")),
                              a.exportar, lista, cfg.get("importacion"))
        log.info("Catálogo exportado: %d productos", n)
    elif a.completar:
        from .cobertura import completar_referencias
        pc_cfg = cfg.get("pricecharting", {})
        lista = Lista.cargar(gen["lista"]) if gen.get("lista") else None
        completar_referencias(BaseDatos(gen["base_de_datos"]), PriceCharting(sesion(), float(pc_cfg.get("pausa_segundos", 2.0))),
                              lista, int(pc_cfg.get("completar_por_corrida", 300)),
                              float(pc_cfg.get("completar_cache_dias", 14)),
                              float(cfg.get("ofertas", {}).get("min_similitud", 0.8)))
    elif a.consultas:
        from .consultas import responder_consultas
        responder_consultas(cfg)
    else:
        correr(cfg, enviar=not a.sin_enviar, solo_tienda=a.tienda, forzar=a.forzar)


if __name__ == "__main__":
    main()
