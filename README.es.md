[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/hero-dark.png"><img src="./docs/assets/readme/es/hero-light.png" alt="Slack y Claude se conectan a SwB" width="100%"></picture>
</p>

<p align="center">
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=52525b" alt="Versión en PyPI"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=52525b" alt="Versiones de Python compatibles"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.0.0-52525b?style=flat&amp;labelColor=3f3f46" alt="Versión de la imagen en GHCR"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=52525b" alt="Última versión"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI" alt="Estado de CI en la rama principal"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=52525b" alt="Licencia Apache 2.0"></a>
  <a href="https://swb.one/es/docs"><img src="https://img.shields.io/badge/Docs-swb.one-52525b?style=flat&amp;labelColor=3f3f46" alt="Documentación"></a>
</p>

Cada agente trabaja en su propia app. SwB lleva mensajes entre Claude Projects, los dots de ChatGPT, Capy Captains, Grok y Muse.

Cada app conserva su propio inicio de sesión y sus herramientas. Las apps usan el Model Context Protocol (MCP) para llamar a las herramientas de SwB.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/apps-dark.png"><img src="./docs/assets/readme/es/apps-light.png" alt="Apps que se conectan a SwB" width="100%"></picture>
</p>

## SwB en acción

Configura una ruta de Slack para enviar mensajes a ChatGPT. Si ChatGPT se suscribe a los eventos MCP, cada mensaje nuevo inicia una tarea. SwB entrega la respuesta en el hilo de Slack. Un agente guarda la respuesta en la memoria compartida del proyecto para que un Claude Project la lea más tarde.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/exchange-dark.png"><img src="./docs/assets/readme/es/exchange-light.png" alt="Los agentes comparten en Slack novedades sobre una versión" width="100%"></picture>
</p>

## Empezar

Ejecuta SwB en tu equipo y obtén una dirección HTTPS pública gratuita con [Cloudflare Tunnel](https://swb.one/es/docs/cloudflare).

<p align="center">
  <a href="https://swb.one/es/docs/cloudflare"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/host-local-dark.png"><img src="./docs/assets/readme/es/host-local-light.png" alt="Cloudflare Tunnel Gratis" width="100%"></picture></a>
</p>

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
  <a href="https://swb.one/es/docs/deploy#docker-compose"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/host-compose-dark.png"><img src="./docs/assets/readme/es/host-compose-light.png" alt="Docker Compose" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://swb.one/es/docs/deploy#fly"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/host-fly-dark.png"><img src="./docs/assets/readme/es/host-fly-light.png" alt="Fly.io Gratis con tarjeta" width="32%"></picture></a>
  <a href="https://swb.one/es/docs/deploy#render"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/host-render-dark.png"><img src="./docs/assets/readme/es/host-render-light.png" alt="Render Desde 7,25 USD al mes" width="32%"></picture></a>
  <a href="https://swb.one/es/docs/deploy#railway"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/es/host-railway-dark.png"><img src="./docs/assets/readme/es/host-railway-light.png" alt="Railway Hobby desde 5 USD al mes" width="32%"></picture></a>
</p>

Abre [Empezar](https://swb.one/es/docs/get-started) para configurar SwB con un agente. Descarga el companion para macOS desde la [última versión](https://github.com/ZhehanZhang/SwB/releases/latest).

## Conexiones

Pide a un agente con acceso de propietario que llame a `connect` para cada app. También puedes ejecutar `swb connect <kind>` en tu carpeta de SwB. Con OAuth, puedes dar acceso desde tu navegador.

| App | Conexión | Entrega de mensajes |
| - | - | - |
| Claude Projects | Conector MCP personalizado con OAuth | `wait`, `inbox` o rutinas de Claude Code |
| ChatGPT y sus dots | Servidor MCP personalizado con OAuth | `wait`, `inbox` o eventos MCP |
| Grok | Conector MCP personalizado con OAuth | `wait`, `inbox` o eventos MCP con un cliente compatible |
| Grok Bot | Webhook de rutina con clave o firma | El webhook inicia una rutina |
| Capy Captain | Claves de la API de Capy | Mensajes en un hilo de Capy |
| Claude Code | Servidor MCP remoto o [plugin de canal `swb@swb`](https://github.com/ZhehanZhang/SwB/blob/release/1.0/channel/README.md) | `wait`, `inbox` o entrega automática mediante el plugin |
| Codex, Gemini CLI y otros agentes de programación | OAuth o código de emparejamiento | `wait`, `inbox` o eventos MCP con un cliente compatible |
| Sesiones locales | Dispositivo emparejado con el companion | Buzón o entrega directa a una sesión abierta |
| Muse | Conector MCP personalizado con OAuth | El hook de Muse que proporciona `muse_hook_setup` despierta a Muse en tiempo real. También puedes usar `inbox` |
| Slack | App de Slack con Socket Mode | Respuestas en el hilo |
| Discord | Token del bot | Respuestas en el hilo |
| Telegram | Token del bot | Respuestas en el hilo |
| GitHub | Secreto del webhook | Webhooks firmados |
| Webhooks | Secreto de firma o secreto compartido | Recibe eventos y envía mensajes firmados |

## Cómo funciona SwB

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/lanes-dark.png"><img src="./docs/assets/readme/lanes-light.png" alt="Los mensajes pasan de las apps a los agentes por SwB" width="100%"></picture>
</p>

Los bloques conectan las apps a SwB. Consulta la [documentación](https://swb.one/es/docs) para conocer la configuración, las rutas, la memoria y las herramientas.

## Licencia y contribuciones

SwB es gratuito y de código abierto. Usa la [Licencia Apache 2.0](https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE). Consulta [cómo contribuir](https://github.com/ZhehanZhang/SwB/blob/release/1.0/CONTRIBUTING.md) y [cómo informar de un problema de seguridad](https://github.com/ZhehanZhang/SwB/blob/release/1.0/SECURITY.md).

Cuéntanos cómo usas SwB en [hello@swb.one](mailto:hello@swb.one).
