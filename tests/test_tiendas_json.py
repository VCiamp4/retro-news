from unittest import mock

from retro_ofertas.tiendas import parsear_videogamers, scrapear, scrapear_woocommerce

CFG_VG = {"nombre": "Videogamers_", "plataforma": "videogamers", "url": "https://vdgmrs.com.ar/web",
          "solo_categorias": ["01 Videojuegos"]}


def test_videogamers_precio_stock_y_categorias():
    datos = {"products": [
        {"name": "God of War", "sku": "111", "price": 30000, "offerPrice": 0, "discountPrice": 27000,
         "state": "D", "condition": "U", "categories": ["01 Videojuegos", "Juegos", "PlayStation 3"]},
        {"name": "Mario Kart 64", "sku": "222", "price": 90000, "offerPrice": 70000,
         "state": "S", "condition": "U", "categories": ["01 Videojuegos", "Juegos", "Nintendo 64"]},
        {"name": "Mouse Pad", "sku": "333", "price": 5000, "state": "D", "condition": "N",
         "categories": ["03 Informática", "Mouse Pads"]},
        {"name": "Sin precio", "sku": "444", "price": 0, "state": "D", "categories": ["01 Videojuegos"]},
    ]}
    ps = parsear_videogamers(datos, CFG_VG)
    assert [p.nombre for p in ps] == ["God of War (usado)", "Mario Kart 64 (usado)"]
    gow, mk = ps
    assert gow.precio_ars == 30000 and gow.disponible and gow.pista_consola == "Juegos PlayStation 3"
    assert gow.url == "https://vdgmrs.com.ar/web/?sku=111"
    assert mk.precio_ars == 70000 and not mk.disponible


def test_woocommerce_pista_usa_todas_las_categorias():
    item = {"name": "Crash Bandicoot", "permalink": "https://x/producto/crash/", "is_in_stock": True,
            "prices": {"price": "5000000", "currency_minor_unit": 2},
            "categories": [{"name": "PLAYSTATION 1"}, {"name": "Juegos Originales"}]}
    s = mock.Mock()
    s.get.side_effect = [mock.Mock(status_code=200, json=lambda: [item], raise_for_status=lambda: None),
                         mock.Mock(status_code=200, json=lambda: [], raise_for_status=lambda: None)]
    ps = list(scrapear_woocommerce({"nombre": "Museum Games", "url": "https://x"}, s, 0))
    assert ps[0].precio_ars == 50000 and ps[0].pista_consola == "PLAYSTATION 1 Juegos Originales"


def test_excluir_clones():
    item = {"name": "TaleSpin | Cartucho Compatible Sega 16 Bits", "permalink": "u", "is_in_stock": True,
            "prices": {"price": "792000", "currency_minor_unit": 2}, "categories": []}
    s = mock.Mock()
    s.get.side_effect = [mock.Mock(status_code=200, json=lambda: [item], raise_for_status=lambda: None),
                         mock.Mock(status_code=200, json=lambda: [], raise_for_status=lambda: None)]
    cfg = {"nombre": "Museum Games", "plataforma": "woocommerce", "url": "https://x", "excluir": ["compatible"]}
    assert scrapear(cfg, s, 0) == []


def test_woocommerce_ignora_precio_cero():
    item = {"name": "Zelda Ocarina of Time | Nintendo 64", "permalink": "u", "is_in_stock": True,
            "prices": {"price": "0", "currency_minor_unit": 2}, "categories": []}
    s = mock.Mock()
    s.get.side_effect = [mock.Mock(status_code=200, json=lambda: [item], raise_for_status=lambda: None),
                         mock.Mock(status_code=200, json=lambda: [], raise_for_status=lambda: None)]
    assert list(scrapear_woocommerce({"nombre": "M", "url": "https://x"}, s, 0)) == []
