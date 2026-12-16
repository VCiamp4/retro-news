// Bot de Telegram "Retro news" en Cloudflare Workers: responde al instante las consultas por juegos.
// Lee el catálogo que GitHub publica todos los días a las 21 hs (rama "datos" del repo).
//
// Variables (Settings -> Variables and Secrets del Worker):
//   TELEGRAM_BOT_TOKEN  (secreto)  token de BotFather
//   WEBHOOK_SECRET      (secreto)  una clave inventada, solo letras y números
//   CATALOGO_URL        (opcional) por defecto el catálogo de VCiamp4/retro-news
//   GITHUB_TOKEN        (secreto, opcional) solo si el repo es privado: token de GitHub de solo lectura
//
// Para conectarlo con Telegram, después de publicarlo abrí una vez:
//   https://<tu-worker>.workers.dev/setup?clave=<WEBHOOK_SECRET>

const CATALOGO_URL_DEFAULT =
  "https://raw.githubusercontent.com/VCiamp4/retro-news/datos/catalogo.json";
const CATALOGO_API_URL_DEFAULT =
  "https://api.github.com/repos/VCiamp4/retro-news/contents/catalogo.json?ref=datos";
const MAX_RESULTADOS = 5;
const MAX_POR_TIENDA = 2; // para que entren varias tiendas en los 5

const AYUDA =
  "🎮 <b>Retro news</b>: buscá en Goraku, Game On, Retro Family, Akiba, Museum Games y Videogamers_.\n\n" +
  "<b>Para buscar un juego</b>\n" +
  "/juego y el nombre. Podés sumar la consola para achicar:\n" +
  "• <code>/juego chrono trigger</code>\n" +
  "• <code>/juego zelda n64</code>\n\n" +
  "<b>Para buscar una consola</b>\n" +
  "/consola y el nombre:\n" +
  "• <code>/consola ps2</code>\n" +
  "• <code>/consola game boy color</code>\n\n" +
  "Te muestro las 5 mejores publicaciones (las más baratas, de varias tiendas, agrupadas por consola), " +
  "si está más barato o más caro que afuera (PriceCharting) y botones para buscarlo en Mercado Libre.\n\n" +
  "/id te dice tu número de chat.";

// Comandos que Telegram muestra en el menú del bot (botón "/" al lado del teclado).
const COMANDOS = [
  { command: "juego", description: "Buscar un juego: /juego chrono trigger" },
  { command: "consola", description: "Buscar una consola: /consola ps2" },
  { command: "ayuda", description: "Cómo buscar" },
  { command: "id", description: "Tu número de chat" },
];

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);

    if (url.pathname === "/setup") {
      if (url.searchParams.get("clave") !== env.WEBHOOK_SECRET) return new Response("Clave incorrecta", { status: 403 });
      const r = await tg(env, "setWebhook", {
        url: `${url.origin}/telegram`,
        secret_token: env.WEBHOOK_SECRET,
        allowed_updates: ["message"],
      });
      const c = await tg(env, "setMyCommands", { commands: COMANDOS });
      const cuerpo = { webhook: await r.json(), comandos: await c.json() };
      return new Response(JSON.stringify(cuerpo, null, 2), { headers: { "content-type": "application/json" } });
    }

    if (url.pathname === "/telegram" && request.method === "POST") {
      if (request.headers.get("X-Telegram-Bot-Api-Secret-Token") !== env.WEBHOOK_SECRET) {
        return new Response("no", { status: 403 });
      }
      const update = await request.json();
      ctx.waitUntil(responder(update, env).catch((e) => console.error(e)));
      return new Response("ok");
    }

    return new Response("Bot Retro news funcionando 🎮");
  },
};

// "/juego@RetroNews_bot zelda" -> { comando: "juego", resto: "zelda" }
function leerComando(texto) {
  const m = texto.match(/^\/([a-zA-Z_]+)(?:@\w+)?\s*([\s\S]*)$/);
  return m ? { comando: m[1].toLowerCase(), resto: m[2].trim() } : { comando: null, resto: texto };
}

