"""Scrapers por plataforma de e-commerce. Cada uno devuelve una lista de Producto."""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Iterator
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0 Safari/537.36"
)


def texto_ficha_tiendanube(html: str) -> str:
    """Extrae la descripción de la ficha de un producto (región, caja, manual, etc.)."""
    soup = BeautifulSoup(html, "html.parser")
    partes = []
    for sel in ("meta[property='og:description']", "meta[name=description]"):
        m = soup.select_one(sel)
        if m and m.get("content"):
            partes.append(m["content"])
    desc = soup.select_one(".product-description, .js-product-description, [itemprop=description], #product-description")
    if desc:
        partes.append(desc.get_text(" ", strip=True))
    return " ".join(partes)[:3000]


@dataclass
class Producto:
    tienda: str
    nombre: str
    url: str
    precio_ars: float
    disponible: bool = True
    pista_consola: str | None = None  # nombre de la categoría, por si el título no dice la consola
    descripcion: str = ""              # texto de la ficha (solo si la tienda tiene leer_ficha = true)


def simplificar_basico(t: str) -> str:
    from ..normalizar import simplificar
    return simplificar(t)


def sesion() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "es-AR,es;q=0.9"})
    return s


def parsear_precio_ars(texto: str) -> float | None:
    """"$1.317.500" -> 1317500.0 ; "$25.000,00" -> 25000.0"""
    m = re.search(r"\d[\d\.\s]*(?:,\d{1,2})?", texto or "")
    if not m:
        return None
    limpio = m.group(0).replace(" ", "").replace(".", "").replace(",", ".")
    try:
        return float(limpio)
    except ValueError:
        return None


# --------------------------------------------------------------------------- Tiendanube

SELECTOR_ETIQUETA_STOCK = (
    ".js-stock-label, .js-stock-label-private, [data-store=product-item-label-stock], "
    ".label-no-stock, .item-label-no-stock"
)


def etiqueta_sin_stock_visible(item) -> bool:
    """True si el item muestra la etiqueta "Sin stock". Los temas la traen siempre en el HTML
    y la ocultan con display:none cuando hay stock, así que solo cuenta si está visible."""
    for etiqueta in item.select(SELECTOR_ETIQUETA_STOCK):
        if "display:none" in (etiqueta.get("style") or "").replace(" ", "").lower():
            continue
        texto = f"{etiqueta.get('data-label', '')} {etiqueta.get_text(' ', strip=True)}".lower()
        if "sin stock" in texto or "agotado" in texto:
            return True
    return False


def parsear_listado_tiendanube(html: str, base: str, tienda: str) -> tuple[list[Producto], str | None]:
    """Parsea una página de categoría de Tiendanube. Devuelve (productos, nombre de la categoría)."""
    soup = BeautifulSoup(html, "html.parser")

    categoria = None
    migas = soup.select(".breadcrumbs a, .breadcrumbs span, .breadcrumb a, .breadcrumb span")
    textos = [m.get_text(" ", strip=True) for m in migas if m.get_text(strip=True) not in {"", ">", "/"}]
    if textos:
        categoria = textos[-1]
    elif soup.h1:
        categoria = soup.h1.get_text(" ", strip=True)

    productos: list[Producto] = []
    for item in soup.select(".js-item-product, [data-product-id].item, .item-product"):
        enlace = item.select_one("a.item-link, a.js-product-item-image-link, a[href*='/productos/'], a[href]")
        if not enlace:
            continue
        url = urljoin(base, enlace.get("href", ""))

        nombre_el = item.select_one(".js-item-name, .item-name, .js-product-name, [itemprop=name]")
        nombre = (nombre_el.get_text(" ", strip=True) if nombre_el else enlace.get("title", "")).strip()
        if not nombre:
            continue

        precio, disponible = None, True
        # El JSON de variantes puede estar en el propio item o en un hijo (depende del tema).
        variantes_raw = item.get("data-variants")
        if not variantes_raw:
            hijo = item.select_one("[data-variants]")
            variantes_raw = hijo.get("data-variants") if hijo else None
        if variantes_raw:
            try:
                variantes = json.loads(variantes_raw)
                if not variantes:  # algunos temas mandan data-variants="[]": no dice nada del stock
                    raise ValueError("sin variantes")
                disponibles = [v for v in variantes if v.get("available", True)]
                candidatas = disponibles or variantes
                precios = [float(v["price_number"]) for v in candidatas if v.get("price_number") is not None]
                if precios:
                    precio = min(precios)
                disponible = bool(disponibles)
            except (ValueError, TypeError, KeyError, AttributeError):
                pass
        if precio is None:
            precio_el = item.select_one(".js-price-display, .item-price, [itemprop=price]")
            if precio_el:
                precio = parsear_precio_ars(precio_el.get("content") or precio_el.get_text(" ", strip=True))
        clases = " ".join(item.get("class", []))
        if "out-of-stock" in clases or "no-stock" in clases or etiqueta_sin_stock_visible(item):
            disponible = False
        if precio is None:
            continue
        productos.append(Producto(tienda, nombre, url, precio, disponible, categoria))
    return productos, categoria


