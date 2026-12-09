import pytest
from retro_ofertas.normalizar import normalizar, estado_desde_descripcion


@pytest.mark.parametrize("nombre,pista,titulo,consola,estado", [
    ("Gungriffon - Sega Saturn NTSC-J Japón (CIB completo)", None, "gungriffon", "JP Sega Saturn", "cib"),
    ("Demon's Crest - Videojuego SNES", None, "demon s crest", "Super Nintendo", "loose"),
    ("Odin Sphere Americano CIB PS2", None, "odin sphere", "Playstation 2", "cib"),
    ("Super Mario 64 CIB Americano", "Nintendo 64 nintendo 64", "super mario 64", "Nintendo 64", "cib"),
    ("Marvel Vs. Capcom 2 Japonés", "Sega Dreamcast sega dreamcast", "marvel vs capcom 2", "JP Sega Dreamcast", "loose"),
    ("Sonic The Hedgehog - Mega Drive PAL", None, "sonic the hedgehog", "PAL Sega Mega Drive", "loose"),
    ("Super Mario Bros 3 - Videojuego NES Sellado", None, "super mario bros 3", "NES", "new"),
    ("Rockman 4 - Famicom", None, "rockman 4", "Famicom", "loose"),
    ("Chrono Trigger - SNES JAP", None, "chrono trigger", "Super Famicom", "loose"),
])
def test_normalizar(nombre, pista, titulo, consola, estado):
    n = normalizar(nombre, pista)
    assert (n.titulo, n.consola, n.estado) == (titulo, consola, estado)


def test_descripcion_goraku():
    n = normalizar("Super Street Fighter II", "Nintendo nintendo1",
                   "Juego original de Super Nintendo. Región: USA. Estado: usado. Caja: Sí. Manual: Sí.")
    assert n.consola == "Super Nintendo" and n.estado == "cib" and n.region == "usa"


def test_descripcion_sin_manual():
    assert estado_desde_descripcion("Caja: Sí - Manual: No") == "loose"
    assert estado_desde_descripcion("Incluye caja y manual originales") == "cib"


def test_negaciones_estado():
    from retro_ofertas.normalizar import detectar_estado
    assert estado_desde_descripcion("Usado, como nuevo. No está sellado. Caja: No") == "loose"
    assert detectar_estado("Zelda como nuevo") == "loose"
    assert estado_desde_descripcion("Juego nuevo, sellado de fábrica") == "new"