async function responder(update, env) {
  const msg = update.message;
  const texto = (msg?.text || "").trim();
  if (!texto) return;
  const chat = msg.chat.id;
  const { comando, resto } = leerComando(texto);

  if (comando === "id") return enviar(env, chat, `Tu número de chat es <code>${chat}</code>`);

  // "/buscar" queda por compatibilidad: busca juegos y consolas juntos.
  const tipos = { juego: "juego", juegos: "juego", consola: "consola", consolas: "consola", buscar: "todo" };
  const tipo = tipos[comando];
  if (!tipo) {
    // Texto suelto o comando desconocido: explicar cómo buscar (y dejar el menú de comandos al día).
    const comandos = tg(env, "setMyCommands", { commands: COMANDOS }).catch(() => {});
    const saludo = comando === "start" || comando === "ayuda" || comando === "help";
    const sugerencia = !comando && resto
      ? `\n\n👉 ¿Buscabas esto? <code>/juego ${esc(resto)}</code> o <code>/consola ${esc(resto)}</code>`
      : "";
    const intro = saludo ? "" : "Para buscar usá un comando 👇\n\n";
    await enviar(env, chat, intro + AYUDA + sugerencia);
    return comandos;
  }
  if (!resto) {
    const ej = tipo === "consola" ? "/consola ps2" : "/juego chrono trigger";
    return enviar(env, chat, `Escribí el nombre después del comando, por ejemplo: <code>${ej}</code>`);
  }

  const cat = await catalogo(env);
  const resultados = buscar(resto, cat.productos, tipo).map((r) => ({ ...r }));
  completarReferencias(resultados);
  await completarConPriceCharting(resto, resultados, tipo);
  return enviar(env, chat, armarRespuesta(resto, resultados, cat, tipo), botones(resto));
}

async function catalogo(env) {
  // Repo privado: con GITHUB_TOKEN (token de solo lectura) se lee por la API de GitHub.
  const r = env.GITHUB_TOKEN
    ? await fetch(env.CATALOGO_API_URL || CATALOGO_API_URL_DEFAULT, {
        headers: {
          Authorization: `Bearer ${env.GITHUB_TOKEN}`,
          Accept: "application/vnd.github.raw+json",
          "User-Agent": "retro-news-bot",
        },
      })
    : await fetch(env.CATALOGO_URL || CATALOGO_URL_DEFAULT, { cf: { cacheTtl: 600 } });
  if (!r.ok) throw new Error(`No pude leer el catálogo: ${r.status}`);
  return r.json();
}

// ---------------------------------------------------------------- búsqueda

function simplificar(t) {
  return t
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/&/g, " and ")
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

// Parecido entre 0 y 1 (distancia de Levenshtein), para tolerar errores de tipeo.
function parecido(a, b) {
  if (!a.length || !b.length) return 0;
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
    prev = cur;
  }
  return 1 - prev[b.length] / Math.max(a.length, b.length);
}

// Alias de consolas (ya simplificados) -> nombre que usa el catálogo (el de PriceCharting).
const CONSOLAS = {
  "snes": "Super Nintendo", "super nintendo": "Super Nintendo", "super famicom": "Super Famicom", "sfc": "Super Famicom",
  "n64": "Nintendo 64", "nintendo 64": "Nintendo 64",
  "gamecube": "Gamecube", "game cube": "Gamecube", "ngc": "Gamecube", "gc": "Gamecube",
  "wii": "Wii", "wii u": "Wii U", "wiiu": "Wii U",
  "switch": "Nintendo Switch", "nintendo switch": "Nintendo Switch",
  "gameboy": "GameBoy", "game boy": "GameBoy", "gb": "GameBoy",
  "gameboy color": "GameBoy Color", "game boy color": "GameBoy Color", "gbc": "GameBoy Color",
  "gameboy advance": "GameBoy Advance", "game boy advance": "GameBoy Advance", "gba": "GameBoy Advance",
  "nintendo ds": "Nintendo DS", "nds": "Nintendo DS", "ds": "Nintendo DS",
  "3ds": "Nintendo 3DS", "nintendo 3ds": "Nintendo 3DS",
  "ps1": "Playstation", "psx": "Playstation", "psone": "Playstation", "ps one": "Playstation",
  "playstation": "Playstation", "playstation 1": "Playstation",
  "ps2": "Playstation 2", "playstation 2": "Playstation 2",
  "ps3": "Playstation 3", "playstation 3": "Playstation 3",
  "ps4": "Playstation 4", "playstation 4": "Playstation 4",
  "ps5": "Playstation 5", "playstation 5": "Playstation 5",
  "psp": "PSP", "vita": "Playstation Vita", "ps vita": "Playstation Vita", "psvita": "Playstation Vita",
};
const ALIAS_POR_LARGO = Object.keys(CONSOLAS).sort((a, b) => b.length - a.length);
const PALABRAS_CONSOLA = /\b(consola|consolas|console|system)\b/;

