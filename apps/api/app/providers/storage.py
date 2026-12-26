import io
import struct
import wave
import zlib
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4


@dataclass(frozen=True)
class StoredFile:
    key: str
    mime: str
    size_bytes: int
    checksum_sha256: str
    width: int | None = None
    height: int | None = None
    duration_ms: int | None = None


class StorageProvider(Protocol):
    def put(self, channel_id: UUID, project_id: UUID, data: bytes, mime: str) -> StoredFile: ...

    def get(self, key: str) -> bytes: ...

    def delete(self, key: str) -> None: ...


class LocalStorageProvider:
    def __init__(self, root: Path, max_bytes: int = 20 * 1024 * 1024):
        if max_bytes <= 0:
            raise ValueError("Storage size limit must be positive")
        self.root = root.resolve()
        self.max_bytes = max_bytes

    def _path(self, key: str) -> Path:
        parts = key.split("/")
        if len(parts) != 3:
            raise ValueError("Invalid storage key")
        try:
            if any(str(UUID(part)) != part for part in parts):
                raise ValueError("Invalid storage key")
        except ValueError as exc:
            raise ValueError("Invalid storage key") from exc
        path = self.root.joinpath(*parts).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Storage key escapes the configured root")
        return path

    def put(self, channel_id: UUID, project_id: UUID, data: bytes, mime: str) -> StoredFile:
        if not data or len(data) > self.max_bytes:
            raise ValueError("File is empty or exceeds the storage size limit")
        width = height = duration_ms = None
        if mime == "image/png":
            width, height = self._png_dimensions(data)
        elif mime == "audio/wav":
            duration_ms = self._wav_duration(data)
        else:
            raise ValueError("File signature does not match its supported MIME type")
        key = f"{channel_id}/{project_id}/{uuid4()}"
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            output.write(data)
        return StoredFile(
            key, mime, len(data), sha256(data).hexdigest(), width, height, duration_ms
        )

    @staticmethod
    def _png_dimensions(data: bytes) -> tuple[int, int]:
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("File signature does not match its supported MIME type")
        offset = 8
        width = height = 0
        has_header = has_data = has_end = False
        idat_closed = False
        compressed = bytearray()
        expected_scanlines = 0
        while offset + 12 <= len(data):
            length = struct.unpack(">I", data[offset : offset + 4])[0]
            end = offset + 12 + length
            if length > len(data) or end > len(data):
                raise ValueError("PNG file contains a truncated chunk")
            chunk_type = data[offset + 4 : offset + 8]
            chunk_data = data[offset + 8 : offset + 8 + length]
            expected_crc = struct.unpack(">I", data[offset + 8 + length : end])[0]
            actual_crc = zlib.crc32(chunk_type + chunk_data) & 0xFFFFFFFF
            if expected_crc != actual_crc:
                raise ValueError("PNG file has an invalid chunk checksum")
            if not has_header:
                if chunk_type != b"IHDR" or length != 13:
                    raise ValueError("PNG file has no valid image header")
                width, height = struct.unpack(">II", chunk_data[:8])
                bit_depth, color_type, compression, filter_method, interlace = chunk_data[8:]
                if (
                    width < 1
                    or height < 1
                    or width > 8192
                    or height > 8192
                    or width * height > 16_777_216
                ):
                    raise ValueError("PNG dimensions are outside the supported limits")
                channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
                valid_depths = {
                    0: (1, 2, 4, 8, 16),
                    2: (8, 16),
                    3: (1, 2, 4, 8),
                    4: (8, 16),
                    6: (8, 16),
                }
                if (
                    channels is None
                    or bit_depth not in valid_depths[color_type]
                    or compression != 0
                    or filter_method != 0
                    or interlace != 0
                ):
                    raise ValueError("PNG uses unsupported image encoding parameters")
                row_bytes = (width * channels * bit_depth + 7) // 8
                expected_scanlines = (row_bytes + 1) * height
                if expected_scanlines > 64 * 1024 * 1024:
                    raise ValueError("PNG decoded image exceeds the supported size")
                has_header = True
            elif chunk_type == b"IHDR":
                raise ValueError("PNG file contains duplicate image headers")
            if chunk_type == b"IDAT":
                if idat_closed:
                    raise ValueError("PNG image data chunks must be contiguous")
                has_data = True
                compressed.extend(chunk_data)
            elif has_data and chunk_type != b"IEND":
                idat_closed = True
            if chunk_type == b"IEND":
                if length != 0 or not has_data or end != len(data):
                    raise ValueError("PNG file is incomplete")
                has_end = True
                break
            offset = end
        if not has_header or not has_data or not has_end:
            raise ValueError("PNG file is incomplete")
        try:
            decoder = zlib.decompressobj()
            scanlines = decoder.decompress(bytes(compressed), expected_scanlines + 1)
        except zlib.error as exc:
            raise ValueError("PNG image data is corrupt") from exc
        if (
            len(scanlines) != expected_scanlines
            or not decoder.eof
            or decoder.unused_data
            or decoder.unconsumed_tail
        ):
            raise ValueError("PNG image data is incomplete or has invalid dimensions")
        return width, height

    @staticmethod
    def _wav_duration(data: bytes) -> int:
        if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            raise ValueError("File signature does not match its supported MIME type")
        try:
            with wave.open(io.BytesIO(data), "rb") as audio:
                frames = audio.getnframes()
                frame_size = audio.getnchannels() * audio.getsampwidth()
                duration_ms = round(frames * 1000 / audio.getframerate())
                if frames <= 0 or len(audio.readframes(frames)) != frames * frame_size:
                    raise ValueError("WAV file is empty or truncated")
                return duration_ms
        except (wave.Error, EOFError, ZeroDivisionError) as exc:
            raise ValueError("WAV file is invalid or truncated") from exc

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink()
