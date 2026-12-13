"""Tipo de cambio, base de datos (caché y avisos enviados) y Telegram."""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import time

import requests

from .pricecharting import Referencia

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- Tipo de cambio

def cotizacion(sesion: requests.Session, tipo: str = "oficial", valor_fijo: float | None = None) -> float:
    """ARS por 1 USD (valor de venta) desde dolarapi.com. tipo: oficial, blue, tarjeta, mep o fijo."""
    if tipo == "fijo":
        return float(valor_fijo)
    casa = {"mep": "bolsa"}.get(tipo, tipo)
    try:
        r = sesion.get(f"https://dolarapi.com/v1/dolares/{casa}", timeout=15)
        r.raise_for_status()
        return float(r.json()["venta"])
    except Exception as e:  # noqa: BLE001
        if valor_fijo:
            log.warning("No pude leer el dólar %s (%s); uso el valor fijo %s", tipo, e, valor_fijo)
            return float(valor_fijo)
        raise


# --------------------------------------------------------------------------- Base de datos

class BaseDatos:
    def __init__(self, ruta: str):
        self.con = sqlite3.connect(ruta)
        self.con.executescript(
            """
            CREATE TABLE IF NOT EXISTS cache_pc (
                clave TEXT PRIMARY KEY, datos TEXT, guardado REAL
            );
            CREATE TABLE IF NOT EXISTS vistos (
                url TEXT PRIMARY KEY, tienda TEXT, precio_ars REAL, primera_vez REAL, ultima_vez REAL
            );
            CREATE TABLE IF NOT EXISTS catalogo (
                url TEXT PRIMARY KEY, tienda TEXT, nombre TEXT, precio_ars REAL,
                disponible INTEGER, actualizado REAL
            );
            CREATE TABLE IF NOT EXISTS kv (
                clave TEXT PRIMARY KEY, valor TEXT, guardado REAL
            );
            CREATE TABLE IF NOT EXISTS avisos (
                url TEXT PRIMARY KEY, tienda TEXT, nombre TEXT,
                precio_ars REAL, precio_usd REAL, enviado REAL
            );
            """
        )
        # Bases viejas: la categoría de la tienda (pista de consola) se agregó después.
        columnas = {c[1] for c in self.con.execute("PRAGMA table_info(catalogo)")}
        if "pista" not in columnas:
            self.con.execute("ALTER TABLE catalogo ADD COLUMN pista TEXT")

    # Caché de PriceCharting. Guarda también los "no encontrado" para no repetir búsquedas.
    def cache_get(self, clave: str, max_dias: float):
        fila = self.con.execute("SELECT datos, guardado FROM cache_pc WHERE clave=?", (clave,)).fetchone()
        if not fila or time.time() - fila[1] > max_dias * 86400:
            return False, None
        datos = json.loads(fila[0])
        return True, (Referencia(**datos) if datos else None)

    def cache_set(self, clave: str, ref: Referencia | None):
        datos = json.dumps(ref.__dict__ if ref else None)
        self.con.execute("REPLACE INTO cache_pc VALUES (?,?,?)", (clave, datos, time.time()))
        self.con.commit()

    def kv_get(self, clave: str, max_dias: float) -> str | None:
        fila = self.con.execute("SELECT valor, guardado FROM kv WHERE clave=?", (clave,)).fetchone()
        if not fila or time.time() - fila[1] > max_dias * 86400:
            return None
        return fila[0]

    def kv_set(self, clave: str, valor: str):
        self.con.execute("REPLACE INTO kv VALUES (?,?,?)", (clave, valor, time.time()))
        self.con.commit()

    # Catálogo completo de la última lectura de cada tienda (para responder consultas).
    def guardar_catalogo(self, tienda: str, productos) -> None:
        ahora = time.time()
        self.con.execute("DELETE FROM catalogo WHERE tienda=?", (tienda,))
        self.con.executemany(
            "INSERT OR REPLACE INTO catalogo (url, tienda, nombre, precio_ars, disponible, actualizado, pista) "
            "VALUES (?,?,?,?,?,?,?)",
            [(p.url, p.tienda, p.nombre, p.precio_ars, int(p.disponible), ahora, p.pista_consola) for p in productos])
        self.con.commit()

    def catalogo(self) -> list[tuple]:
        return self.con.execute(
            "SELECT tienda, nombre, precio_ars, url, actualizado FROM catalogo WHERE disponible=1").fetchall()

    def catalogo_con_pista(self) -> list[tuple]:
        """Como catalogo(), pero con la categoría de la tienda al final (tienda, nombre, precio, url, pista)."""
        return self.con.execute(
            "SELECT tienda, nombre, precio_ars, url, pista FROM catalogo WHERE disponible=1").fetchall()

    # Productos vistos en corridas anteriores (para detectar novedades).
    def tienda_conocida(self, tienda: str) -> bool:
        return self.con.execute("SELECT 1 FROM vistos WHERE tienda=? LIMIT 1", (tienda,)).fetchone() is not None

    def precio_visto(self, url: str) -> float | None:
        fila = self.con.execute("SELECT precio_ars FROM vistos WHERE url=?", (url,)).fetchone()
        return fila[0] if fila else None

    def marcar_visto(self, url: str, tienda: str, precio_ars: float):
        ahora = time.time()
        self.con.execute(
            "INSERT INTO vistos VALUES (?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET "
            "precio_ars=excluded.precio_ars, ultima_vez=excluded.ultima_vez",
            (url, tienda, precio_ars, ahora, ahora))
        self.con.commit()

    # Avisos: no repetir el mismo producto salvo que baje de precio.
    def ya_avisado(self, url: str, precio_ars: float) -> bool:
        fila = self.con.execute("SELECT precio_ars FROM avisos WHERE url=?", (url,)).fetchone()
        return fila is not None and precio_ars >= fila[0] * 0.99

    def marcar_avisado(self, url, tienda, nombre, precio_ars, precio_usd):
        self.con.execute("REPLACE INTO avisos VALUES (?,?,?,?,?,?)",
                         (url, tienda, nombre, precio_ars, precio_usd, time.time()))
        self.con.commit()


