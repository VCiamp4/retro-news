"""Matching tienda <-> PriceCharting: casos reales del catálogo (16/12/2026) que daban mal."""
import pytest

from retro_ofertas.lista import Lista
from retro_ofertas.normalizar import normalizar
from retro_ofertas.pricecharting import Referencia, elegir, sigue_valida


def ref(nombre, consola):
    return Referencia(nombre, consola, "", 10.0, 20.0, 30.0)


@pytest.mark.parametrize("tienda,pc,consola", [
    ("Persona 5 (JAP) - Videojuego PS4", "Persona 5 Scramble", "JP Playstation 4"),
    ("Resident Evil 2 REmake sellado - PS5", "Resident Evil 4 Remake", "Playstation 5"),
    ("Super Street Fighter II - Super Famicom NTSC-J", "Street Fighter II", "Super Famicom"),
    ("Wario Land - Videojuego GB", "Wario Land II", "GameBoy"),
    ("Ratchet and Clank (Sellado) - Videojuego PS5", "Ratchet and Clank: Rift Apart", "Playstation 5"),
    ("Metal Gear Solid 2: Sons of Liberty - PS2", "Metal Gear Solid 2: Sons Of Liberty [Demo Disc]", "Playstation 2"),
])
def test_no_confunde_otro_juego(tienda, pc, consola):
    assert not sigue_valida(normalizar(tienda), ref(pc, consola))


@pytest.mark.parametrize("tienda,pc,consola", [
    ("The Legend of Zelda Ocarina of Time - N64", "Zelda Ocarina of Time", "Nintendo 64"),
    ("Uncharted 2: Among Thieves Game of the Year Edition Greatest Hits - PS3",
     "Uncharted 2: Among Thieves [Game of the Year Greatest Hits]", "Playstation 3"),
    ("Metroid II: Return of Samus - Videojuego GB", "Metroid 2 Return of Samus", "GameBoy"),
    ("Dark Souls 2 - Videojuego PS3", "Dark Souls II", "Playstation 3"),
    ("Tony Hawk's Pro Skater 1+2 - Switch", "Tony Hawk's Pro Skater 1 and 2", "Nintendo Switch"),
    ("Persona 5 The Royal - PS4", "Persona 5 Royal", "Playstation 4"),
    ("Mario Kart 64 - Nintendo 64 N64 NTSC-U (cartucho suelto)", "Mario Kart 64", "Nintendo 64"),
])
def test_sigue_matcheando(tienda, pc, consola):
    assert sigue_valida(normalizar(tienda), ref(pc, consola))


def test_prefiere_el_juego_correcto():
    n = normalizar("Persona 5 (JAP) - Videojuego PS4")
    buenos = [ref("Persona 5 Scramble", "JP Playstation 4"), ref("Persona 5", "JP Playstation 4")]
    assert elegir(n, buenos, 0.8).nombre == "Persona 5"


@pytest.mark.parametrize("nombre,estado,titulo", [
    ("Yoshi's New Island - Nintendo 3DS NTSC-U (CIB completo)", "cib", "yoshi s new island"),
    ("New Super Mario Bros. 2 - Videojuego 3DS", "loose", "new super mario bros 2"),
    ("Harvest Moon 3D: A New Beginning", "loose", "harvest moon 3d a new beginning"),
    ("New Super Mario Bros 2 (Sellado) - Videojuego 3DS", "new", "new super mario bros 2"),
])
def test_new_en_el_titulo_no_es_sellado(nombre, estado, titulo):
    n = normalizar(nombre)
    assert (n.estado, n.titulo) == (estado, titulo)


@pytest.mark.parametrize("nombre,base", [
    ("Nintendo 64 - Consola Nintendo", True),
    ("Consola Nintendo 64 N64 (Usada) Sin Componentes", True),
    ("Nintendo 64 Pikachu Edition - Consola N64", False),
    ("Nintendo 64 Funtastic Series Ice Blue - Consola", False),
    ("Nintendo New 3DS XL - Consola Nintendo", False),
    ("Gameboy DMG (Mod IPS) - Consola Nintendo", False),
    ("Gameboy Pocket Clear - Consola", False),
    ("Nintendo SNES Mini - Consola", False),
])
def test_consolas_variantes_no_se_comparan_con_el_modelo_base(nombre, base):
    from pathlib import Path
    lista = Lista.cargar(str(Path(__file__).parents[1] / "lista.toml"))
    assert (lista.busqueda_consola(normalizar(nombre), nombre) is not None) == base
