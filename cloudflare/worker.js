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
const MAX_RESULTADOS = 12;

const AYUDA =
  "🎮 Mandame el nombre de un juego o consola y te digo en qué tiendas está y a cuánto.\n" +
  "Ejemplos: <i>chrono trigger</i>, <i>zelda ocarina</i>, <i>pokemon red</i>, <i>consola ps2</i>\n" +
  "/id te dice tu número de chat.";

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
      return new Response(JSON.stringify(await r.json(), null, 2), { headers: { "content-type": "application/json" } });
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

async function responder(update, env) {
  const msg = update.message;
  const texto = (msg?.text || "").trim();
  if (!texto) return;
  const chat = msg.chat.id;

  const bajo = texto.toLowerCase();
  if (bajo.startsWith("/start") || bajo.startsWith("/ayuda") || bajo === "hola" || bajo === "ayuda") {
    return enviar(env, chat, AYUDA);
  }
  if (bajo.startsWith("/id")) return enviar(env, chat, `Tu número de chat es <code>${chat}</code>`);

  const consulta = bajo.startsWith("/buscar") ? texto.split(/\s+/).slice(1).join(" ") : texto.replace(/^\//, "");
  const cat = await catalogo(env);
  const resultados = buscar(consulta, cat.productos);
  return enviar(env, chat, armarRespuesta(consulta, resultados, cat));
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

function buscar(consulta, productos) {
  const q = simplificar(consulta);
  const palabras = q.split(" ").filter(Boolean);
  if (!palabras.length) return [];
  const res = productos.filter((p) => {
    const nombre = simplificar(p.n);
    const pn = new Set(nombre.split(" "));
    if (palabras.every((w) => pn.has(w))) return true;
    // Tolerar errores de tipeo palabra por palabra ("crono trigger").
    const lista = [...pn];
    return palabras.every((w) => lista.some((x) => x === w || (w.length >= 4 && parecido(w, x) >= 0.75)));
  });
  return res.sort((a, b) => a.p - b.p);
}

// ---------------------------------------------------------------- respuesta

const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const num = (x, dec = 0) =>
  x.toLocaleString("es-AR", { minimumFractionDigits: dec, maximumFractionDigits: dec });

// Mercado Libre no deja leer sus publicaciones desde servidores (la API de búsqueda está cerrada y la web
// bloquea a GitHub/Cloudflare), así que en vez de precios damos el link a la búsqueda ya armada.
function linkMercadoLibre(consulta) {
  const slug = simplificar(consulta).replace(/ /g, "-");
  return `🛒 <a href="https://listado.mercadolibre.com.ar/${encodeURIComponent(slug)}">Buscar "${esc(consulta)}" en Mercado Libre</a>`;
}

function armarRespuesta(consulta, resultados, cat) {
  if (!resultados.length) {
    return `🔍 No encontré <b>${esc(consulta)}</b> en ninguna de las tiendas.\nProbá con menos palabras (por ejemplo solo <i>ocarina</i>).\n\n${linkMercadoLibre(consulta)}`;
  }
  const tiendas = [...new Set(resultados.map((r) => r.t))].sort();
  const lineas = [`🔍 <b>${esc(consulta)}</b>: ${resultados.length} resultado(s) en ${tiendas.map(esc).join(", ")}`];
  const conRef = resultados.find((r) => r.pc);
  if (conRef) {
    const pc = conRef.pc;
    const partes = [["suelto", pc.l], ["completo", pc.cib], ["nuevo", pc.new]]
      .filter(([, v]) => v)
      .map(([t, v]) => `${t} US$${num(v, 2)}`);
    lineas.push(`📈 PriceCharting (${esc(pc.n)} [${esc(pc.c)}]): ${partes.join(" · ")}`);
  }
  lineas.push("");
  for (const r of resultados.slice(0, MAX_RESULTADOS)) {
    lineas.push(`• <a href="${esc(r.u)}">${esc(r.n)}</a>\n   ${esc(r.t)}: $${num(r.p)} (≈ US$${num(r.p / cat.dolar, 2)})`);
  }
  if (resultados.length > MAX_RESULTADOS) {
    lineas.push(`\n…y ${resultados.length - MAX_RESULTADOS} más. Probá una búsqueda más precisa.`);
  }
  const horas = (Date.now() / 1000 - cat.generado) / 3600;
  lineas.push("", linkMercadoLibre(consulta));
  lineas.push(`\n<i>Precios de hace ${horas < 24 ? Math.round(horas) + " h" : Math.round(horas / 24) + " día(s)"}.</i>`);
  return lineas.join("\n");
}

// ---------------------------------------------------------------- Telegram

function tg(env, metodo, cuerpo) {
  return fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/${metodo}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(cuerpo),
  });
}

function enviar(env, chat, texto) {
  return tg(env, "sendMessage", { chat_id: chat, text: texto, parse_mode: "HTML", disable_web_page_preview: true });
}