def scrapear_tiendanube(cfg: dict, s: requests.Session, pausa: float) -> Iterator[Producto]:
    base = cfg["url"].rstrip("/") + "/"
    vistos: set[str] = set()
    for ruta in cfg.get("categorias", ["/productos/"]):
        for pagina in range(1, int(cfg.get("max_paginas", 50)) + 1):
            url = urljoin(base, ruta.lstrip("/"))
            r = s.get(url, params={"page": pagina}, timeout=30)
            if r.status_code == 404:
                break
            r.raise_for_status()
            productos, categoria = parsear_listado_tiendanube(r.text, base, cfg["nombre"])
            # Pista de consola: nombre de la categoría + la ruta ("/videojuegos/sega-saturn/" -> "sega saturn").
            pista = f"{categoria or ''} {ruta.strip('/').split('/')[-1].replace('-', ' ')}".strip()
            for p in productos:
                p.pista_consola = pista
            nuevos = [p for p in productos if p.url not in vistos]
            log.info("%s %s pág %d: %d productos (%d nuevos)", cfg["nombre"], ruta, pagina, len(productos), len(nuevos))
            if not nuevos:
                break
            for p in nuevos:
                vistos.add(p.url)
                yield p
            time.sleep(pausa)


# --------------------------------------------------------------------------- Shopify

def scrapear_shopify(cfg: dict, s: requests.Session, pausa: float) -> Iterator[Producto]:
    base = cfg["url"].rstrip("/")
    for ruta in cfg.get("categorias", ["/products.json"]):
        endpoint = base + (ruta if ruta.endswith(".json") else ruta.rstrip("/") + "/products.json")
        for pagina in range(1, int(cfg.get("max_paginas", 50)) + 1):
            r = s.get(endpoint, params={"limit": 250, "page": pagina}, timeout=30)
            r.raise_for_status()
            items = r.json().get("products", [])
            if not items:
                break
            for it in items:
                variantes = it.get("variants") or []
                disp = [v for v in variantes if v.get("available")]
                precios = [float(v["price"]) for v in (disp or variantes) if v.get("price")]
                if not precios:
                    continue
                yield Producto(cfg["nombre"], it["title"], f"{base}/products/{it['handle']}",
                               min(precios), bool(disp), it.get("product_type") or None)
            time.sleep(pausa)


# --------------------------------------------------------------------------- WooCommerce

def scrapear_woocommerce(cfg: dict, s: requests.Session, pausa: float) -> Iterator[Producto]:
    """Usa la Store API pública de WooCommerce (/wp-json/wc/store/v1/products)."""
    base = cfg["url"].rstrip("/")
    for pagina in range(1, int(cfg.get("max_paginas", 50)) + 1):
        params = {"per_page": 100, "page": pagina}
        if cfg.get("categoria_ids"):
            params["category"] = ",".join(str(c) for c in cfg["categoria_ids"])
        r = s.get(f"{base}/wp-json/wc/store/v1/products", params=params, timeout=30)
        if r.status_code == 400:  # página fuera de rango
            break
        r.raise_for_status()
        items = r.json()
        if not items:
            break
        for it in items:
            precios = it.get("prices") or {}
            minor = int(precios.get("currency_minor_unit", 0))
            try:
                precio = int(precios["price"]) / (10 ** minor)
            except (KeyError, ValueError):
                continue
            if precio <= 0:  # "Consultar precio"
                continue
            cats = it.get("categories") or []
            nombre = BeautifulSoup(it.get("name", ""), "html.parser").get_text()
            # Todas las categorías como pista ("PLAYSTATION 2 Juegos Originales"): la última sola suele ser "Juegos".
            pista = " ".join(BeautifulSoup(c.get("name", ""), "html.parser").get_text() for c in cats) or None
            yield Producto(cfg["nombre"], nombre, it.get("permalink", ""), precio,
                           bool(it.get("is_in_stock", True)), pista)
        time.sleep(pausa)


# --------------------------------------------------------------------------- Videogamers_