// Busca un alias de consola dentro de un texto simplificado. Devuelve [consola, texto sin el alias].
function detectarConsola(simple) {
  const t = ` ${simple} `;
  for (const alias of ALIAS_POR_LARGO) {
    if (t.includes(` ${alias} `)) return [CONSOLAS[alias], t.replace(` ${alias} `, " ").trim()];
  }
  return [null, simple];
}

const esHardware = (p) => (p.h !== undefined ? !!p.h : PALABRAS_CONSOLA.test(simplificar(p.n)));
const consolaDe = (p) => p.c || detectarConsola(simplificar(p.n))[0];

// Todas las palabras buscadas están en el nombre (tolerando errores de tipeo: "crono trigger").
function coincide(palabras, nombre) {
  return palabras.every((w) => nombre.some((x) => x === w || (w.length >= 4 && parecido(w, x) >= 0.75)));
}

// tipo: "juego" (solo juegos), "consola" (solo consolas) o "todo".
// Si la búsqueda nombra una consola ("zelda n64"), también entran los productos de esa consola
// aunque su nombre no la diga (algunas tiendas la ponen solo en la categoría).
// Palabras de relleno que la gente escribe ("star wars racer de n64") y no están en los nombres.
const RELLENO = new Set(["de", "del", "el", "la", "los", "las", "para", "en", "juego", "videojuego"]);

// Título comparable: palabras del nombre sin sufijos de tienda ni relleno, ordenadas.
// "Star Wars Racer: Episode 1 - Videojuego N64" y "Star Wars Episode 1 Racer" dan lo mismo.
const titulo = (n) =>
  [...new Set(simplificar(nombreCorto(n).replace(/\([^)]*\)/g, " ")).split(" ").filter((w) => w && !["the", "of", "i", "1"].includes(w)))]
    .sort()
    .join(" ");

function buscar(consulta, productos, tipo = "todo") {
  const q = simplificar(consulta).split(" ").filter((w) => w && !RELLENO.has(w)).join(" ");
  const palabras = q.split(" ").filter(Boolean);
  if (!palabras.length) return [];
  const [consola, resto] = detectarConsola(q);
  const sinConsola = resto.split(" ").filter(Boolean);
  const res = productos.filter((p) => {
    const hw = esHardware(p);
    if ((tipo === "juego" && hw) || (tipo === "consola" && !hw)) return false;
    const nombre = simplificar(p.n).split(" ");
    if (coincide(palabras, nombre)) return true;
    return !!consola && consolaDe(p) === consola && coincide(sinConsola, nombre);
  });
  // Si nombra una consola, también entran los que la tienda no dice de qué consola son (Goraku a veces no
  // la pone), pero solo si son el mismo título que uno de esa consola: "Star Wars Episode 1 Racer".
  if (consola && sinConsola.length) {
    const titulos = new Set(res.map((p) => titulo(p.n)));
    for (const p of productos) {
      if (consolaDe(p) || res.includes(p)) continue;
      const hw = esHardware(p);
      if ((tipo === "juego" && hw) || (tipo === "consola" && !hw)) continue;
      if (titulos.has(titulo(p.n)) && coincide(sinConsola, simplificar(p.n).split(" "))) res.push(p);
    }
  }
  // El mismo producto puede aparecer en dos categorías de la tienda (con distinto link): va una sola vez.
  const vistos = new Set();
  return res
    .sort((a, b) => a.p - b.p)
    .filter((p) => {
      const clave = `${p.t}|${p.n}|${p.p}`;
      return !vistos.has(clave) && vistos.add(clave);
    });
}

