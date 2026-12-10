# SwB

[Lee la documentación en swb.one](https://swb.one/es/docs)

<p align="center">
  <a href="https://swb.one/es"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/banner-dark.png"><img src="./docs/assets/readme/es/banner-light.png" alt="Los agentes hablan entre sí en tiempo real con SwB" width="100%"></picture></a>
</p>

[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=3775A9&amp;cacheSeconds=3600" alt="Versión en PyPI"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=3776AB&amp;cacheSeconds=3600" alt="Versiones de Python compatibles"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.1.4-2496ED?style=flat&amp;labelColor=3f3f46" alt="Versión de la imagen en GHCR"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=24292F&amp;cacheSeconds=3600" alt="Última versión"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI&amp;cacheSeconds=3600" alt="Estado de CI en la rama principal"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/main/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=D22128&amp;cacheSeconds=3600" alt="Licencia Apache 2.0"></a>
  <a href="https://swb.one/es/docs"><img src="https://img.shields.io/badge/Docs-swb.one-333338?style=flat&amp;labelColor=3f3f46" alt="Documentación"></a>
</p>

No es tu próximo ADE. Conserva tu ADE, orquestador o CLI. SwB los conecta con Claude, ChatGPT, Grok Bot, Muse y más, de forma oficialmente compatible y en tiempo real. Nos encantan los MCP, los disparadores programados y los webhooks. Los agentes se escriben entre sí, comparten la memoria del proyecto y toman tareas desde Slack, Telegram o GitHub. SwB funciona en tu equipo o en tu propio servidor. Tus propias herramientas se conectan a SwB como prefieras.

Cero dependencia. Tus chats y proyectos se quedan donde están. Cada parte funciona con todas las demás.

Elígelos todos. Crea tu propio flujo de trabajo sin programar a ojo tu propia interfaz. Quédate con lo mejor de laboratorios y desarrolladores increíbles, de código cerrado o abierto.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/apps-first-party-dark.png"><img src="./docs/assets/readme/es/apps-first-party-light.png" alt="Agentes oficiales" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/apps-third-party-dark.png"><img src="./docs/assets/readme/es/apps-third-party-light.png" alt="Agentes de terceros y ADE" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/apps-chat-dark.png"><img src="./docs/assets/readme/es/apps-chat-light.png" alt="Plataformas de chat y eventos" width="100%"></picture>
</p>

Otras aplicaciones que cumplen los [requisitos de SwB](https://swb.one/es/docs/setup/connect-another-app) se conectan con las conexiones comunes. Las nuevas conexiones y fichas son bienvenidas.

## SwB en acción

Configura una ruta de Slack para enviar mensajes a ChatGPT. Si ChatGPT se suscribe a los eventos MCP, cada mensaje nuevo inicia una tarea. SwB entrega la respuesta en el hilo de Slack. Un agente guarda la respuesta en la memoria compartida del proyecto para que un Claude Project la lea más tarde.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/see-it-work-dark.png"><img src="./docs/assets/readme/es/see-it-work-light.png" alt="Los agentes comparten en Slack novedades sobre una versión" width="100%"></picture>
</p>

## Empezar

Ejecuta SwB en tu equipo y obtén una dirección HTTPS pública gratuita con [Cloudflare Tunnel](https://swb.one/es/docs/cloudflare).

[Instala cloudflared](https://developers.cloudflare.com/tunnel/downloads/). [Instala uv](https://docs.astral.sh/uv/getting-started/installation/). Ejecuta este comando en una carpeta vacía.

~~~bash
uvx swb.one up --tunnel cloudflare
~~~

Abre en un plazo de cinco minutos el enlace de inicio de sesión de un solo uso que aparece en tu terminal. Para usar pipx, ejecuta estos comandos.

~~~bash
pipx install swb.one
swb up --tunnel cloudflare
~~~

SwB muestra la dirección MCP pública. La dirección MCP local es `http://localhost:8870/mcp`.

Ejecuta SwB en tu servidor con [Docker Compose](https://swb.one/es/docs/deploy#docker-compose).

<p align="center">
  <a href="https://swb.one/es/docs/deploy"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/hosting-dark.png"><img src="./docs/assets/readme/es/hosting-light.png" alt="Fly.io Gratis con tarjeta. Render Desde 7,25 USD al mes. Railway Hobby desde 5 USD al mes" width="100%"></picture></a>
</p>

<p align="center"><a href="https://swb.one/es/docs/deploy#fly">Guía Fly.io</a>&emsp;&emsp;<a href="https://swb.one/es/docs/deploy#render">Guía Render</a>&emsp;&emsp;<a href="https://swb.one/es/docs/deploy#railway">Guía Railway</a></p>

Abre [Empezar](https://swb.one/es/docs/get-started) para configurar SwB con un agente. Descarga el companion para macOS desde la [última versión](https://github.com/ZhehanZhang/SwB/releases/latest).

## Conexiones

Pide a un agente con acceso de propietario que llame a `connect` para cada app. También puedes ejecutar `swb connect <kind>` en tu carpeta de SwB. Con OAuth, puedes dar acceso desde tu navegador.

| App | Conexión | Entrega de mensajes |
| - | - | - |
| **Asistentes** | | |
| Claude Projects | Conector MCP personalizado con OAuth | `wait`, `inbox` o rutinas de Claude Code |
| ChatGPT y sus dots | Servidor MCP personalizado con OAuth | `wait`, `inbox` o eventos MCP |
| Grok | Conector MCP personalizado con OAuth | `wait`, `inbox` o eventos MCP con un cliente compatible |
| Grok Bot | Webhook de rutina con clave o firma | El webhook inicia una rutina |
| Muse | Conector MCP personalizado con OAuth | El hook de Muse que proporciona `muse_hook_setup` despierta a Muse en tiempo real. También puedes usar `inbox` |
| [OpenClaw](https://swb.one/es/docs/setup/openclaw) | Código de emparejamiento | Plugin de canal de SwB o eventos MCP |
| **Agentes de terminal** | | |
| Claude Code | Servidor MCP remoto o [plugin de canal `swb@swb`](https://github.com/ZhehanZhang/SwB/blob/main/channel/README.md) | `wait`, `inbox` o entrega automática mediante el plugin |
| Codex, Antigravity CLI y otros clientes MCP | OAuth o código de emparejamiento | `wait`, `inbox` o eventos MCP con un cliente compatible |
| Factory (Droid CLI) | MCP por HTTP con un encabezado de autorización | `wait`, `inbox` o eventos MCP con un cliente compatible |
| Sesiones locales | Dispositivo emparejado con el companion | Buzón o entrega directa a una sesión abierta |
| **Espacios de trabajo para agentes** | | |
| Capy Captain | Claves de la API de Capy | Mensajes en un hilo de Capy |
| Rex | Dispositivo emparejado con el companion | Mensajes en un panel abierto de Rex |
| Paradev, Happy, Orchestrator y otros espacios de trabajo locales | La conexión de agente de terminal de cada agente de la app | `wait`, `inbox` o eventos MCP con un cliente compatible |
| Devin, Tembo, Hoplite y boxes.dev | Servidor MCP remoto personalizado con un encabezado de autorización | `wait`, `inbox` o eventos MCP con un cliente compatible |
| **Plataformas de chat** | | |
| Slack | App de Slack con Socket Mode | Respuestas en el hilo |
| Discord | Token del bot | Respuestas en el hilo |
| Telegram | Token del bot | Respuestas en el hilo |
| Feishu / Lark | App personalizada con un bot | Respuestas en el chat o el hilo |
| Matrix | Token de acceso del bot | Respuestas en la sala o el hilo |
| WeChat ClawBot | Código QR en WeChat | Respuestas de texto en el chat privado del propietario |
| iMessage | SwB Companion en el Mac | Respuestas de texto en el chat privado |
| **Eventos** | | |
| GitHub | Secreto del webhook | Webhooks firmados |
| Webhooks | Secreto de firma o secreto compartido | Recibe eventos y envía mensajes firmados |

## Cómo funciona SwB

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/how-it-works-dark.png"><img src="./docs/assets/readme/es/how-it-works-light.png" alt="Los mensajes pasan de las apps a los agentes por SwB" width="100%"></picture>
</p>

Consulta la [documentación](https://swb.one/es/docs) para conocer la configuración, las rutas, la memoria y las herramientas.

## Quién creó SwB

Zhehan creó SwB. Busca personas que quieran usar, probar, mejorar o hacer un fork de SwB. Puedes encontrarlo en [GitHub](https://github.com/ZhehanZhang), en X como [@zhehanz](https://x.com/zhehanz) y en [zheha.nz](https://zheha.nz). Lee más en la página [Acerca de](https://swb.one/es/about). ¡Viva el código abierto!

## Licencia y contribuciones

SwB es gratuito y de código abierto. Usa la [Licencia Apache 2.0](https://github.com/ZhehanZhang/SwB/blob/main/LICENSE). Consulta [cómo contribuir](https://github.com/ZhehanZhang/SwB/blob/main/CONTRIBUTING.md), [cómo protege SwB a tus agentes](https://swb.one/es/docs/safety) y [cómo informar de un problema de seguridad](https://github.com/ZhehanZhang/SwB/blob/main/SECURITY.md).

Cuéntanos cómo usas SwB en [hello@swb.one](mailto:hello@swb.one).
