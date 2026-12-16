"""Búsqueda de precios de referencia en PriceCharting (USD).

Dos modos:
- API oficial (si hay variable de entorno PRICECHARTING_TOKEN; requiere suscripción paga).
- Lectura de la página pública de búsqueda (por defecto), despacio y con caché.
"""
from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass
from difflib import SequenceMatcher

import requests
from bs4 import BeautifulSoup

from .normalizar import Normalizado, simplificar

log = logging.getLogger(__name__)

BASE = "https://www.pricecharting.com"


@dataclass
class Referencia:
    nombre: str
    consola: str
    url: str
    loose: float | None
    cib: float | None
    new: float | None

    def precio(self, estado: str) -> float | None:
        return {"loose": self.loose, "cib": self.cib, "new": self.new}.get(estado)


def _usd(texto: str | None) -> float | None:
    if not texto:
        return None
    m = re.search(r"[\d,]+(?:\.\d+)?", texto)
    return float(m.group(0).replace(",", "")) if m else None


def _texto(el) -> str | None:
    return el.get_text(" ", strip=True) if el else None


def parsear_resultados(html: str) -> list[Referencia]:
    """Parsea la página de resultados o, si hubo un solo resultado, la página del producto."""
    soup = BeautifulSoup(html, "html.parser")
    refs: list[Referencia] = []
    for fila in soup.select("tr[id^=product-]"):
        enlace = fila.select_one("td.title a")
        if not enlace:
            continue
        refs.append(Referencia(
            nombre=enlace.get_text(" ", strip=True),
            consola=_texto(fila.select_one("td.console")) or "",
            url=requests.compat.urljoin(BASE, enlace.get("href", "")),
            loose=_usd(_texto(fila.select_one("td.used_price .js-price, td.used_price"))),
            cib=_usd(_texto(fila.select_one("td.cib_price .js-price, td.cib_price"))),
            new=_usd(_texto(fila.select_one("td.new_price .js-price, td.new_price"))),
        ))
    if refs:
        return refs

    # Página de producto (redirección cuando hay un único resultado).
    titulo = soup.select_one("h1#product_name")
    if titulo:
        consola_el = titulo.select_one("a")
        consola = _texto(consola_el) or ""
        nombre = titulo.get_text(" ", strip=True)
        if consola and nombre.endswith(consola):
            nombre = nombre[: -len(consola)].strip()
        canon = soup.select_one("link[rel=canonical]")
        refs.append(Referencia(
            nombre=nombre, consola=consola,
            url=canon.get("href") if canon else BASE,
            loose=_usd(_texto(soup.select_one("#used_price .price"))),
            cib=_usd(_texto(soup.select_one("#complete_price .price"))),
            new=_usd(_texto(soup.select_one("#new_price .price"))),
        ))
    return refs


ROMANOS = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8",
           "ix": "9", "x": "10", "xi": "11", "xii": "12", "xiii": "13", "zero": "0"}

# Palabras que pueden sobrar de un lado sin que sea otro juego.
RELLENO = {
    "the", "of", "a", "and", "legend", "zelda", "edition", "version", "game", "year", "goty", "greatest", "hits",
    "platinum", "player", "players", "s", "choice", "essentials", "favoritos", "favorites", "collection", "hd",
    "remaster", "remastered", "remasterizado", "complete", "gh", "for", "nintendo", "3ds", "ds", "ps1", "ps2",
    "ps3", "ps4", "ps5", "psp", "wii", "switch", "snes", "n64", "gamecube", "selects",
}
# Palabras que, si están de un solo lado, casi seguro indican otro juego o versión.
DISTINTIVAS = {
    "super", "new", "neo", "ultra", "deluxe", "plus", "turbo", "championship", "hyper", "mega", "advance",
    "remake", "reload", "royal", "golden", "portable", "scramble", "strikers", "origins", "returns",
}
# Variantes de PriceCharting que no son el juego que se vende en una tienda.
NO_COMPARABLES = re.compile(r"\b(demo|not for resale|prototype|kiosk|trade demo|preview)\b", re.I)


def _numeros(palabras: set[str]) -> set[str]:
    """Números de la saga ("2", "ii", "zero" -> "0"), para no confundir secuelas."""
    return {ROMANOS.get(w, w) for w in palabras if w.isdigit() or w in ROMANOS}


