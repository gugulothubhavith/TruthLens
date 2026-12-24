from __future__ import annotations

import ipaddress
import socket
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import certifi
import urllib3
from bs4 import BeautifulSoup

from utils import text_extractor


@dataclass(frozen=True)
class Download:
    url: str
    content_type: str
    data: bytes
    captured_at: float


class SourceUnavailable(Exception):
    pass


def public_target(url: str):
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        if (parsed.scheme not in {"http", "https"} or not hostname or parsed.username is not None
                or not url.isascii() or chr(92) in url or any(ord(c) < 33 for c in url)):
            raise ValueError()
        default_port = 443 if parsed.scheme == "https" else 80
        if parsed.port not in {None, default_port}:
            raise ValueError()
        addresses = {
            entry[4][0] for entry in socket.getaddrinfo(hostname, default_port, type=socket.SOCK_STREAM)
        }
        if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
            raise ValueError()
        return parsed, sorted(addresses, key=lambda address: (":" in address, address)), default_port
    except (ValueError, OSError) as exc:
        raise SourceUnavailable("The source address is not a supported public web address.") from exc


def download(url: str, max_bytes: int, *, timeout: float = 10) -> Download:
    for _ in range(5):
        parsed, addresses, port = public_target(url)
        endpoint = parsed.path or "/"
        if parsed.query:
            endpoint += "?" + parsed.query
        response = None
        for address in addresses[:3]:
            options = {"assert_hostname": parsed.hostname, "server_hostname": parsed.hostname,
                       "cert_reqs": "CERT_REQUIRED", "ca_certs": certifi.where()} if parsed.scheme == "https" else {}
            pool_class = urllib3.HTTPSConnectionPool if parsed.scheme == "https" else urllib3.HTTPConnectionPool
            with pool_class(address, port=port, timeout=urllib3.Timeout(connect=4, read=timeout), **options) as pool:
                try:
                    response = pool.urlopen(
                        "GET", endpoint, headers={
                            "Host": parsed.netloc, "User-Agent": "TruthLens/8.0",
                            "Accept": "text/html, application/xhtml+xml, text/plain",
                            "Accept-Encoding": "identity",
                        }, redirect=False, retries=False, preload_content=False,
                    )
                except (urllib3.exceptions.HTTPError, OSError):
                    continue
                with response:
                    if response.status in {301, 302, 303, 307, 308} and response.headers.get("Location"):
                        url = urljoin(url, response.headers["Location"])
                        break
                    if response.status != 200:
                        raise SourceUnavailable(f"The source returned HTTP {response.status}.")
                    data = bytearray()
                    started = time.monotonic()
                    try:
                        for chunk in response.stream(64 * 1024, decode_content=True):
                            if len(data) + len(chunk) > max_bytes:
                                raise SourceUnavailable("The source exceeds the capture size limit.")
                            if time.monotonic() - started > timeout * 2:
                                raise SourceUnavailable("The source did not finish within the capture time limit.")
                            data.extend(chunk)
                    except urllib3.exceptions.HTTPError as exc:
                        raise SourceUnavailable("The source could not finish downloading.") from exc
                    return Download(url, response.headers.get("Content-Type", "").split(";")[0].lower(),
                                    bytes(data), time.time())
        if response is None:
            raise SourceUnavailable("The source could not be reached.")
    raise SourceUnavailable("The source redirected too many times.")


def short_article(html: str) -> tuple[str, str, str | None]:
    """Read short public captions and bulletins from visible article content."""
    soup = BeautifulSoup(html, "html.parser")
    main = soup.select_one("main article, article, main, [role=main]")
    if main is None:
        return "", "", None
    for part in main.select("nav, aside, footer, script, style, [hidden], [aria-hidden=true]"):
        if part.parent is not None:
            part.decompose()
    paragraphs = []
    for part in main.select("p, figcaption, blockquote"):
        passage = " ".join(part.stripped_strings)
        if len(passage) >= 40 and len(passage.split()) >= 7:
            paragraphs.append(passage)
    heading = main.find("h1") or soup.find("title")
    date = main.select_one("time[datetime]") or soup.select_one("meta[property='article:published_time']")
    return (heading.get_text(" ", strip=True) if heading else "", " ".join(dict.fromkeys(paragraphs)),
            (date.get("datetime") or date.get("content")) if date else None)


def article(url: str) -> dict:
    captured = download(url, 3 * 1024 * 1024)
    if captured.content_type not in {"", "text/html", "application/xhtml+xml", "text/plain"}:
        raise SourceUnavailable("The link did not return readable article text.")
    html = captured.data.decode("utf-8", errors="replace")
    if captured.content_type == "text/plain":
        result = text_extractor.extract_from_text(html)
    else:
        result = text_extractor._extract_with_trafilatura(html, captured.url)
        if not result or not result.success:
            result = text_extractor._extract_with_beautifulsoup(html, captured.url)
    if result and result.success:
        title, text, published = result.title, result.text, result.publish_date
    elif captured.content_type == "text/plain":
        title, text, published = "", html.strip(), None
    else:
        title, text, published = short_article(html)
    if len(text.split()) < 7:
        raise SourceUnavailable("The page did not expose enough readable text.")
    return {
        "url": captured.url, "title": title or urlsplit(captured.url).netloc,
        "text": " ".join(text.split())[:24000], "captured_at": captured.captured_at,
        "domain": urlsplit(captured.url).hostname or "", "published_at": published,
    }

