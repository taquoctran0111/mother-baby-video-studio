import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { bundle } from '@remotion/bundler'
import { renderStill, selectComposition } from '@remotion/renderer'

const engine = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const specPath = path.resolve(engine, '../../packages/video-contracts/fixtures/vietnamese.json')
const spec = JSON.parse(await readFile(specPath, 'utf8'))
const output = process.argv[2]
if (!output) throw new Error('Provide an output PNG path')
const temp = await mkdtemp(path.join(tmpdir(), 'video-snapshot-'))
try {
  const serveUrl = await bundle({ entryPoint: path.join(engine, 'src/index.ts'), outDir: temp })
  const inputProps = { spec }
  const browserExecutable = process.env.REMOTION_CHROMIUM_PATH || undefined
  const composition = await selectComposition({
    serveUrl, id: spec.templateKey, inputProps, browserExecutable, logLevel: 'error',
  })
  await renderStill({
    serveUrl, composition, inputProps, browserExecutable,
    output: path.resolve(output), imageFormat: 'png', frame: 24, logLevel: 'error',
  })
} finally {
  await rm(temp, { recursive: true, force: true })
}
