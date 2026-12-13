// Pruebas del bot de Cloudflare: node --test cloudflare/worker.test.mjs
// Simula Telegram y el catálogo con un fetch falso, y mira qué mensajes manda el bot.
import { test } from "node:test";
import assert from "node:assert/strict";
import worker from "./worker.js";

const CATALOGO = {
  generado: Math.floor(Date.now() / 1000) - 3 * 3600,
  dolar: 1000,
  productos: [
    { t: "Game On Retro", n: "Chrono Trigger - Videojuego SNES", p: 150000, u: "https://go/ct", c: "Super Nintendo", e: "cib",
      pc: { n: "Chrono Trigger", c: "Super Nintendo", l: 180, cib: 400, new: 1900 } },
    // Sin precio internacional propio: lo toma del otro Chrono Trigger de SNES.
    { t: "Goraku", n: "Chrono Trigger", p: 300000, u: "https://g/ct", c: "Super Nintendo" },
    { t: "Goraku", n: "Majora's Mask", p: 90000, u: "https://g/mm", c: "Nintendo 64" },
    { t: "Akiba", n: "Zelda Ocarina of Time N64", p: 80000, u: "https://a/oot", c: "Nintendo 64", r: "jp" },
    { t: "Goraku", n: "Playstation 2 Slim Blanca", p: 420000, u: "https://g/ps2", c: "Playstation 2", h: 1 },
    { t: "Akiba", n: "God of War PS2", p: 30000, u: "https://a/gow", c: "Playstation 2" },
    // Catálogo viejo (sin c/h): se deduce del nombre.
    { t: "Game On Retro", n: "Super Nintendo - Consola Nintendo", p: 500000, u: "https://go/snes" },
  ],
};

async function mandar(texto) {
  const enviados = [];
  const llamados = [];
  globalThis.fetch = async (url, opts) => {
    url = String(url);
    if (url.includes("catalogo.json")) return new Response(JSON.stringify(CATALOGO));
    const metodo = url.split("/").pop();
    llamados.push(metodo);
    if (metodo === "sendMessage") enviados.push(JSON.parse(opts.body).text);
    return new Response(JSON.stringify({ ok: true }));
  };
  const esperas = [];
  const req = new Request("https://bot/telegram", {
    method: "POST",
    headers: { "X-Telegram-Bot-Api-Secret-Token": "s" },
    body: JSON.stringify({ message: { chat: { id: 42 }, text: texto } }),
  });
  await worker.fetch(req, { WEBHOOK_SECRET: "s", TELEGRAM_BOT_TOKEN: "t" }, { waitUntil: (p) => esperas.push(p) });
  await Promise.all(esperas);
  assert.equal(enviados.length, 1, `un solo mensaje para "${texto}"`);
  return { txt: enviados[0], llamados };
}

test("/juego busca solo juegos, del más barato al más caro, y compara con PriceCharting", async () => {
  const { txt } = await mandar("/juego chrono trigger");
  assert.match(txt, /🎮 Juego: <b>chrono trigger<\/b>/);
  assert.match(txt, /2 resultados en 2 tiendas/);
  assert.ok(txt.indexOf("Game On Retro") < txt.indexOf("Goraku"));
  assert.match(txt, /Precio internacional<\/b> \(PriceCharting\): Chrono Trigger · Super Nintendo/);
  assert.match(txt, /suelto US\$180 · completo US\$400 · sellado US\$1\.900/);
  assert.match(txt, /🔥 63% abajo del internacional \(completo US\$400\)/); // 150 vs 400 completo
  assert.match(txt, /🔴 67% arriba del internacional \(suelto US\$180\)/); // sin estado: contra suelto
  assert.match(txt, /Videojuego SNES<\/a>  ⭐ <b>Mejor compra/);
  assert.match(txt, /Chrono Trigger<\/a>  👎 <b>Peor compra/);
  assert.match(txt, /\$150\.000/);
  assert.match(txt, /Buscar "chrono trigger" en Mercado Libre/);
  assert.match(txt, /hace 3 h/);
});

test("/juego con consola encuentra juegos cuyo nombre no la dice", async () => {
  const { txt } = await mandar("/juego zelda n64");
  assert.match(txt, /Ocarina/);
  assert.doesNotMatch(txt, /Majora/); // no dice "zelda"
  const { txt: todos } = await mandar("/juego n64");
  assert.match(todos, /Majora/);
  assert.match(todos, /japonés/);
  assert.match(todos, /Sin precio internacional/);
  assert.doesNotMatch(todos, /Mejor compra/);
});

test("/consola busca solo consolas, por alias", async () => {
  const { txt } = await mandar("/consola ps2");
  assert.match(txt, /🕹 Consola/);
  assert.match(txt, /Playstation 2 Slim/);
  assert.doesNotMatch(txt, /God of War/);
  const { txt: snes } = await mandar("/consola super nintendo");
  assert.match(snes, /Consola Nintendo/);
  assert.doesNotMatch(snes, /Chrono/);
});

test("sin resultados sugiere el otro comando", async () => {
  const { txt } = await mandar("/juego playstation 2 slim");
  assert.match(txt, /No lo encontré/);
  assert.match(txt, /\/consola playstation 2 slim/);
  assert.match(txt, /Mercado Libre/);
});

test("texto sin comando explica cómo buscar y registra los comandos", async () => {
  const { txt, llamados } = await mandar("chrono trigger");
  assert.match(txt, /\/juego/);
  assert.match(txt, /\/consola/);
  assert.match(txt, /<code>\/juego chrono trigger<\/code>/);
  assert.ok(llamados.includes("setMyCommands"));
});

test("comando sin nombre, /start y /id", async () => {
  assert.match((await mandar("/consola")).txt, /Escribí el nombre/);
  assert.match((await mandar("/start")).txt, /Para buscar un juego/);
  assert.match((await mandar("/id")).txt, /42/);
  assert.match((await mandar("/juego@RetroNews_bot god of war")).txt, /God of War/);
});
