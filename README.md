# Buscador de ofertas retro 🎮

**Consultas:** mandale al bot el nombre de un juego o consola (por ejemplo `chrono trigger` o `consola ps2`) y te
responde en qué tiendas está y a cuánto, más el precio de referencia de PriceCharting. Responde al instante desde Cloudflare
(ver [`cloudflare/README.md`](cloudflare/README.md)). `python -m retro_ofertas --consultas` queda como alternativa sin Cloudflare.
Las consultas usan el catálogo que se lee todos los días a las 21 hs.

Recorre tiendas argentinas de juegos retro (Retro Family, Game On Retro, Goraku, Akiba, Museum Games, Videogamers_, Evergames, Coolgames, Game Center, Game City, Soy Gamer), busca cada juego en
PriceCharting, pasa el precio de ARS a USD con el dólar oficial y avisa por Telegram los que estén bastante
por debajo del valor de referencia. No repite avisos: un mismo producto solo vuelve a avisar si baja de precio.

## Instalar

```bash
python3 -m venv .venv && source .venv/bin/activate   # Python 3.11 o más nuevo
pip install -r requirements.txt
```

## Probar sin mandar nada

```bash
python -m retro_ofertas --sin-enviar                 # todas las tiendas, imprime las ofertas
python -m retro_ofertas --sin-enviar --tienda akiba  # una sola tienda
python -m retro_ofertas --sin-enviar -v              # muestra también los juegos sin match en PriceCharting
```

Solo se analizan los **juegos conocidos y consolas de `lista.toml`** (unos 170 juegos y 17 consolas); el resto
de los productos se ignora. Agregá o sacá títulos de esa lista cuando quieras. Para analizar todo, borrá la línea
`lista = "lista.toml"` del config. PriceCharting se consulta de a uno, cada 2 s, y las siguientes corridas usan la
caché (`ofertas.sqlite3`), así que son mucho más rápidas.

Además, cada corrida busca el precio de **los demás juegos de las plataformas del alcance** (`plataformas` en
`lista.toml`), de a 300 por vez (`python -m retro_ofertas --completar`, `completar_por_corrida` en el config),
los más caros primero. Esos precios duran 14 días; con ellos los juegos fuera de la lista también entran en el top
y en las respuestas del bot.

**Traerlo saldría**: el bot muestra cuánto costaría importar el juego: (precio de PriceCharting + envío) × IVA, al
dólar del config (sección `[importacion]`: envío US$20, IVA 21%; hasta US$400 por envío se paga solo IVA). Pagando
con tarjeta en pesos se suma la percepción del 30%.

## Avisos por Telegram

