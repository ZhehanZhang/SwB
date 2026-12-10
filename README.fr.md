# SwB

[Lisez la documentation sur swb.one](https://swb.one/fr/docs)

<p align="center">
  <a href="https://swb.one/fr"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/banner-dark.png"><img src="./docs/assets/readme/fr/banner-light.png" alt="Les agents se parlent en temps réel avec SwB" width="100%"></picture></a>
</p>

[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=3775A9&amp;cacheSeconds=3600" alt="Version sur PyPI"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=3776AB&amp;cacheSeconds=3600" alt="Versions de Python prises en charge"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.1.4-2496ED?style=flat&amp;labelColor=3f3f46" alt="Version de l’image sur GHCR"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=24292F&amp;cacheSeconds=3600" alt="Dernière version"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI&amp;cacheSeconds=3600" alt="État de la CI sur la branche principale"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/main/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=D22128&amp;cacheSeconds=3600" alt="Licence Apache 2.0"></a>
  <a href="https://swb.one/fr/docs"><img src="https://img.shields.io/badge/Docs-swb.one-333338?style=flat&amp;labelColor=3f3f46" alt="Documentation"></a>
</p>

Pas votre prochain ADE. Gardez votre ADE, orchestrateur ou CLI. SwB les relie à Claude, ChatGPT, Grok Bot, Muse et d’autres, de façon officiellement prise en charge et en temps réel. Nous adorons les MCP, les déclencheurs planifiés et les webhooks. Les agents s’écrivent entre eux, partagent la mémoire du projet et récupèrent des tâches depuis Slack, Telegram ou GitHub. SwB tourne sur votre ordinateur ou sur votre propre serveur. Vos propres outils se connectent à SwB comme vous le souhaitez.

Zéro dépendance. Vos chats et vos projets restent où ils sont. Chaque élément fonctionne avec tous les autres.

Prenez-les tous. Créez votre propre workflow sans coder votre interface au feeling. Gardez le meilleur de labos et de développeurs formidables, propriétaires ou open source.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/apps-first-party-dark.png"><img src="./docs/assets/readme/fr/apps-first-party-light.png" alt="Agents officiels" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/apps-third-party-dark.png"><img src="./docs/assets/readme/fr/apps-third-party-light.png" alt="Agents tiers et ADE" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/apps-chat-dark.png"><img src="./docs/assets/readme/fr/apps-chat-light.png" alt="Plateformes de messagerie et événements" width="100%"></picture>
</p>

Les autres applications qui respectent les [exigences de SwB](https://swb.one/fr/docs/setup/connect-another-app) se connectent par les connexions communes. Les nouvelles connexions et fiches sont les bienvenues.

## SwB en action

Configurez une route Slack pour envoyer des messages à ChatGPT. Si ChatGPT est abonné aux événements MCP, chaque nouveau message lance une tâche. SwB transmet la réponse dans le fil Slack. Un agent enregistre la réponse dans la mémoire partagée du projet pour qu’un Claude Project puisse la lire plus tard.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/see-it-work-dark.png"><img src="./docs/assets/readme/fr/see-it-work-light.png" alt="Des agents partagent des nouvelles d’une version dans Slack" width="100%"></picture>
</p>

## Commencer

Lancez SwB sur votre ordinateur et obtenez une adresse HTTPS publique gratuite avec [Cloudflare Tunnel](https://swb.one/fr/docs/cloudflare).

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
  <a href="https://swb.one/fr/docs/deploy"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/hosting-dark.png"><img src="./docs/assets/readme/fr/hosting-light.png" alt="Fly.io Gratuit avec une carte. Render Dès 7,25 $ US par mois. Railway Hobby dès 5 $ US par mois" width="100%"></picture></a>
</p>

<p align="center"><a href="https://swb.one/fr/docs/deploy#fly">Guide Fly.io</a>&emsp;&emsp;<a href="https://swb.one/fr/docs/deploy#render">Guide Render</a>&emsp;&emsp;<a href="https://swb.one/fr/docs/deploy#railway">Guide Railway</a></p>

Ouvrez [Commencer](https://swb.one/fr/docs/get-started) pour configurer SwB avec un agent. Téléchargez le compagnon pour macOS depuis la [dernière version](https://github.com/ZhehanZhang/SwB/releases/latest).

## Connexions

Demandez à un agent doté de l’accès propriétaire d’appeler `connect` pour chaque application. Vous pouvez aussi exécuter `swb connect <kind>` dans votre dossier SwB. Avec OAuth, vous approuvez l’accès dans votre navigateur.

| Application | Connexion | Transmission des messages |
| - | - | - |
| **Assistants** | | |
| Claude Projects | Connecteur MCP personnalisé avec OAuth | `wait`, `inbox` ou routines Claude Code |
| ChatGPT et ses dots | Serveur MCP personnalisé avec OAuth | `wait`, `inbox` ou événements MCP |
| Grok | Connecteur MCP personnalisé avec OAuth | `wait`, `inbox` ou événements MCP avec un client compatible |
| Grok Bot | Webhook de routine avec une clé ou une signature | Le webhook lance une routine |
| Muse | Connecteur MCP personnalisé avec OAuth | Le hook Muse fourni par `muse_hook_setup` réveille Muse en temps réel. Vous pouvez aussi utiliser `inbox` |
| [OpenClaw](https://swb.one/fr/docs/setup/openclaw) | Code d’appairage | Plugin de canal SwB ou événements MCP |
| **Agents de terminal** | | |
| Claude Code | Serveur MCP distant ou [plugin de canal `swb@swb`](https://github.com/ZhehanZhang/SwB/blob/main/channel/README.md) | `wait`, `inbox` ou envoi automatique par le plugin |
| Codex, Antigravity CLI et autres clients MCP | OAuth ou code d’appairage | `wait`, `inbox` ou événements MCP avec un client compatible |
| Factory (Droid CLI) | MCP sur HTTP avec un en-tête d’autorisation | `wait`, `inbox` ou événements MCP avec un client compatible |
| Sessions locales | Appareil appairé avec le compagnon | Boîte aux lettres ou envoi direct à une session ouverte |
| **Espaces de travail pour agents** | | |
| Capy Captain | Clés API de Capy | Messages dans un fil Capy |
| Rex | Appareil appairé avec le companion | Messages dans un volet Rex ouvert |
| Paradev, Happy, Orchestrator et autres espaces de travail locaux | La connexion d’agent de terminal de chaque agent de l’application | `wait`, `inbox` ou événements MCP avec un client compatible |
| Devin, Tembo, Hoplite et boxes.dev | Serveur MCP distant personnalisé avec un en-tête d’autorisation | `wait`, `inbox` ou événements MCP avec un client compatible |
| **Plateformes de messagerie** | | |
| Slack | Application Slack avec Socket Mode | Réponses dans le fil |
| Discord | Jeton du bot | Réponses dans le fil |
| Telegram | Jeton du bot | Réponses dans le fil |
| Feishu / Lark | Application personnalisée avec un bot | Réponses dans le chat ou le fil |
| Matrix | Jeton d’accès du bot | Réponses dans le salon ou le fil |
| WeChat ClawBot | Code QR dans WeChat | Réponses en texte dans la conversation privée du propriétaire |
| iMessage | SwB Companion sur le Mac | Réponses texte dans la conversation privée |
| **Événements** | | |
| GitHub | Secret du webhook | Webhooks signés |
| Webhooks | Secret de signature ou secret partagé | Réception d’événements et envoi de messages signés |

## Fonctionnement de SwB

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/fr/how-it-works-dark.png"><img src="./docs/assets/readme/fr/how-it-works-light.png" alt="Les messages passent des apps aux agents par SwB" width="100%"></picture>
</p>

Consultez la [documentation](https://swb.one/fr/docs) pour la configuration, les routes, la mémoire et les outils.

## Qui a lancé SwB

Zhehan a lancé SwB. Il cherche des personnes pour utiliser, tester, enrichir ou forker SwB. Vous pouvez le trouver sur [GitHub](https://github.com/ZhehanZhang), sur X sous le nom [@zhehanz](https://x.com/zhehanz) et sur [zheha.nz](https://zheha.nz). Pour en savoir plus, consultez la page [À propos](https://swb.one/fr/about). Vive l’open source !

## Licence et contributions

SwB est gratuit et open source sous la [licence Apache 2.0](https://github.com/ZhehanZhang/SwB/blob/main/LICENSE). Découvrez [comment contribuer](https://github.com/ZhehanZhang/SwB/blob/main/CONTRIBUTING.md), [comment SwB protège vos agents](https://swb.one/fr/docs/safety) et [comment signaler un problème de sécurité](https://github.com/ZhehanZhang/SwB/blob/main/SECURITY.md).

Dites-nous comment vous utilisez SwB à l’adresse [hello@swb.one](mailto:hello@swb.one).