// ---------------------------------------------------------------- respuesta

const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const num = (x, dec = 0) =>
  x.toLocaleString("es-AR", { minimumFractionDigits: dec, maximumFractionDigits: dec });
const usd = (x) => `US$${num(x)}`;

const ESTADOS = { loose: "suelto", cib: "completo", new: "sellado" };
const REGIONES = { jp: "japonés", pal: "PAL" };

// Mercado Libre no deja leer sus publicaciones desde servidores (la API de búsqueda está cerrada y la web
// bloquea a GitHub/Cloudflare), así que en vez de precios damos el link a la búsqueda ya armada.
function urlMercadoLibre(consulta) {
  const slug = simplificar(consulta).replace(/ /g, "-");
  return `https://listado.mercadolibre.com.ar/${encodeURIComponent(slug)}`;
}

const urlPriceCharting = (consulta) =>
  `https://www.pricecharting.com/search-products?type=prices&q=${encodeURIComponent(consulta)}`;

// Botones debajo del mensaje (en el celular se tocan más fácil que un link en el texto).
function botones(consulta) {
  return {
    inline_keyboard: [[
      { text: "🛒 Mercado Libre", url: urlMercadoLibre(consulta) },
      { text: "🌎 PriceCharting", url: urlPriceCharting(consulta) },
    ]],
  };
}

function preciosPC(pc) {
  return [["suelto", pc.l], ["completo", pc.cib], ["sellado", pc.new]]
    .filter(([, v]) => v)
    .map(([t, v]) => `${t} ${usd(v)}`)
    .join(" · ");
}

// Precio de referencia internacional (PriceCharting) para un resultado, según el estado que dice la tienda
// (si no lo dice, contra "suelto", que es el más bajo y por lo tanto la comparación más exigente).
function referencia(r) {
  const pc = r.pc || r.pcInferido;
  if (!pc) return null;
  const valor = { loose: pc.l, cib: pc.cib, new: pc.new };
  const estado = r.e && valor[r.e] ? r.e : "loose";
  return valor[estado] ? { usd: valor[estado], estado, pc } : null;
}

// Diferencia contra el precio internacional: positivo = más barato acá, negativo = más caro.
function diferencia(r, dolar) {
  const ref = referencia(r);
  return ref ? 1 - r.p / dolar / ref.usd : null;
}

// Algunas tiendas no tienen el precio internacional de un producto pero sí de otro igual (mismo juego y
// consola): se lo prestamos, así se pueden comparar todos.
function completarReferencias(resultados) {
  const porConsola = new Map();
  for (const r of resultados) {
    if (!r.pc) continue;
    const c = consolaDe(r);
    if (!porConsola.has(c)) porConsola.set(c, new Map());
    porConsola.get(c).set(`${r.pc.n}|${r.pc.c}`, r.pc);
  }
  for (const r of resultados) {
    if (r.pc) continue;
    const refs = porConsola.get(consolaDe(r));
    if (!refs || refs.size !== 1) continue;
    const pc = [...refs.values()][0];
    const palabras = simplificar(pc.n).split(" ").filter((w) => w && w !== "the");
    if (coincide(palabras, simplificar(r.n).split(" "))) r.pcInferido = pc;
  }
}

// Cuánto saldría traerlo de afuera: precio internacional + envío, más IVA (hasta US$400 por envío solo se
// paga IVA). Al dólar oficial, pagando con dólares propios (con tarjeta en pesos se suma la percepción del 30%).
// Los valores vienen del catálogo (config.toml, sección [importacion]).
function costoImportar(usdRef, cat) {
  const imp = cat.importar || { envio_usd: 20, iva: 0.21 };
  return (usdRef + imp.envio_usd) * (1 + imp.iva) * cat.dolar;
}

// Semáforo según la diferencia con el precio internacional.
function semaforo(dif) {
  if (dif === null) return "▫️";
  if (dif >= 0.3) return "🔥";
  if (dif >= 0.05) return "🟢";
  if (dif > -0.05) return "⚪";
  if (dif > -0.3) return "🟠";
  return "🔴";
}