# --------------------------------------------------------------------------- Telegram

class Telegram:
    def __init__(self, sesion: requests.Session, token: str | None = None, chat_id: str | None = None):
        self.s = sesion
        self.token = token or os.environ.get("TELEGRAM_BOT_TOKEN")
        self.chat_id = chat_id or os.environ.get("TELEGRAM_CHAT_ID")

    @property
    def configurado(self) -> bool:
        return bool(self.token and self.chat_id)

    def resolver_chat_id(self, db: "BaseDatos") -> None:
        """Si no se configuró TELEGRAM_CHAT_ID, lo saca del último mensaje que recibió el bot
        (alcanza con mandarle "hola") y lo guarda en la base para las próximas corridas."""
        if self.chat_id or not self.token:
            return
        self.chat_id = db.kv_get("telegram_chat_id", 36500)
        if self.chat_id:
            return
        yo = self.s.get(f"https://api.telegram.org/bot{self.token}/getMe", timeout=30)
        info = yo.json().get("result") if yo.ok else None
        if isinstance(info, dict):
            log.info("Bot de Telegram: @%s", info.get("username"))
        r = self.s.get(f"https://api.telegram.org/bot{self.token}/getUpdates", timeout=30)
        if r.status_code == 409:
            raise RuntimeError("El bot usa Cloudflare (webhook): cargá el secreto TELEGRAM_CHAT_ID "
                               "con el número que te da el bot si le mandás /id.")
        r.raise_for_status()
        chats = [u[k]["chat"]["id"] for u in r.json().get("result", [])
                 for k in ("message", "edited_message", "channel_post") if k in u]
        if not chats:
            raise RuntimeError("No encontré el chat: mandale un mensaje a ese bot (el de arriba) y volvé a correr.")
        self.chat_id = str(chats[-1])
        db.kv_set("telegram_chat_id", self.chat_id)
        log.info("Chat de Telegram detectado y guardado")

    def enviar(self, texto: str) -> None:
        if not self.configurado:
            raise RuntimeError("Faltan TELEGRAM_BOT_TOKEN y/o TELEGRAM_CHAT_ID")
        r = self.s.post(
            f"https://api.telegram.org/bot{self.token}/sendMessage",
            data={"chat_id": self.chat_id, "text": texto, "parse_mode": "HTML",
                  "disable_web_page_preview": "true"},
            timeout=30,
        )
        if r.status_code == 429:  # límite de Telegram: esperar lo que pida y reintentar una vez
            time.sleep(int(r.json().get("parameters", {}).get("retry_after", 5)))
            return self.enviar(texto)
        r.raise_for_status()
