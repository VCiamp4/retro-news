# Bot al instante con Cloudflare (gratis)

El bot responde en segundos: Cloudflare recibe tus mensajes de Telegram y busca en el catálogo que GitHub
publica todos los días a las 21 hs. Plan gratis: 100.000 consultas por día, sobra.

## Opción conectando GitHub

En **Workers & Pages → Create → Import a repository**, elegí `retro-news` y en la configuración poné:
- **Project name:** `retro-news`
- **Root directory / Path:** `cloudflare`
- **Deploy command:** `npx wrangler deploy` (el que viene por defecto)

Después seguí desde el paso 4 de abajo (secretos y `/setup`). Cada cambio en el repo se publica solo.

## Pasos a mano (unos 10 minutos)

1. Creá una cuenta gratis en https://dash.cloudflare.com/sign-up (alcanza con mail y contraseña).
2. En el menú de la izquierda: **Compute (Workers)** → **Workers & Pages** → **Create** → **Create Worker**
   (plantilla "Hello World"). Ponele de nombre `retro-news` y tocá **Deploy**.
3. Tocá **Edit code**, borrá todo lo que hay, pegá el contenido de [`worker.js`](worker.js) y tocá **Deploy**.
4. Volvé al Worker → **Settings** → **Variables and Secrets** → **Add**, y cargá dos, ambas de tipo *Secret*:
   - `TELEGRAM_BOT_TOKEN`: el token de BotFather (el mismo que cargaste en GitHub).
   - `WEBHOOK_SECRET`: una clave que inventes, solo letras y números (por ejemplo `retro2026clave`).
   Tocá **Deploy** para guardar.
5. Abrí en el navegador (cambiando lo que corresponde):
   `https://retro-news.<tu-subdominio>.workers.dev/setup?clave=<tu WEBHOOK_SECRET>`
   La dirección exacta del Worker aparece arriba en su página. Tiene que decir `"ok": true`.
6. Mandale al bot `/juego chrono trigger` o `/consola ps2`. Listo.

## Cómo se busca

- `/juego <nombre>`: solo juegos. Se puede sumar la consola para achicar (`/juego zelda n64`).
- `/consola <nombre>`: solo consolas (`/consola ps2`, `/consola game boy color`).
- Texto sin comando: el bot explica cómo buscar.

Cada resultado muestra tienda, consola, estado y región (si la tienda los aclara), precio en pesos y dólares,
y la diferencia con el precio internacional de PriceCharting (🔥 30% o más abajo, 🟢 abajo, ⚪ igual,
🟠/🔴 arriba). Se marcan la mejor y la peor compra. El menú de comandos de Telegram se carga solo
(también al abrir `/setup`).

Pruebas: `node --test cloudflare/worker.test.mjs`.

Para volver atrás (que responda GitHub cada 10 minutos), abrí
`https://api.telegram.org/bot<TOKEN>/deleteWebhook`.