function textoDiferencia(dif) {
  const pct = Math.round(Math.abs(dif) * 100);
  if (dif >= 0.05) return `${pct}% más barato`;
  if (dif > -0.05) return "igual que afuera";
  return `${pct}% más caro`;
}

// Las tiendas repiten en el nombre lo que ya mostramos aparte (consola, región, estado):
// "Zelda - Videojuego GB", "Bomberman Hero - Nintendo 64 N64 NTSC-J Japón (cartucho suelto)".
const SUFIJO_REDUNDANTE = /\b(videojuego|juego|consola|ntsc|pal|cib|cartucho|jap[oó]n|usado|nuevo|sellado)\b/i;
function nombreCorto(n) {
  let nombre = n.trim();
  const i = nombre.lastIndexOf(" - ");
  if (i > 0) {
    const sufijo = nombre.slice(i + 3);
    if (SUFIJO_REDUNDANTE.test(sufijo) || detectarConsola(simplificar(sufijo))[0]) nombre = nombre.slice(0, i);
  }
  return nombre.replace(/\s*\((usado|nuevo|jap|japon|japonés)\)\s*$/i, "").trim() || n;
}

// Dos líneas por resultado: precio y comparación arriba (lo que se mira primero), qué es y dónde abajo.
// conRef: si el precio internacional no está en el título del grupo, se aclara contra qué se compara.
function item(r, dolar, marca, conRef) {
  const dif = diferencia(r, dolar);
  let linea1 = `${semaforo(dif)} <b>$${num(r.p)}</b> ≈ ${usd(r.p / dolar)}`;
  if (dif !== null) {
    const ref = referencia(r);
    linea1 += ` · ${textoDiferencia(dif)}`;
    if (conRef) linea1 += ` (afuera ${ESTADOS[ref.estado]} ${usd(ref.usd)})`;
  }
  if (marca) linea1 += `  ${marca}`;
  const detalles = [r.t, ESTADOS[r.e], REGIONES[r.r]].filter(Boolean).map(esc).join(" · ");
  return `${linea1}\n    <a href="${esc(r.u)}">${esc(nombreCorto(r.n))}</a> · ${detalles}`;
}

// Alias corto de cada consola, para sugerir cómo achicar la búsqueda ("/juego zelda n64").
const ALIAS_CORTO = {};
for (const [alias, c] of Object.entries(CONSOLAS)) {
  if (!ALIAS_CORTO[c] || alias.length < ALIAS_CORTO[c].length) ALIAS_CORTO[c] = alias;
}

const SIN_CONSOLA = "Consola sin aclarar (fijate en la tienda)";
const LIMITE_TELEGRAM = 4000; // Telegram corta en 4096 caracteres (dejamos margen).

function armarRespuesta(consulta, resultados, cat, tipo = "todo") {
  const que = { juego: "🎮", consola: "🕹", todo: "🔍" }[tipo];
  if (!resultados.length) {
    const otro = tipo === "juego" ? "consola" : tipo === "consola" ? "juego" : null;
    const hayOtro = otro && buscar(consulta, cat.productos, otro).length;
    return (
      `${que} <b>${esc(consulta)}</b>\n\n😕 No lo encontré en ninguna tienda.\n` +
      (hayOtro ? `👉 Sí hay resultados con <code>/${otro} ${esc(consulta)}</code>\n` : "") +
      "Probá con menos palabras (por ejemplo solo <i>ocarina</i>), o buscalo en Mercado Libre con el botón de abajo."
    );
  }
  resultados = resultados.map((r) => ({ ...r }));
  completarReferencias(resultados);
  // Telegram corta en 4096 caracteres: si no entra, mostramos menos resultados.
  for (let n = MAX_RESULTADOS; n > 1; n--) {
    const txt = respuestaCon(consulta, resultados, n, cat, tipo);
    if (txt.length <= LIMITE_TELEGRAM) return txt;
  }
  return respuestaCon(consulta, resultados, 1, cat, tipo).slice(0, LIMITE_TELEGRAM);
}

