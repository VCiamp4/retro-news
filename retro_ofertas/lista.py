"""Lista acotada de juegos conocidos y consolas: solo eso se busca en PriceCharting."""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass

from .normalizar import Normalizado, simplificar

PALABRAS_CONSOLA = re.compile(r"\b(consola|consolas|console|system)\b")
PREFIJO_REGION = re.compile(r"^(JP|PAL) ")
# Modelos, ediciones y consolas modificadas: valen distinto que el modelo base, así que no se comparan.
VARIANTES_CONSOLA = re.compile(
    r"\b(pocket|micro|mini|classic|jr|junior|lite|oled|pro|xl|ll|2ds|new|go|sp|edition|edicion|limited|"
    r"funtastic|pikachu|special|mod|modificada|ips|lcd|backlight|retroiluminada|custom|scope|super set|"
    r"color|colour|clear|cristal|crystal|bundle|pack)\b")


@dataclass
class Lista:
    juegos: list[set[str]]          # cada juego como conjunto de palabras simplificadas
    consolas: dict[str, str]        # consola PriceCharting (sin región) -> texto a buscar
    plataformas: set[str] | None = None  # si está, solo se analizan estas consolas

    def plataforma_permitida(self, consola: str | None) -> bool:
        """Sin consola detectada no se puede saber la plataforma: se descarta."""
        if not self.plataformas:
            return True
        return bool(consola) and PREFIJO_REGION.sub("", consola) in self.plataformas

    @classmethod
    def cargar(cls, ruta: str) -> "Lista":
        with open(ruta, "rb") as f:
            d = tomllib.load(f)
        juegos = [set(simplificar(j).split()) for j in d.get("juegos", []) if simplificar(j)]
        consolas = {c["consola"]: c["buscar"] for c in d.get("consolas", [])}
        plataformas = set(d["plataformas"]) if d.get("plataformas") else None
        return cls(juegos, consolas, plataformas)

    @staticmethod
    def es_consola(nombre: str, pista: str | None = None) -> bool:
        """Es consola si el nombre lo dice, o si viene de una categoría de consolas (p. ej. /consolas/)."""
        return bool(PALABRAS_CONSOLA.search(simplificar(nombre))
                    or (pista and PALABRAS_CONSOLA.search(simplificar(pista))))

    def juego_conocido(self, titulo: str) -> bool:
        """Generoso a propósito: alcanza con que todas las palabras de un juego de la lista estén en el título.
        El match fino lo hace después PriceCharting (misma consola y nombre parecido)."""
        palabras = set(titulo.split())
        return any(j <= palabras for j in self.juegos)

    def busqueda_consola(self, n: Normalizado, nombre: str = "") -> Normalizado | None:
        """Para un producto que es una consola, devuelve qué buscar en PriceCharting (o None si no está en la lista)."""
        # En el nombre completo "color" no cuenta: "Game Boy Color" es su propia consola, no una variante.
        if (not n.consola or VARIANTES_CONSOLA.search(n.titulo)
                or VARIANTES_CONSOLA.search(re.sub(r"\b(color|colour)\b", " ", simplificar(nombre)))):
            return None
        base = PREFIJO_REGION.sub("", n.consola)
        buscar = self.consolas.get(base)
        if not buscar:
            return None
        return Normalizado(titulo=simplificar(buscar), consola=n.consola, region=n.region, estado=n.estado)
