[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/hero-dark.png"><img src="./docs/assets/readme/fr/hero-light.png" alt="Slack et Claude se branchent sur SwB" width="100%"></picture>
</p>

<p align="center">
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=52525b" alt="Version sur PyPI"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=52525b" alt="Versions de Python prises en charge"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.0.0-52525b?style=flat&amp;labelColor=3f3f46" alt="Version de l’image sur GHCR"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=52525b" alt="Dernière version"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI" alt="État de la CI sur la branche principale"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=52525b" alt="Licence Apache 2.0"></a>
  <a href="https://swb.one/fr/docs"><img src="https://img.shields.io/badge/Docs-swb.one-52525b?style=flat&amp;labelColor=3f3f46" alt="Documentation"></a>
</p>

Chaque agent travaille dans son application. SwB transmet les messages entre Claude Projects, les dots ChatGPT, les Capy Captains, Grok et Muse.

Chaque application garde son mode de connexion et ses outils. Les applications utilisent le Model Context Protocol (MCP) pour appeler les outils SwB.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/apps-dark.png"><img src="./docs/assets/readme/fr/apps-light.png" alt="Apps reliées à SwB" width="100%"></picture>
</p>

## SwB en action

Configurez une route Slack pour envoyer des messages à ChatGPT. Si ChatGPT est abonné aux événements MCP, chaque nouveau message lance une tâche. SwB transmet la réponse dans le fil Slack. Un agent enregistre la réponse dans la mémoire partagée du projet pour qu’un Claude Project puisse la lire plus tard.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/exchange-dark.png"><img src="./docs/assets/readme/fr/exchange-light.png" alt="Des agents partagent des nouvelles d’une version dans Slack" width="100%"></picture>
</p>

## Commencer

Lancez SwB sur votre ordinateur et obtenez une adresse HTTPS publique gratuite avec [Cloudflare Tunnel](https://swb.one/fr/docs/cloudflare).

<p align="center">
  <a href="https://swb.one/fr/docs/cloudflare"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/host-local-dark.png"><img src="./docs/assets/readme/fr/host-local-light.png" alt="Cloudflare Tunnel Gratuit" width="100%"></picture></a>
</p>

[Installez cloudflared](https://developers.cloudflare.com/tunnel/downloads/). [Installez uv](https://docs.astral.sh/uv/getting-started/installation/). Exécutez cette commande dans un dossier vide.

~~~bash
uvx swb.one up --tunnel cloudflare
~~~

Dans les cinq minutes, ouvrez le lien de connexion à usage unique affiché dans votre terminal. Pour utiliser pipx, exécutez ces commandes.

~~~bash
pipx install swb.one
swb up --tunnel cloudflare
~~~

SwB affiche l’adresse MCP publique. L’adresse MCP locale est `http://localhost:8870/mcp`.

Lancez SwB sur votre serveur avec [Docker Compose](https://swb.one/fr/docs/deploy#docker-compose).

<p align="center">
  <a href="https://swb.one/fr/docs/deploy#docker-compose"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/host-compose-dark.png"><img src="./docs/assets/readme/fr/host-compose-light.png" alt="Docker Compose" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://swb.one/fr/docs/deploy#fly"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/host-fly-dark.png"><img src="./docs/assets/readme/fr/host-fly-light.png" alt="Fly.io Gratuit avec une carte" width="32%"></picture></a>
  <a href="https://swb.one/fr/docs/deploy#render"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/host-render-dark.png"><img src="./docs/assets/readme/fr/host-render-light.png" alt="Render Dès 7,25 $ US par mois" width="32%"></picture></a>
  <a href="https://swb.one/fr/docs/deploy#railway"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/host-railway-dark.png"><img src="./docs/assets/readme/fr/host-railway-light.png" alt="Railway Hobby dès 5 $ US par mois" width="32%"></picture></a>
</p>

Ouvrez [Commencer](https://swb.one/fr/docs/get-started) pour configurer SwB avec un agent. Téléchargez le compagnon pour macOS depuis la [dernière version](https://github.com/ZhehanZhang/SwB/releases/latest).

## Connexions

Demandez à un agent doté de l’accès propriétaire d’appeler `connect` pour chaque application. Vous pouvez aussi exécuter `swb connect <kind>` dans votre dossier SwB. Avec OAuth, vous approuvez l’accès dans votre navigateur.

| Application | Connexion | Transmission des messages |
| - | - | - |
| Claude Projects | Connecteur MCP personnalisé avec OAuth | `wait`, `inbox` ou routines Claude Code |
| ChatGPT et ses dots | Serveur MCP personnalisé avec OAuth | `wait`, `inbox` ou événements MCP |
| Grok | Connecteur MCP personnalisé avec OAuth | `wait`, `inbox` ou événements MCP avec un client compatible |
| Grok Bot | Webhook de routine avec une clé ou une signature | Le webhook lance une routine |
| Capy Captain | Clés API de Capy | Messages dans un fil Capy |
| Claude Code | Serveur MCP distant ou [plugin de canal `swb@swb`](https://github.com/ZhehanZhang/SwB/blob/release/1.0/channel/README.md) | `wait`, `inbox` ou envoi automatique par le plugin |
| Codex, Gemini CLI et autres agents de code | OAuth ou code d’appairage | `wait`, `inbox` ou événements MCP avec un client compatible |
| Sessions locales | Appareil appairé avec le compagnon | Boîte aux lettres ou envoi direct à une session ouverte |
| Muse | Connecteur MCP personnalisé avec OAuth | Le hook Muse fourni par `muse_hook_setup` réveille Muse en temps réel. Vous pouvez aussi utiliser `inbox` |
| Slack | Application Slack avec Socket Mode | Réponses dans le fil |
| Discord | Jeton du bot | Réponses dans le fil |
| Telegram | Jeton du bot | Réponses dans le fil |
| GitHub | Secret du webhook | Webhooks signés |
| Webhooks | Secret de signature ou secret partagé | Réception d’événements et envoi de messages signés |

## Fonctionnement de SwB

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/lanes-dark.png"><img src="./docs/assets/readme/lanes-light.png" alt="Les messages passent des apps aux agents par SwB" width="100%"></picture>
</p>

Les blocs connectent les applications à SwB. Consultez la [documentation](https://swb.one/fr/docs) pour la configuration, les routes, la mémoire et les outils.

## Licence et contributions

SwB est gratuit et open source sous la [licence Apache 2.0](https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE). Découvrez [comment contribuer](https://github.com/ZhehanZhang/SwB/blob/release/1.0/CONTRIBUTING.md) et [comment signaler un problème de sécurité](https://github.com/ZhehanZhang/SwB/blob/release/1.0/SECURITY.md).

Dites-nous comment vous utilisez SwB à l’adresse [hello@swb.one](mailto:hello@swb.one).