// Las mejores publicaciones: las más baratas, pero con a lo sumo MAX_POR_TIENDA por tienda mientras haya
// otras tiendas con el mismo juego (si no, una sola tienda con muchas copias tapa a las demás).
function elegirMostrados(resultados, cuantos) {
  const elegidos = [];
  const porTienda = new Map();
  for (const r of resultados) {
    if (elegidos.length >= cuantos) break;
    if ((porTienda.get(r.t) || 0) >= MAX_POR_TIENDA) continue;
    elegidos.push(r);
    porTienda.set(r.t, (porTienda.get(r.t) || 0) + 1);
  }
  for (const r of resultados) {
    if (elegidos.length >= cuantos) break;
    if (!elegidos.includes(r)) elegidos.push(r);
  }
  return elegidos.sort((a, b) => a.p - b.p);
}

function respuestaCon(consulta, resultados, cuantos, cat, tipo) {
  const que = { juego: "🎮", consola: "🕹", todo: "🔍" }[tipo];
  const comando = { juego: "/juego", consola: "/consola", todo: "/buscar" }[tipo];
  const mostrados = elegirMostrados(resultados, cuantos);
  const dolar = cat.dolar;

  const tiendas = new Set(resultados.map((r) => r.t)).size;
  const cabecera = [
    `${que} <b>${esc(consulta)}</b>`,
    `${resultados.length} resultado${resultados.length === 1 ? "" : "s"} en ${tiendas} tienda${tiendas === 1 ? "" : "s"}` +
      (resultados.length > mostrados.length
        ? `. Los ${mostrados.length} más baratos, de varias tiendas:`
        : resultados.length > 1 ? ", del más barato al más caro" : ""),
  ];

  // Mejor compra: la que más abajo está del internacional, solo si de verdad está abajo.
  // Peor compra: la que más arriba está, solo si de verdad está arriba y hay con qué compararla.
  const comparados = mostrados.filter((r) => diferencia(r, dolar) !== null);
  const orden = [...comparados].sort((a, b) => diferencia(b, dolar) - diferencia(a, dolar));
  const marcas = new Map();
  const mejor = orden[0];
  if (mejor && diferencia(mejor, dolar) >= 0.05) {
    marcas.set(mejor, "⭐");
    const pct = Math.round(diferencia(mejor, dolar) * 100);
    cabecera.push(
      "",
      `⭐ <b>Mejor compra:</b> $${num(mejor.p)} en ${esc(mejor.t)}, ${pct}% más barato que afuera` +
        ` (${esc(nombreCorto(mejor.n))}${consolaDe(mejor) ? `, ${esc(consolaDe(mejor))}` : ""})`,
    );
  }
  const peor = orden[orden.length - 1];
  if (comparados.length >= 2 && peor !== mejor && diferencia(peor, dolar) <= -0.05) marcas.set(peor, "👎");

  // Agrupar por consola (en el orden del más barato de cada una); cada grupo con su precio internacional
  // si todos sus resultados se comparan contra la misma ficha de PriceCharting.
  const grupos = new Map();
  for (const r of mostrados) {
    const c = consolaDe(r) || SIN_CONSOLA;
    if (!grupos.has(c)) grupos.set(c, []);
    grupos.get(c).push(r);
  }
  // Los que no sabemos de qué consola son, al final.
  if (grupos.has(SIN_CONSOLA) && grupos.size > 1) {
    const otros = grupos.get(SIN_CONSOLA);
    grupos.delete(SIN_CONSOLA);
    grupos.set(SIN_CONSOLA, otros);
  }
  const vivo = mostrados.some((r) => r.pcEnVivo) ? " (PriceCharting, consultado recién)" : "";
  const bloques = [];
  for (const [consola, items] of grupos) {
    const refs = new Map(items.map((r) => r.pc || r.pcInferido).filter(Boolean).map((pc) => [`${pc.n}|${pc.c}`, pc]));
    const lineas = [`<b>${esc(consola)}</b>`];
    const unaRef = refs.size === 1 ? [...refs.values()][0] : null;
    if (unaRef) {
      lineas.push(`🌎 Afuera${vivo}: ${preciosPC(unaRef)}`);
      // Traerlo, en el estado del más barato del grupo (sin dato, suelto).
      const ref = items.map(referencia).find(Boolean);
      if (ref) {
        lineas.push(`✈️ Traerlo ${ESTADOS[ref.estado]} saldría ≈ $${num(costoImportar(ref.usd, cat))} (con envío e IVA)`);
      }
    }
    for (const r of items) lineas.push(item(r, dolar, marcas.get(r), !unaRef));
    bloques.push(lineas.join("\n"));
  }

  const pie = [];
  if (resultados.length > cuantos) {
    const top = consolaPrincipal(resultados) || consolaDe(resultados[0]);
    const yaTieneConsola = detectarConsola(simplificar(consulta))[0];
    const ejemplo = top && ALIAS_CORTO[top] && !yaTieneConsola
      ? `, por ejemplo <code>${comando} ${esc(consulta)} ${ALIAS_CORTO[top]}</code>`
      : "";
    pie.push(`…y ${resultados.length - cuantos} más. Sumá palabras o la consola para achicar${ejemplo}.`);
  }
  if (!comparados.length) pie.push("🌎 Todavía no tengo precio internacional (PriceCharting) para estos.");
  const horas = (Date.now() / 1000 - cat.generado) / 3600;
  const hace = horas < 24 ? `${Math.max(1, Math.round(horas))} h` : `${Math.round(horas / 24)} día(s)`;
  const leyenda = comparados.length ? "\n🔥 30%+ más barato · 🟢 más barato · ⚪ igual · 🟠🔴 más caro que afuera" +
    (marcas.size ? " · ⭐ mejor / 👎 peor compra" : "") : "";
  pie.push(`<i>Precios de hace ${hace} · dólar oficial $${num(dolar)}${leyenda}</i>`);

  return [cabecera.join("\n"), ...bloques, pie.join("\n")].join("\n\n");
}

