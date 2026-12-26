import { copyFile, mkdir, mkdtemp, readFile, realpath, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath, URL } from 'node:url'
import { bundle } from '@remotion/bundler'
import { renderMedia, selectComposition } from '@remotion/renderer'
import { validateVideoSpec } from '../../../packages/video-contracts/src/index'

class RenderError extends Error {
  code: number
  constructor(code: number, message: string) {
    super(message)
    this.code = code
  }
}

const emit = (value: object) => process.stdout.write(`${JSON.stringify(value)}\n`)

async function main() {
  const args = process.argv.slice(2)
  if (args.length !== 7 || args[0] !== 'render' || args[1] !== '--spec' || args[3] !== '--out' || args[5] !== '--progress' || args[6] !== 'jsonl') {
    throw new RenderError(2, 'Usage: render --spec spec.json --out out.mp4 --progress jsonl')
  }
  const specPath = path.resolve(args[2])
  const output = path.resolve(args[4])
  let spec
  try {
    const text = (await readFile(specPath, 'utf8')).replace(/^\uFEFF/, '')
    spec = validateVideoSpec(JSON.parse(text) as unknown)
  } catch (error) {
    throw new RenderError(2, error instanceof Error ? error.message : 'Invalid VideoSpec')
  }
  const temp = await mkdtemp(path.join(tmpdir(), 'video-engine-'))
  try {
    const publicDir = path.join(temp, 'public')
    await mkdir(publicDir)
    const root = await realpath(path.dirname(specPath))
    for (const [index, item] of Object.values(spec.assets).entries()) {
      try {
        if (path.isAbsolute(item.path)) throw new Error('Asset paths must be relative to the spec')
        const absolute = await realpath(path.resolve(root, item.path))
        const relative = path.relative(root, absolute)
        if (relative.startsWith('..') || path.isAbsolute(relative)) throw new Error('Asset path escapes the spec directory')
        const ext = path.extname(absolute).toLowerCase()
        const allowed = item.kind === 'image' ? ['.png', '.jpg', '.jpeg', '.webp'] : ['.wav', '.mp3', '.m4a']
        if (!allowed.includes(ext)) throw new Error('Unsupported asset extension')
        const name = `asset-${index}${ext}`
        await copyFile(absolute, path.join(publicDir, name))
        item.path = name
      } catch (error) {
        throw new RenderError(3, error instanceof Error ? error.message : 'Asset unavailable')
      }
    }
    const entryPoint = fileURLToPath(new URL('../src/index.ts', import.meta.url))
    const serveUrl = await bundle({ entryPoint, publicDir, outDir: path.join(temp, 'bundle') })
    const inputProps = { spec }
    const browserExecutable = process.env.REMOTION_CHROMIUM_PATH || undefined
    const composition = await selectComposition({ serveUrl, id: spec.templateKey, inputProps, browserExecutable, logLevel: 'error' })
    let lastPct = -1
    await renderMedia({
      serveUrl, composition, inputProps, browserExecutable, outputLocation: output, codec: 'h264', overwrite: false,
      enforceAudioTrack: true, logLevel: 'error',
      onProgress: ({ progress, renderedFrames }) => {
        const pct = Math.floor(progress * 100)
        if (pct !== lastPct) {
          lastPct = pct
          emit({ type: 'progress', pct, frame: renderedFrames, total: composition.durationInFrames })
        }
      },
    })
    emit({ type: 'done', output, durationMs: spec.output.durationMs })
  } finally {
    await rm(temp, { recursive: true, force: true })
  }
}

main().catch((error: unknown) => {
  const code = error instanceof RenderError ? error.code : 4
  emit({ type: 'error', code, message: error instanceof Error ? error.message : 'Render failed' })
  process.exitCode = code
})