1. Hablale a [@BotFather](https://t.me/BotFather), mandá `/newbot` y copiá el token.
2. Mandale cualquier mensaje a tu bot y abrí `https://api.telegram.org/bot<TOKEN>/getUpdates` para ver tu `chat.id`.
3. Corré:

```bash
export TELEGRAM_BOT_TOKEN="123456:ABC..."
export TELEGRAM_CHAT_ID="123456789"
python -m retro_ofertas
```

## Correr todos los días a las 21 hs

Cada corrida mira qué productos son **nuevos** (o bajaron de precio) desde la anterior, los compara con
PriceCharting y manda **un solo mensaje** con las mejores ofertas (hasta 15, ordenadas por descuento).
La primera corrida de cada tienda analiza todo el catálogo y manda un resumen inicial.

**Opción A: GitHub Actions (la que se usa, no necesita la compu prendida).** El repo es público para tener minutos ilimitados; el token del bot queda guardado como secreto y no se ve.
1. Subí esta carpeta a un repositorio **privado** de GitHub.
2. En el repo: Settings → Secrets and variables → Actions → agregá `TELEGRAM_BOT_TOKEN`. Mandale un mensaje
   cualquiera al bot: en la primera corrida el programa detecta tu chat solo y lo recuerda
   (`TELEGRAM_CHAT_ID` es opcional).
3. Listo: `.github/workflows/diario.yml` corre todos los días a las 21 hs de Argentina. En la pestaña Actions
   hay un botón "Run workflow" para probarlo a mano.

**Opción B: en tu compu (tiene que estar prendida a las 21 hs).**
- Mac/Linux, con `crontab -e` (si la compu está en hora de Argentina):
  `0 21 * * * cd /ruta/retro-ofertas && TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... .venv/bin/python -m retro_ofertas`
- Windows: Programador de tareas → Crear tarea básica → Diariamente 21:00 → Iniciar programa
  `C:\ruta\retro-ofertas\.venv\Scripts\python.exe` con argumentos `-m retro_ofertas` e "Iniciar en" la carpeta
  (las variables de Telegram cargalas antes con `setx TELEGRAM_BOT_TOKEN ...` y `setx TELEGRAM_CHAT_ID ...`).

## Configuración (`config.toml`)

| Opción | Qué hace | Valor inicial |
|---|---|---|
| `ofertas.umbral_descuento` | Mínimo % por debajo de PriceCharting para entrar al top (opcional; sin él, el top ordena por mejor relación aunque esté por encima) | sin umbral |
| `ofertas.min_valor_referencia_usd` | Ignora juegos que valen menos que esto | `10` |
| `ofertas.max_por_resumen` | Tamaño del top (consolas y juegos mezclados, por mayor descuento) | `10` |
| `ofertas.repetir_avisadas` | Si el top puede repetir ofertas ya avisadas (sin 🆕) | `true` |
| `general.cada_dias` | Cada cuántos días se manda el top | `2` |
| `general.actualizar_catalogo_diario` | Releer las tiendas todos los días (para las consultas) | `true` |
| `general.solo_novedades` | Analizar solo lo nuevo o lo que bajó de precio (con `false` el top mira todo el catálogo) | `false` |
| `ofertas.min_similitud` | Qué tan parecido tiene que ser el nombre para aceptar el match | `0.80` |
| `cambio.tipo` | `oficial`, `blue`, `tarjeta`, `mep` o `fijo` (de dolarapi.com, valor venta) | `oficial` |
| `cambio.valor_fijo` | Se usa si `tipo = "fijo"` o si dolarapi no responde | `1450` |
| `tiendas[].descuento_transferencia` | Aplica el descuento por transferencia al precio de lista | Game On 15%, Akiba 10% |
| `tiendas[].excluir` | Palabras que descartan un producto (figuras, consolas, etc.) | |
| `tiendas[].leer_ficha` | Lee la descripción de cada producto para sacar región y caja/manual | Goraku |

Los precios de PriceCharting se leen de su web pública (gratis). Si algún día pagás la suscripción, con
`export PRICECHARTING_TOKEN=...` usa la API oficial.

## Suposiciones

- **Estado:** si la tienda no dice "CIB", "completo" o "sellado", se compara contra el precio *loose* (suelto),
  que es el más bajo: así no aparecen ofertas falsas, pero se pueden escapar algunas.
- **Región:** si no dice JAP/PAL, se asume USA (NTSC-U).
- **Match:** se busca en PriceCharting con el título limpio + consola y solo se acepta un resultado de la misma consola
  y con nombre parecido. Si la consola no se puede deducir, se exige un parecido más alto.
- **Consolas:** un producto cuenta como consola si el nombre dice "consola"/"console" o si viene de una categoría
  de consolas. Se compara contra el precio de la consola sola (o completa en caja si lo dice). Los nombres de búsqueda
  en PriceCharting (`buscar` en `lista.toml`) no los pude verificar en vivo.
- **Stock:** se usa el JSON de variantes de Tiendanube (`available`); los productos sin stock no avisan.
- Se agregan pausas entre páginas (1 s) y entre consultas a PriceCharting (2 s) para no cargar los sitios.

## Tests

```bash
pip install pytest && python -m pytest -q
```