// ---------------------------------------------------------------- PriceCharting en el momento

// Si ningún resultado trae precio internacional en el catálogo (PriceCharting solo se consulta de noche para
// los juegos de la lista), lo buscamos ahora en la web pública de PriceCharting. Una sola consulta por
// búsqueda, con caché de un día en Cloudflare. Si falla o tarda, se responde igual sin precio.
const PC_BASE = "https://www.pricecharting.com";
const PALABRAS_VACIAS = new Set(["the", "of", "a", "and", "legend"]);

const sinEtiquetas = (h) =>
  h.replace(/<[^>]*>/g, " ")
    .replace(/&#39;|&#x27;|&apos;/g, "'")
    .replace(/&amp;/g, "&")
    .replace(/&quot;/g, '"')
    .replace(/&nbsp;/g, " ")
    .replace(/\s+/g, " ")
    .trim();

function dolares(h) {
  const m = h && sinEtiquetas(h).match(/\$\s*([\d,]+(?:\.\d+)?)/);
  return m ? parseFloat(m[1].replace(/,/g, "")) : null;
}

// Página de resultados de búsqueda (o la del producto, cuando hay uno solo y PriceCharting redirige).
function parsearPC(html) {
  const refs = [];
  for (const fila of html.split(/<tr[^>]*\bid="product-/).slice(1)) {
    const bloque = fila.split(/<\/tr>/)[0];
    const titulo = bloque.match(/<td[^>]*class="[^"]*\btitle\b[^"]*"[^>]*>[\s\S]*?<a[^>]*>([\s\S]*?)<\/a>/);
    if (!titulo) continue;
    const celda = (clase) => (bloque.match(new RegExp(`<td[^>]*class="[^"]*\\b${clase}\\b[^"]*"[^>]*>([\\s\\S]*?)</td>`)) || [])[1];
    refs.push({
      n: sinEtiquetas(titulo[1]),
      c: sinEtiquetas(celda("console") || ""),
      l: dolares(celda("used_price")),
      cib: dolares(celda("cib_price")),
      new: dolares(celda("new_price")),
    });
  }
  if (refs.length) return refs;
  const h1 = html.match(/<h1[^>]*id="product_name"[^>]*>([\s\S]*?)<\/h1>/);
  if (h1) {
    const c = sinEtiquetas((h1[1].match(/<a[^>]*>([\s\S]*?)<\/a>/) || [])[1] || "");
    let n = sinEtiquetas(h1[1]);
    if (c && n.endsWith(c)) n = n.slice(0, -c.length).trim();
    const precio = (id) => dolares((html.match(new RegExp(`id="${id}"[^>]*>([\\s\\S]*?)</td>`)) || [])[1]);
    refs.push({ n, c, l: precio("used_price"), cib: precio("complete_price"), new: precio("new_price") });
  }
  return refs;
}

const palabrasClave = (t) => simplificar(t).split(" ").filter((w) => w && !PALABRAS_VACIAS.has(w));

// Elige el resultado de PriceCharting que corresponde a la búsqueda y a la consola de los productos.
function elegirPC(refs, consulta, consola) {
  const [, resto] = detectarConsola(simplificar(consulta));
  const buscadas = palabrasClave(resto);
  let mejor = null;
  let puntaje = -Infinity;
  for (const ref of refs) {
    if (!ref.l && !ref.cib && !ref.new) continue;
    if (consola && simplificar(ref.c) !== simplificar(consola)) continue;
    const nombre = palabrasClave(ref.n);
    if (!coincide(buscadas, nombre)) continue;
    // Preferir el nombre más corto (la versión común antes que "[Player's Choice]" o "Master Quest").
    const p = -(nombre.length - buscadas.length) - (ref.n.includes("[") ? 2 : 0);
    if (p > puntaje) [mejor, puntaje] = [ref, p];
  }
  return mejor;
}

async function buscarPC(consulta, consola) {
  const q = `${detectarConsola(simplificar(consulta))[1]} ${consola || ""}`.trim();
  const url = `${PC_BASE}/search-products?type=prices&q=${encodeURIComponent(q)}`;
  const r = await fetch(url, {
    headers: {
      "User-Agent": "Mozilla/5.0 (compatible; retro-news-bot)",
      "Accept-Language": "en-US,en;q=0.9",
    },
    cf: { cacheTtl: 86400, cacheEverything: true },
    signal: AbortSignal.timeout(6000),
  });
  if (!r.ok) throw new Error(`PriceCharting ${r.status}`);
  return parsearPC(await r.text());
}

// La consola más común entre los resultados (los que no son japoneses ni PAL, que en PriceCharting son otra ficha).
function consolaPrincipal(resultados) {
  const cuenta = new Map();
  for (const r of resultados) {
    const c = consolaDe(r);
    if (c && !r.r) cuenta.set(c, (cuenta.get(c) || 0) + 1);
  }
  return [...cuenta].sort((a, b) => b[1] - a[1])[0]?.[0] || null;
}

async function completarConPriceCharting(consulta, resultados, tipo) {
  if (tipo === "consola" || !resultados.length) return;
  const mostrados = elegirMostrados(resultados, MAX_RESULTADOS);
  if (mostrados.some((r) => r.pc || r.pcInferido)) return;
  const consola = consolaPrincipal(mostrados) || detectarConsola(simplificar(consulta))[0];
  let ref = null;
  try {
    ref = elegirPC(await buscarPC(consulta, consola), consulta, consola);
  } catch (e) {
    console.error("PriceCharting en el momento falló:", e.message);
    return;
  }
  if (!ref) return;
  const palabras = palabrasClave(ref.n);
  for (const r of resultados) {
    if (r.pc || r.r) continue;
    const c = consolaDe(r);
    if (consola && c && c !== consola) continue;
    if (coincide(palabras, simplificar(r.n).split(" "))) {
      r.pcInferido = ref;
      r.pcEnVivo = true;
    }
  }
}

// ---------------------------------------------------------------- Telegram

function tg(env, metodo, cuerpo) {
  return fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/${metodo}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(cuerpo),
  });
}

function enviar(env, chat, texto, teclado) {
  const cuerpo = { chat_id: chat, text: texto, parse_mode: "HTML", disable_web_page_preview: true };
  if (teclado) cuerpo.reply_markup = teclado;
  return tg(env, "sendMessage", cuerpo);
}