def parsear_videogamers(datos: dict, cfg: dict) -> list[Producto]:
    """Catálogo JSON de Videogamers_ (/web/api.php). Precio = el de transferencia (oferta si hay)."""
    base = cfg["url"].rstrip("/")
    solo = [simplificar_basico(c) for c in cfg.get("solo_categorias", [])]
    productos = []
    for it in datos.get("products", []):
        cats = it.get("categories") or []
        if solo and not any(simplificar_basico(c) in solo for c in cats):
            continue
        oferta = float(it.get("offerPrice") or 0)
        precio = oferta if oferta > 0 else float(it.get("price") or 0)
        if precio <= 0 or not it.get("name") or not it.get("sku"):
            continue
        nombre = it["name"].strip()
        if it.get("condition") == "U" and "usad" not in nombre.lower():
            nombre += " (usado)"
        productos.append(Producto(cfg["nombre"], nombre, f"{base}/?sku={it['sku']}", precio,
                                  it.get("state") == "D", " ".join(cats[1:]) or None))
    return productos


def scrapear_videogamers(cfg: dict, s: requests.Session, pausa: float) -> Iterator[Producto]:
    r = s.get(cfg["url"].rstrip("/") + "/api.php", timeout=60)
    r.raise_for_status()
    productos = parsear_videogamers(r.json(), cfg)
    log.info("%s: %d productos", cfg["nombre"], len(productos))
    yield from productos


# --------------------------------------------------------------------------- Empretienda

def parsear_listado_empretienda(html: str, tienda: str, pista: str | None = None) -> list[Producto]:
    """Parsea una página de categoría de Empretienda (tarjetas .products-feed__product)."""
    soup = BeautifulSoup(html, "html.parser")
    productos = []
    for item in soup.select(".products-feed__product"):
        enlace = item.select_one(".products-feed__product-name a") or item.select_one("a.products-feed__product-link")
        precio_el = item.select_one(".products-feed__product-price")
        if not enlace or not precio_el:
            continue
        nombre = enlace.get_text(" ", strip=True)
        for tachado in precio_el.select("del"):  # precio anterior a la oferta
            tachado.decompose()
        precio = parsear_precio_ars(precio_el.get_text(" ", strip=True))
        if not nombre or not precio:
            continue
        disponible = item.select_one(".products-feed__product-out-stock") is None
        productos.append(Producto(tienda, nombre, enlace.get("href", ""), precio, disponible, pista))
    return productos


def scrapear_empretienda(cfg: dict, s: requests.Session, pausa: float) -> Iterator[Producto]:
    base = cfg["url"].rstrip("/") + "/"
    vistos: set[str] = set()
    for ruta in cfg.get("categorias", ["/"]):
        # Pista de consola desde la ruta: "/nintendo/nintendo-64/juegos-fisicos" -> "nintendo 64 juegos fisicos".
        partes = ruta.strip("/").split("/")
        pista = " ".join(partes[1:] or partes).replace("-", " ")
        for pagina in range(1, int(cfg.get("max_paginas", 30)) + 1):
            r = s.get(urljoin(base, ruta.lstrip("/")), params={"page": pagina} if pagina > 1 else None, timeout=30)
            if r.status_code == 404:
                break
            r.raise_for_status()
            productos = parsear_listado_empretienda(r.text, cfg["nombre"], pista)
            nuevos = [p for p in productos if p.url not in vistos]
            log.info("%s %s pág %d: %d productos (%d nuevos)", cfg["nombre"], ruta, pagina, len(productos), len(nuevos))
            if not nuevos:
                break
            for p in nuevos:
                vistos.add(p.url)
                yield p
            time.sleep(pausa)


SCRAPERS = {
    "tiendanube": scrapear_tiendanube,
    "shopify": scrapear_shopify,
    "woocommerce": scrapear_woocommerce,
    "videogamers": scrapear_videogamers,
    "empretienda": scrapear_empretienda,
}


def scrapear(cfg: dict, s: requests.Session, pausa: float = 1.0) -> list[Producto]:
    plataforma = cfg.get("plataforma", "tiendanube")
    if plataforma not in SCRAPERS:
        raise ValueError(f"Plataforma desconocida para {cfg['nombre']}: {plataforma}")
    productos = list(SCRAPERS[plataforma](cfg, s, pausa))
    excluir = [simplificar_basico(x) for x in cfg.get("excluir", [])]
    if excluir:
        productos = [p for p in productos
                     if not any(f" {x} " in f" {simplificar_basico(p.nombre)} " for x in excluir)]
    # Algunas tiendas muestran precio con descuento por transferencia/efectivo.
    descuento = float(cfg.get("descuento_transferencia", 0))
    if descuento:
        for p in productos:
            p.precio_ars = round(p.precio_ars * (1 - descuento), 2)
    return productos
