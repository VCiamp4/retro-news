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

let paginaPC = "<html></html>";
const pedidosPC = [];

async function mandar(texto) {
  const enviados = [];
  const teclados = [];
  const llamados = [];
  globalThis.fetch = async (url, opts) => {
    url = String(url);
    if (url.includes("catalogo.json")) return new Response(JSON.stringify(CATALOGO));
    if (url.includes("pricecharting.com")) {
      pedidosPC.push(url);
      return new Response(paginaPC);
    }
    const metodo = url.split("/").pop();
    llamados.push(metodo);
    if (metodo === "sendMessage") {
      const cuerpo = JSON.parse(opts.body);
      enviados.push(cuerpo.text);
      teclados.push(cuerpo.reply_markup);
    }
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
  assert.ok(enviados[0].length <= 4096, "entra en un mensaje de Telegram");
  return { txt: enviados[0], llamados, teclado: teclados[0] };
}

test("/juego busca solo juegos, del más barato al más caro, y compara con PriceCharting", async () => {
  const { txt, teclado } = await mandar("/juego chrono trigger");
  assert.match(txt, /🎮 <b>chrono trigger<\/b>/);
  assert.match(txt, /2 resultados en 2 tiendas/);
  assert.ok(txt.indexOf("Game On Retro") < txt.indexOf("Goraku"));
  // Agrupado por consola, con el precio internacional una sola vez en el título del grupo.
  assert.match(txt, /<b>Super Nintendo<\/b>\n🌎 Afuera: suelto US\$180 · completo US\$400 · sellado US\$1\.900/);
  // Precio y comparación en la primera línea; nombre (sin "- Videojuego SNES"), tienda y estado en la segunda.
  assert.match(txt, /🔥 <b>\$150\.000<\/b> ≈ US\$150 · 63% más barato  ⭐\n.*>Chrono Trigger<\/a> · Game On Retro · completo/); // 150 vs 400 completo
  assert.match(txt, /🔴 <b>\$300\.000<\/b> ≈ US\$300 · 67% más caro  👎/); // sin estado: contra suelto
  // Cuánto saldría traerlo, en el estado del más barato: (400 + 20 de envío) × 1,21 de IVA × dólar 1000.
  assert.match(txt, /sellado US\$1\.900\n✈️ Traerlo completo saldría ≈ \$508\.200 \(con envío e IVA\)/);
  assert.doesNotMatch(txt, /Videojuego SNES/);
  assert.match(txt, /⭐ <b>Mejor compra:<\/b> \$150\.000 en Game On Retro, 63% más barato que afuera \(Chrono Trigger, Super Nintendo\)/);
  assert.match(txt, /hace 3 h/);
  const [ml, pc] = teclado.inline_keyboard[0];
  assert.equal(ml.url, "https://listado.mercadolibre.com.ar/chrono-trigger");
  assert.match(pc.url, /pricecharting\.com\/search-products\?type=prices&q=chrono%20trigger/);
});

test("/juego con consola encuentra juegos cuyo nombre no la dice", async () => {
  const { txt } = await mandar("/juego zelda n64");
  assert.match(txt, /Ocarina/);
  assert.doesNotMatch(txt, /Majora/); // no dice "zelda"
  const { txt: todos } = await mandar("/juego n64");
  assert.match(todos, /Majora/);
  assert.match(todos, /japonés/);
  assert.match(todos, /▫️ <b>\$90\.000/);
  assert.match(todos, /Todavía no tengo precio internacional/);
  assert.doesNotMatch(todos, /Mejor compra|⭐|👎/);
});

test("/consola busca solo consolas, por alias", async () => {
  const { txt } = await mandar("/consola ps2");
  assert.match(txt, /🕹 <b>ps2<\/b>/);
  assert.match(txt, /Playstation 2 Slim/);
  assert.doesNotMatch(txt, /God of War/);
  const { txt: snes } = await mandar("/consola super nintendo");
  assert.match(snes, /go\/snes/);
  assert.doesNotMatch(snes, /Chrono/);
});

test("sin resultados sugiere el otro comando", async () => {
  const { txt } = await mandar("/juego playstation 2 slim");
  assert.match(txt, /No lo encontré/);
  assert.match(txt, /\/consola playstation 2 slim/);
  assert.match(txt, /Mercado Libre/);
  const { teclado } = await mandar("/juego playstation 2 slim");
  assert.match(teclado.inline_keyboard[0][0].url, /mercadolibre/);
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

test("sin precio en el catálogo lo busca en PriceCharting en el momento", async () => {
  CATALOGO.productos.push(
    { t: "Goraku", n: "The Legend of Zelda: Ocarina of Time", p: 75000, u: "https://g/oot1" },
    { t: "Goraku", n: "Zelda Ocarina Of Time", p: 52000, u: "https://g/oot2", c: "Nintendo 64" },
  );
  paginaPC = `<table><tbody>
<tr id="product-1" data-product="1"><td class="title" title="1"><a href="/game/nintendo-64/zelda-ocarina-of-time-master-quest">Zelda Ocarina of Time Master Quest</a></td><td class="console">Nintendo 64</td>
<td class="price numeric used_price"><span class="js-price">$90.00</span></td><td class="price numeric cib_price"><span class="js-price">$200.00</span></td><td class="price numeric new_price"><span class="js-price"></span></td></tr>
<tr id="product-2" data-product="2"><td class="title" title="2"><a href="/game/nintendo-64/zelda-ocarina-of-time">Zelda Ocarina of Time</a></td><td class="console">Nintendo 64</td>
<td class="price numeric used_price"><span class="js-price">$40.00</span></td><td class="price numeric cib_price"><span class="js-price">$120.50</span></td><td class="price numeric new_price"><span class="js-price">$1,500.00</span></td></tr>
<tr id="product-3"><td class="title"><a href="/game/gamecube/zelda-ocarina-of-time">Zelda Ocarina of Time</a></td><td class="console">Gamecube</td>
<td class="price numeric used_price"><span class="js-price">$30.00</span></td><td class="price numeric cib_price"></td><td class="price numeric new_price"></td></tr>
</tbody></table>`;
  const { txt } = await mandar("/juego zelda ocarina of time");
  assert.ok(pedidosPC.some((u) => u.includes("q=zelda%20ocarina%20of%20time%20Nintendo%2064")));
  assert.match(txt, /🌎 Afuera \(PriceCharting, consultado recién\): suelto US\$40 · completo US\$121 · sellado US\$1\.500/);
  // Los dos de Goraku se comparan; el japonés de Akiba no (en PriceCharting es otra ficha).
  assert.match(txt, /🔴 <b>\$52\.000<\/b> ≈ US\$52 · 30% más caro\n/);
  assert.match(txt, /🔴 <b>\$75\.000<\/b> ≈ US\$75 · \d+% más caro  👎/);
  assert.match(txt, /▫️ <b>\$80\.000<\/b> ≈ US\$80\n/);
  assert.doesNotMatch(txt, /Mejor compra/); // ninguno está abajo del internacional

  // Si el catálogo ya trae el precio, no consulta PriceCharting.
  pedidosPC.length = 0;
  await mandar("/juego chrono trigger");
  assert.equal(pedidosPC.length, 0);

  // Página de producto (un solo resultado) y PriceCharting caído.
  paginaPC = `<h1 id="product_name" class="chart_title">Zelda Ocarina of Time <a href="/console/nintendo-64">Nintendo 64</a></h1>
<td id="used_price"><span class="price js-price">$41.00</span></td><td id="complete_price"><span class="price js-price">$99.00</span></td><td id="new_price"><span class="price js-price">-</span></td>`;
  assert.match((await mandar("/juego zelda ocarina of time")).txt, /suelto US\$41 · completo US\$99/);
  paginaPC = "error";
  assert.match((await mandar("/juego zelda ocarina of time")).txt, /Todavía no tengo precio internacional/);
});

test("muchos resultados: agrupa por consola, sugiere cómo achicar y no se pasa del largo de Telegram", async () => {
  const guardados = CATALOGO.productos;
  CATALOGO.productos = [
    ...guardados,
    ...Array.from({ length: 30 }, (_, i) => ({
      t: "Retro Family", n: `Mario Party ${i} ${"edición especial ".repeat(20)}- Nintendo 64 N64 NTSC-J Japón (cartucho suelto)`,
      p: 10000 + i, u: `https://rf/mp${i}`, c: "Nintendo 64", e: "loose", r: "jp",
    })),
  ];
  try {
    const { txt } = await mandar("/juego mario party");
    assert.match(txt, /<b>Nintendo 64<\/b>/);
    assert.match(txt, /…y \d+ más.*<code>\/juego mario party n64<\/code>/);
    const { txt: corto } = await mandar("/juego n64");
    // Nombres larguísimos: muestra menos resultados para no pasarse de 4096 caracteres (lo chequea mandar()).
    assert.match(corto, /Mario Party 0 edición/);
    assert.doesNotMatch(corto, /Mario Party 9 /);
    assert.doesNotMatch(corto, /Videojuego|NTSC/);
  } finally {
    CATALOGO.productos = guardados;
  }
});

test("con consola también trae los que la tienda no aclara, y tolera 'de'", async () => {
  CATALOGO.productos.push(
    { t: "Game On Retro", n: "Star Wars Episode 1: Racer - Videojuego N64", p: 49088, u: "https://go/swr", c: "Nintendo 64" },
    { t: "Game On Retro", n: "Star Wars Episode I: Racer - Videojuego Switch", p: 126225, u: "https://go/swrs", c: "Nintendo Switch" },
    { t: "Goraku", n: "Star Wars Episode 1 Racer", p: 40000, u: "https://g/swr" },
  );
  for (const q of ["/juego star wars racer n64", "/juego star wars racer de n64"]) {
    const { txt } = await mandar(q);
    assert.match(txt, /2 resultados en 2 tiendas/, q);
    assert.match(txt, /<b>Nintendo 64<\/b>[\s\S]*Game On Retro[\s\S]*<b>Consola sin aclarar[\s\S]*Goraku/, q);
    assert.doesNotMatch(txt, /Switch/, q);
  }
});

test("muestra 5 publicaciones y no deja que una tienda tape a las demás", async () => {
  const guardados = CATALOGO.productos;
  CATALOGO.productos = [
    ...Array.from({ length: 6 }, (_, i) => ({ t: "Game On Retro", n: `Crash Bandicoot ${i}`, p: 10000 + i, u: `https://go/c${i}`, c: "Playstation" })),
    { t: "Goraku", n: "Crash Bandicoot", p: 30000, u: "https://g/c", c: "Playstation" },
    { t: "Akiba", n: "Crash Bandicoot", p: 40000, u: "https://a/c", c: "Playstation" },
  ];
  try {
    const { txt } = await mandar("/juego crash bandicoot");
    assert.match(txt, /8 resultados en 3 tiendas\. Los 5 más baratos, de varias tiendas:/);
    assert.equal((txt.match(/ · Game On Retro/g) || []).length, 3); // 2 por tienda + 1 para completar
    assert.match(txt, /Goraku/);
    assert.match(txt, /Akiba/);
    assert.match(txt, /…y 3 más/);
  } finally {
    CATALOGO.productos = guardados;
  }
});
