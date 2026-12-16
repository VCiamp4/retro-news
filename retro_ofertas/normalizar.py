"""Normaliza nombres de productos de las tiendas: título, consola, región y estado."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Consola -> nombre de consola tal como aparece en PriceCharting (versión USA/NTSC).
# Las claves son alias en minúsculas y sin acentos que pueden aparecer en las tiendas.
CONSOLAS: dict[str, str] = {
    "nes": "NES", "nintendo nes": "NES", "nintendo entertainment system": "NES",
    "famicom": "Famicom", "family computer": "Famicom",
    "snes": "Super Nintendo", "super nintendo": "Super Nintendo", "super famicom": "Super Famicom",
    "n64": "Nintendo 64", "nintendo 64": "Nintendo 64",
    "gamecube": "Gamecube", "game cube": "Gamecube", "ngc": "Gamecube",
    "wii u": "Wii U", "wii": "Wii", "switch": "Nintendo Switch", "nintendo switch": "Nintendo Switch",
    "gameboy color": "GameBoy Color", "game boy color": "GameBoy Color", "gbc": "GameBoy Color",
    "gameboy advance": "GameBoy Advance", "game boy advance": "GameBoy Advance", "gba": "GameBoy Advance",
    "gameboy": "GameBoy", "game boy": "GameBoy", "gb": "GameBoy",
    "nintendo ds": "Nintendo DS", "nds": "Nintendo DS", "3ds": "Nintendo 3DS", "nintendo 3ds": "Nintendo 3DS",
    "virtual boy": "Virtual Boy",
    "genesis": "Sega Genesis", "sega genesis": "Sega Genesis", "mega drive": "Sega Mega Drive",
    "megadrive": "Sega Mega Drive", "sega mega drive": "Sega Mega Drive",
    "master system": "Sega Master System", "sega master system": "Sega Master System",
    "game gear": "Sega Game Gear", "sega game gear": "Sega Game Gear",
    "saturn": "Sega Saturn", "sega saturn": "Sega Saturn",
    "dreamcast": "Sega Dreamcast", "sega dreamcast": "Sega Dreamcast",
    "sega cd": "Sega CD", "mega cd": "Sega CD", "32x": "Sega 32X", "sega 32x": "Sega 32X",
    "ps1": "Playstation", "psx": "Playstation", "ps one": "Playstation", "psone": "Playstation",
    "playstation 1": "Playstation", "playstation": "Playstation",
    "ps2": "Playstation 2", "playstation 2": "Playstation 2",
    "ps3": "Playstation 3", "playstation 3": "Playstation 3",
    "ps4": "Playstation 4", "playstation 4": "Playstation 4",
    "ps5": "Playstation 5", "playstation 5": "Playstation 5",
    "psp": "PSP", "ps vita": "Playstation Vita", "psvita": "Playstation Vita", "vita": "Playstation Vita",
    "xbox 360": "Xbox 360", "xbox one": "Xbox One", "xbox": "Xbox",
    "atari 2600": "Atari 2600", "atari 7800": "Atari 7800", "atari": "Atari 2600",
    "3do": "3DO", "panasonic 3do": "3DO", "colecovision": "Colecovision",
    "neo geo pocket color": "Neo Geo Pocket Color", "neo geo aes": "Neo Geo AES", "neogeo": "Neo Geo AES",
    "neo geo": "Neo Geo AES", "neo geo cd": "Neo Geo CD",
    "pc engine": "PC Engine", "turbografx": "TurboGrafx-16", "turbografx-16": "TurboGrafx-16",
    "turbografx 16": "TurboGrafx-16", "wonderswan color": "WonderSwan Color", "wonderswan": "WonderSwan",
}

# Prefijo de consola en PriceCharting según región.
REGION_PREFIJO = {"jp": "JP ", "pal": "PAL ", "usa": ""}

# Consolas que ya son japonesas por definición (no llevan prefijo JP).
SOLO_JAPON = {"Famicom", "Super Famicom", "PC Engine", "WonderSwan", "WonderSwan Color"}

# Casos donde PriceCharting usa otro nombre según la región.
AJUSTES_REGION = {
    ("jp", "NES"): "Famicom",
    ("jp", "Super Nintendo"): "Super Famicom",
    ("jp", "Sega Genesis"): "JP Sega Mega Drive",
    ("pal", "Sega Genesis"): "PAL Sega Mega Drive",
    ("usa", "Sega Mega Drive"): "Sega Genesis",
    ("jp", "TurboGrafx-16"): "PC Engine",
}

PATRONES_REGION = [
    (re.compile(r"\b(ntsc[- ]?j|japon|japones|japonesa|japan|jap|jp)\b"), "jp"),
    (re.compile(r"\b(pal|europe[oa]?|eur|uk)\b"), "pal"),
    (re.compile(r"\b(ntsc[- ]?u(?:/?c)?|ntsc|usa|us|americano|americana)\b"), "usa"),
]

PATRONES_ESTADO = [
    # "new" suelto no: casi siempre es parte del nombre ("New Super Mario Bros", "Yoshi's New Island").
    (re.compile(r"\b(sellado|nuevo|sealed|factory sealed|brand new)\b"), "new"),
    (re.compile(r"\b(cib|completo|completa|complete|en caja con manual|caja y manual|en su caja|en caja)\b"), "cib"),
    (re.compile(r"\b(loose|suelto|solo cartucho|solo disco|cartucho solo|disco solo)\b"), "loose"),
]

# Palabras que se sacan del título antes de buscar en PriceCharting.
RUIDO = re.compile(
    r"\b(videojuego|video juego|juego|original|cartucho|disco|fisico|usado|impecable|"
    r"excelente estado|buen estado|con caja|sin caja|con manual|sin manual|caja|manual|"
    r"cib|completo|complete|loose|suelto|sellado|nuevo|brand new|sealed|"
    r"ntsc[- ]?j|ntsc[- ]?u(?:/?c)?|ntsc|pal|japon|japones|japonesa|japan|jap|usa|europeo|europea|americano|americana)\b"
)


def sin_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def simplificar(texto: str) -> str:
    """minúsculas, sin acentos, sin signos, espacios colapsados."""
    t = sin_acentos(texto).lower().replace("&", " and ")
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


@dataclass
class Normalizado:
    titulo: str            # título limpio para buscar
    consola: str | None    # consola en formato PriceCharting (con prefijo de región si aplica)
    region: str            # "usa", "jp" o "pal"
    estado: str            # "loose", "cib" o "new"


def detectar_consola(texto: str) -> tuple[str | None, str | None]:
    """Devuelve (consola PriceCharting, alias encontrado) buscando el alias más largo."""
    simple = f" {simplificar(texto)} "
    for alias in sorted(CONSOLAS, key=len, reverse=True):
        if f" {alias} " in simple:
            return CONSOLAS[alias], alias
    return None, None


def detectar_region(texto: str) -> str | None:
    simple = simplificar(texto)
    for patron, region in PATRONES_REGION:
        if patron.search(simple):
            return region
    return None


def detectar_estado(texto: str) -> str:
    simple = re.sub(r"\b(como nuevo|casi nuevo|no sellado|sin sellar|resellado)\b", " ", simplificar(texto))
    for patron, estado in PATRONES_ESTADO:
        if patron.search(simple):
            return estado
    # Suposición: si la tienda no lo aclara, lo tratamos como suelto (loose),
    # que es el valor más bajo de PriceCharting y por lo tanto el más conservador.
    return "loose"


def _menciona_estado(texto: str) -> bool:
    simple = simplificar(texto)
    return any(p.search(simple) for p, _ in PATRONES_ESTADO)


def estado_desde_descripcion(texto: str) -> str:
    """Interpreta fichas tipo "Caja: Sí / Manual: No" o "incluye caja y manual"."""
    t = simplificar(texto)
    t = re.sub(r"\b(no esta sellado|no sellado|sin sellar|sin sello|resellado|como nuevo|casi nuevo)\b", " ", t)
    if re.search(r"\b(sellado|sealed|nuevo sin abrir)\b", t):
        return "new"
    caja_si = re.search(r"\bcaja\s*(si|original|incluida)\b|\bcon caja\b|\bincluye caja\b", t)
    manual_si = re.search(r"\bmanual\s*(si|original|incluido)\b|\bcon manual\b|\by manual\b", t)
    caja_no = re.search(r"\bcaja\s*no\b|\bsin caja\b", t)
    manual_no = re.search(r"\bmanual\s*no\b|\bsin manual\b", t)
    if caja_si and manual_si and not caja_no and not manual_no:
        return "cib"
    if re.search(r"\b(cib|completo|complete)\b", t) and not (caja_no or manual_no):
        return "cib"
    return "loose"


def normalizar(nombre: str, pista_consola: str | None = None, descripcion: str = "") -> Normalizado:
    """Separa un nombre tipo "Gungriffon - Sega Saturn NTSC-J Japón (CIB completo)".

    pista_consola: texto de la categoría de la tienda (p. ej. "Super Nintendo"),
    se usa si el nombre del producto no menciona la consola.
    """
    # Prioridad: título > descripción de la ficha > categoría. Suposición: sin dato, región USA.
    region = detectar_region(nombre) or (detectar_region(descripcion) if descripcion else None) or "usa"
    estado = detectar_estado(nombre)
    if estado == "loose" and not _menciona_estado(nombre) and descripcion:
        estado = estado_desde_descripcion(descripcion)

    consola, alias = detectar_consola(nombre)
    if consola is None and pista_consola:
        consola, _ = detectar_consola(pista_consola)
        if consola and region == "usa":
            region = detectar_region(pista_consola) or region
    if consola is None and descripcion:
        consola, _ = detectar_consola(descripcion[:300])

    # Título: lo que está antes del primer " - " suele ser el juego.
    titulo = re.split(r"\s+[-–|]\s+", nombre, maxsplit=1)[0]
    titulo = re.sub(r"[\(\[].*?[\)\]]", " ", titulo)  # saca (CIB), [PAL], etc.
    titulo = simplificar(titulo)
    if alias:
        titulo = re.sub(rf"\b{re.escape(alias)}\b", " ", titulo)
    titulo = RUIDO.sub(" ", titulo)
    titulo = re.sub(r"\s+", " ", titulo).strip()

    if consola and consola not in SOLO_JAPON:
        consola = AJUSTES_REGION.get((region, consola), REGION_PREFIJO[region] + consola)
    return Normalizado(titulo=titulo, consola=consola, region=region, estado=estado)
