import { createHash } from "node:crypto"
import { readFileSync } from "node:fs"
import { fileURLToPath, URL } from "node:url"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"
import { PRODUCT_NAME, TAGLINE } from "./src/app/brand.ts"

const theme = readFileSync(new URL("../src/switchboard/static/theme.js", import.meta.url), "utf8")
const faviconDir = new URL("../src/switchboard/static/favicon/", import.meta.url)
const faviconTypes = {
  "apple-touch-icon.png": "image/png",
  "favicon.ico": "image/vnd.microsoft.icon",
  "site.webmanifest": "application/manifest+json",
  "swb-512.png": "image/png",
  "swb.svg": "image/svg+xml",
}
const faviconFiles = new Map(Object.entries(faviconTypes).sort(([a], [b]) => a < b ? -1 : 1).map(([name, type]) =>
  [`/assets/${name}`, { type, bytes: readFileSync(new URL(name, faviconDir)) }]))
const faviconVersion = createHash("sha256").update(Buffer.concat([...faviconFiles.values()].map(file => file.bytes))).digest("hex").slice(0, 16)
const versionFavicon = (source: string) => source.replaceAll("%FAVICON_VERSION%", faviconVersion)
const browserMetadata = versionFavicon(readFileSync(new URL("metadata.html", faviconDir), "utf8").trim())

export default defineConfig(({ command }) => ({
  base: command === "build" ? "/app-assets/" : "/",
  plugins: [react(), tailwindcss(), {
    name: "swb-brand",
    transformIndexHtml() {
      return [
        { tag: "meta", attrs: { name: "description", content: TAGLINE.en } },
        { tag: "meta", attrs: { property: "og:title", content: PRODUCT_NAME } },
        { tag: "meta", attrs: { property: "og:description", content: TAGLINE.en } },
      ]
    },
  }, {
    name: "swb-browser-metadata",
    transformIndexHtml(html) {
      return html.replace("<!-- swb:browser-metadata -->", browserMetadata)
    },
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const path = request.url?.split("?", 1)[0] ?? ""
        const file = faviconFiles.get(path)
        if (!file) return next()
        response.setHeader("Content-Type", file.type)
        response.end(path === "/assets/site.webmanifest" ? versionFavicon(file.bytes.toString("utf8")) : file.bytes)
      })
    },
  }, {
    name: "swb-theme",
    configureServer(server) {
      server.middlewares.use("/assets/theme.js", (_request, response) => {
        response.setHeader("Content-Type", "text/javascript; charset=utf-8")
        response.end(theme)
      })
    },
    generateBundle() {
      this.emitFile({ type: "asset", fileName: "assets/theme.js", source: theme })
    },
  }],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  build: {
    outDir: fileURLToPath(new URL("../src/switchboard/static/app", import.meta.url)),
    emptyOutDir: true,
    assetsDir: "assets",
  },
  server: {
    proxy: {
      "^/(?:api|auth|classic|canvas|projects(?=/?(?:\\?|$))|claim|routines/claim|pairing/(?:code|companion)|connect|avatars|assets(?!/theme\\.js(?:\\?|$))|healthz|slack/(?:requests|personas)|inbox/(?:poll|events))(?:/|\\?|$)":
        "http://127.0.0.1:8000",
    },
  },
}))
