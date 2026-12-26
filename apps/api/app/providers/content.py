import ipaddress
import re
import socket
from collections.abc import Sequence
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Protocol
from urllib.parse import urlsplit

import httpx

TRUSTED_DOMAINS = ("who.int", "unicef.org", "moh.gov.vn")


@dataclass(frozen=True)
class ResearchDocument:
    url: str
    title: str
    publisher: str
    source_type: str
    credibility: str
    excerpt: str


@dataclass(frozen=True)
class ScriptInput:
    text: str
    claim_id: str


@dataclass(frozen=True)
class GeneratedScene:
    narration: str
    on_screen_text: str
    visual_brief: str
    duration_ms: int
    claim_ids: list[str]


class ResearchProvider(Protocol):
    async def search(self, topic: str, seed_urls: Sequence[str]) -> list[ResearchDocument]: ...


class ScriptProvider(Protocol):
    def generate(
        self, claims: Sequence[ScriptInput], target_duration_sec: int
    ) -> list[GeneratedScene]: ...


def research_provider() -> ResearchProvider:
    return AllowlistResearchProvider()


def script_provider() -> ScriptProvider:
    return GroundedScriptProvider()


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = False
        self.skip_depth = 0
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript"):
            self.skip_depth += 1
        if tag == "title":
            self.title = True

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript") and self.skip_depth:
            self.skip_depth -= 1
        if tag == "title":
            self.title = False

    def handle_data(self, data: str) -> None:
        text = " ".join(data.split())
        if not text or self.skip_depth:
            return
        if self.title:
            self.title_parts.append(text)
        elif len(text) > 30:
            self.text_parts.append(text)


def _classify_host(host: str) -> tuple[str, str] | None:
    normalized = host.lower().rstrip(".")
    for domain, source_type in (
        ("who.int", "who"),
        ("unicef.org", "unicef"),
        ("moh.gov.vn", "moh"),
    ):
        if normalized == domain or normalized.endswith(f".{domain}"):
            return source_type, domain
    return None


def _validate_seed_url(value: str) -> tuple[str, str, str]:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "Research URLs must be HTTPS URLs on approved domains without query strings"
        )
    classification = _classify_host(parsed.hostname)
    if classification is None:
        raise ValueError("Research URL domain is not allowlisted")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError("Research URL host could not be resolved") from exc
    if not addresses or any(
        not ipaddress.ip_address(address[4][0]).is_global for address in addresses
    ):
        raise ValueError("Research URL host must resolve only to public addresses")
    return value, parsed.hostname, classification[0]


class AllowlistResearchProvider:
    async def search(self, topic: str, seed_urls: Sequence[str]) -> list[ResearchDocument]:
        del topic
        documents: list[ResearchDocument] = []
        async with httpx.AsyncClient(
            timeout=10, follow_redirects=False, trust_env=False, max_redirects=0
        ) as client:
            for seed_url in seed_urls:
                url, host, source_type = _validate_seed_url(seed_url)
                content = bytearray()
                async with client.stream(
                    "GET", url, headers={"Accept": "text/html,application/xhtml+xml"}
                ) as response:
                    if response.status_code != 200:
                        raise ValueError(
                            f"Research source returned HTTP {response.status_code}: {url}"
                        )
                    if "text/html" not in response.headers.get("content-type", "").lower():
                        raise ValueError(f"Research source is not an HTML page: {url}")
                    async for chunk in response.aiter_bytes():
                        if len(content) + len(chunk) > 1_000_000:
                            raise ValueError(f"Research source exceeds the 1 MB limit: {url}")
                        content.extend(chunk)
                    encoding = response.encoding or "utf-8"
                parser = _TextExtractor()
                parser.feed(content.decode(encoding, errors="replace"))
                excerpt = re.sub(r"\s+", " ", " ".join(parser.text_parts))[:5000]
                title = " ".join(parser.title_parts).strip()
                if not title or not excerpt:
                    raise ValueError(
                        f"Research source did not contain readable title and text: {url}"
                    )
                documents.append(
                    ResearchDocument(
                        url=url,
                        title=title[:1000],
                        publisher=host,
                        source_type=source_type,
                        credibility="trusted",
                        excerpt=excerpt,
                    )
                )
        return documents


class GroundedScriptProvider:
    def generate(
        self, claims: Sequence[ScriptInput], target_duration_sec: int
    ) -> list[GeneratedScene]:
        if not 6 <= len(claims) <= 10:
            raise ValueError("Script generation requires 6–10 expert-confirmed, sourced claims")
        word_counts = [len(claim.text.split()) for claim in claims]
        total_duration_ms = sum(word_counts) * 250
        total_duration = total_duration_ms / 1000
        if (
            not 60_000 <= total_duration_ms <= 90_000
            or abs(total_duration_ms - target_duration_sec * 1000) > 10_000
        ):
            raise ValueError(
                "Sourced claims must provide 60–90 seconds of narration; "
                f"the reviewed material estimates {total_duration:g} seconds for a "
                f"{target_duration_sec}-second target"
            )
        return [
            GeneratedScene(
                narration=claim.text,
                on_screen_text=claim.text[:100],
                visual_brief="Minh họa trung tính, không thêm chữ hoặc thông tin y tế ngoài nguồn.",
                duration_ms=words * 250,
                claim_ids=[claim.claim_id],
            )
            for claim, words in zip(claims, word_counts, strict=True)
        ]


def extract_claim_candidates(excerpt: str) -> list[str]:
    candidates: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", excerpt):
        normalized = sentence.strip()
        if 30 <= len(normalized) <= 2000 and normalized not in candidates:
            candidates.append(normalized)
        if len(candidates) == 10:
            break
    return candidates