def similitud(a: str, b: str) -> float:
    """a = título de la tienda, b = nombre en PriceCharting."""
    a, b = simplificar(a), simplificar(b)
    if not a or not b:
        return 0.0
    pa, pb = set(a.split()), set(b.split())
    # Secuelas: todo número de PriceCharting tiene que estar en la tienda (RE 2 no es RE 4, Wario Land no es II).
    if not _numeros(pb) <= _numeros(pa):
        return 0.0
    numeros = {w for w in pa | pb if w.isdigit() or w in ROMANOS}
    sobran_pc = pb - pa - RELLENO - numeros
    sobran_tienda = pa - pb - RELLENO - numeros
    # "Super Street Fighter II" no es "Street Fighter II"; "Persona 5" no es "Persona 5 Scramble".
    if (sobran_pc | sobran_tienda) & DISTINTIVAS:
        return 0.0
    ratio = SequenceMatcher(None, a, b).ratio()
    # Bonus si todas las palabras de uno están en el otro ("zelda ocarina of time" vs "...: ocarina of time"),
    # pero solo si lo que le sobra a PriceCharting es relleno: si no, suele ser un spin-off ("... Rift Apart").
    chico, grande = sorted((pa, pb), key=len)
    if len(chico) >= 2 and chico <= grande and len(chico) / len(grande) >= 0.6 and not sobran_pc:
        return max(ratio, 0.9)
    return ratio


def elegir(n: Normalizado, candidatos: list[Referencia], min_similitud: float, exacto: bool = False) -> Referencia | None:
    candidatos = [c for c in candidatos if not NO_COMPARABLES.search(c.nombre)]
    if n.consola:
        candidatos = [c for c in candidatos if simplificar(c.consola) == simplificar(n.consola)]
    else:
        # Sin consola conocida el riesgo de confundir versiones es alto: exigimos más parecido.
        min_similitud = max(min_similitud, 0.92)
    if exacto:
        # Consolas: solo el modelo base exacto (evita ediciones especiales como "[Astral Blue]").
        objetivo = simplificar(n.titulo)
        return next((c for c in candidatos if simplificar(c.nombre) == objetivo), None)
    mejor, puntaje = None, 0.0
    for c in candidatos:
        s = similitud(n.titulo, c.nombre)
        if "[" in c.nombre:
            s -= 0.05  # preferir la versión común antes que variantes ("[Greatest Hits]", ediciones de color)
        if s > puntaje:
            mejor, puntaje = c, s
    if mejor and puntaje >= min_similitud:
        return mejor
    return None


def sigue_valida(n: Normalizado, ref: Referencia, min_similitud: float = 0.8) -> bool:
    """Para referencias guardadas en caché con reglas viejas: ¿las reglas actuales la aceptarían?"""
    return elegir(n, [ref], min_similitud) is ref


class PriceCharting:
    def __init__(self, sesion: requests.Session, pausa: float = 2.0, token: str | None = None):
        self.s = sesion
        self.pausa = pausa
        self.token = token or os.environ.get("PRICECHARTING_TOKEN")
        self._ultima = 0.0

    def _esperar(self):
        falta = self.pausa - (time.monotonic() - self._ultima)
        if falta > 0:
            time.sleep(falta)
        self._ultima = time.monotonic()

    def buscar(self, consulta: str) -> list[Referencia]:
        self._esperar()
        if self.token:
            r = self.s.get(f"{BASE}/api/products", params={"t": self.token, "q": consulta}, timeout=30)
            r.raise_for_status()
            out = []
            for p in r.json().get("products", []):
                cents = lambda k: (p.get(k) / 100) if p.get(k) else None  # noqa: E731
                out.append(Referencia(p.get("product-name", ""), p.get("console-name", ""),
                                      requests.Request("GET", f"{BASE}/search-products", params={"type": "prices", "q": p.get("product-name", "") + " " + p.get("console-name", "")}).prepare().url,
                                      cents("loose-price"), cents("cib-price"), cents("new-price")))
            return out
        r = self.s.get(f"{BASE}/search-products", params={"type": "prices", "q": consulta}, timeout=30)
        r.raise_for_status()
        return parsear_resultados(r.text)

    def referencia(self, n: Normalizado, min_similitud: float = 0.8, exacto: bool = False) -> Referencia | None:
        if not n.titulo:
            return None
        consulta = f"{n.titulo} {n.consola}" if n.consola else n.titulo
        ref = elegir(n, self.buscar(consulta), min_similitud, exacto)
        if ref is None and n.consola:
            # Segundo intento sin la consola en la consulta (a veces la búsqueda es más estricta).
            ref = elegir(n, self.buscar(n.titulo), min_similitud, exacto)
        return ref
