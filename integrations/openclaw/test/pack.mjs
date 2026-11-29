import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { mkdtemp, readdir, readFile, rm, stat } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"

const dir = await mkdtemp(join(tmpdir(), "swb-openclaw-pack-"))
try {
  execFileSync("npm", ["pack", "--pack-destination", dir], { stdio: "pipe" })
  const archives = (await readdir(dir)).filter((file) => file.endsWith(".tgz"))
  assert.equal(archives.length, 1)
  const [filename] = archives
  execFileSync("tar", ["-xzf", join(dir, filename), "-C", dir])
  const root = join(dir, "package")
  const pkg = JSON.parse(await readFile(join(root, "package.json"), "utf8"))
  assert.ok(pkg.openclaw.extensions.length)
  for (const entry of [...pkg.openclaw.extensions, "openclaw.plugin.json", "secret-contract-api.ts", "dist/secret-contract-api.js"]) {
    assert.ok((await stat(join(root, entry))).isFile(), `Missing packaged file ${entry}`)
  }
} finally {
  await rm(dir, { recursive: true, force: true })
}
