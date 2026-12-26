from hashlib import sha256

from app.core.config import settings


def engine_digest() -> str:
    root = settings.video_engine_root
    files = [
        root / "apps" / "video-engine" / "package.json",
        root / "packages" / "video-contracts" / "src" / "index.ts",
        root / "packages" / "video-contracts" / "src" / "video-spec.generated.ts",
        root / "packages" / "video-contracts" / "video-spec.schema.json",
        root / "pnpm-lock.yaml",
    ]
    sources = root / "apps" / "video-engine" / "src"
    files.extend(sources.glob("*.ts"))
    files.extend(sources.glob("*.tsx"))
    if not sources.is_dir() or len(files) <= 5:
        raise RuntimeError("Video engine source is unavailable")
    digest = sha256()
    for path in sorted(files, key=lambda item: item.relative_to(root).as_posix()):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()
