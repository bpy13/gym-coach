"""The bot's Telegram client, on the shared `tg_bot` package (Task R8, review rec 2).

`tg_bot` does the kept HTTPS connection (Task 14f: a new TLS handshake per call failed 26-28
times in 200 from this PC, a kept one 0), sends (split, 4 tries with pauses 1, 3, 8 s, 429
`retry_after`), the long poll and file downloads, with no token in any error text. Kept here:
owner pairing, the message kinds the bot names, the growing poll pauses, retried downloads and
photo uploads (multipart, which tg_bot 0.1.0 does not do; on its own small httpx client).
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from tg_bot import Telegram, TelegramError, http_downloader, http_transport, split_text  # noqa: F401
from tg_bot.client import MAX_MESSAGE_CHARS  # noqa: F401 - re-exported

log = logging.getLogger(__name__)

MAX_PHOTO_EDGE = 1280
POLL_TIMEOUT_S = 50
# A failing long poll waits longer each time it fails in a row (the shared telegram-bot
# skill, rule 11); one good poll starts again from the first pause.
POLL_PAUSES_S = (5, 10, 20, 40, 60)
# The kinds of message the bot names, so a sticker or voice note gets a fitting reply.
OTHER_KINDS = ("voice", "audio", "video_note", "video", "animation", "sticker", "document",
               "location", "contact", "poll")
# Pauses between the 4 tries of a send, a download or a photo upload.
SEND_PAUSES_S = (1, 3, 8)
KEEPALIVE_S = 30.0
PAIRED_REPLY = "Paired with this account. I will answer only you."


def new_http_client():
    """httpx client for photo uploads only: kept connection (30 s idle expiry), explicit
    per-phase limits. Imported here, so a start without a photo never loads httpx."""
    import httpx
    return httpx.Client(
        timeout=httpx.Timeout(connect=10, read=60, write=30, pool=10),
        limits=httpx.Limits(max_keepalive_connections=1, keepalive_expiry=KEEPALIVE_S),
    )


@dataclass(frozen=True)
class Incoming:
    update_id: int
    chat_id: int
    text: str | None = None
    photo_file_id: str | None = None
    caption: str | None = None
    kind: str = "text"  # "text", "photo", or one of OTHER_KINDS ("other" if none fits)


def message_kind(msg: dict) -> str:
    if msg.get("photo"):
        return "photo"
    if "text" in msg:
        return "text"
    return next((k for k in OTHER_KINDS if k in msg), "other")


def pick_photo(sizes: list[dict]) -> str | None:
    """File id of the largest size whose long edge is at most 1280 px (smallest if none fit)."""
    if not sizes:
        return None
    fitting = [s for s in sizes if max(s.get("width", 0), s.get("height", 0)) <= MAX_PHOTO_EDGE]
    if fitting:
        best = max(fitting, key=lambda s: s["width"] * s["height"])
    else:
        best = min(sizes, key=lambda s: s["width"] * s["height"])
    return best["file_id"]


class TelegramClient:
    """`transport` and `downloader` are tg_bot's (`transport(method, params) -> reply dict`,
    `downloader(file_path) -> bytes`); tests pass fakes. `client` is the httpx client for
    photo uploads (made on the first upload when None)."""

    def __init__(
        self,
        token: str,
        allowed_user_id: int | None,
        *,
        on_pair: Callable[[int], None] | None = None,
        transport: Callable[[str, dict], dict] | None = None,
        downloader: Callable[[str], bytes] | None = None,
        client=None,
        sleep: Callable[[float], None] = time.sleep,
        offset: int | None = None,
    ) -> None:
        self._token = token
        self._allowed = allowed_user_id  # None until the first private message pairs
        self._on_pair = on_pair
        self._sleep = sleep
        downloader = downloader or http_downloader(token)
        # Two kept connections: one held by the 50 s long poll, one for sends, so the 07:00
        # message from the scheduler thread never waits behind a poll.
        self._poll = Telegram(transport or http_transport(token), downloader, sleep=sleep,
                              send_pauses=SEND_PAUSES_S)
        self._tg = Telegram(transport or http_transport(token), downloader, sleep=sleep,
                            send_pauses=SEND_PAUSES_S)
        self._http = client
        self.offset = offset  # next update_id to ask for; the caller persists it
        self._poll_failures = 0

    def get_updates(self) -> list[Incoming]:
        """One long poll. A failure is logged, followed by a pause that grows while the
        failures go on (POLL_PAUSES_S), and gives []."""
        try:
            raw = self._poll.get_updates(self.offset, POLL_TIMEOUT_S, ["message"])
        except TelegramError as exc:
            pause = POLL_PAUSES_S[min(self._poll_failures, len(POLL_PAUSES_S) - 1)]
            self._poll_failures += 1
            log.warning("%s; retrying in %g s", exc, pause)
            self._sleep(pause)
            return []
        self._poll_failures = 0
        out: list[Incoming] = []
        for upd in raw:
            self.offset = upd["update_id"] + 1
            msg = upd.get("message")
            if not msg:
                continue
            sender = msg.get("from", {}).get("id")
            if (self._allowed is None and sender is not None
                    and msg.get("chat", {}).get("type") == "private"):
                self._allowed = sender
                if self._on_pair:
                    self._on_pair(sender)
                log.info("owner paired")
                self.send_message(msg["chat"]["id"], PAIRED_REPLY)
            if sender is None or sender != self._allowed:
                log.info("dropped a message from another sender")
                continue
            out.append(
                Incoming(
                    update_id=upd["update_id"],
                    chat_id=msg["chat"]["id"],
                    text=msg.get("text"),
                    photo_file_id=pick_photo(msg.get("photo", [])),
                    caption=msg.get("caption"),
                    kind=message_kind(msg),
                )
            )
        return out

    def send_message(self, chat_id: int, text: str, reply_markup: dict | None = None) -> None:
        """`reply_markup`: a reply keyboard to show (or remove), sent with the last chunk."""
        extra = {} if reply_markup is None else {"reply_markup": reply_markup}
        self._tg.send_message(chat_id, text, **extra)

    def send_chat_action(self, chat_id: int, action: str = "typing") -> None:
        """Show "typing..." in his chat (about 5 s, or until the next message). One try."""
        self._tg.send_chat_action(chat_id, action)

    def download_file(self, file_id: str) -> bytes:
        """getFile and the download, tried again on network errors (both only read)."""
        for attempt in range(len(SEND_PAUSES_S) + 1):
            try:
                return self._tg.download_file(file_id)
            except TelegramError as exc:
                if not exc.network or attempt == len(SEND_PAUSES_S):
                    raise
                log.warning("%s; try %d of %d in %g s", exc, attempt + 2,
                            len(SEND_PAUSES_S) + 1, SEND_PAUSES_S[attempt])
                self._sleep(SEND_PAUSES_S[attempt])
        raise AssertionError("unreachable")

    # photo uploads (multipart): not in tg_bot 0.1.0

    def send_album(self, chat_id: int, photos: list[tuple[bytes, str]]) -> None:
        """Send (jpeg bytes, caption) pairs as media groups of at most 10 (Telegram's limit);
        a single photo goes alone."""
        for i in range(0, len(photos), 10):
            self._send_group(chat_id, photos[i:i + 10])

    def send_pictures(self, chat_id: int, images: list[bytes], caption: str) -> None:
        """One exercise's pictures with ONE caption, on the first item (Telegram shows no
        caption under an album unless exactly one item carries it)."""
        self.send_album(chat_id, [(img, caption if i == 0 else "")
                                  for i, img in enumerate(images)])

    def _url(self, method: str) -> str:
        return f"https://api.telegram.org/bot{self._token}/{method}"

    def _cause(self, exc: Exception) -> str:
        """Error name and cause text, without the token (the URL holds it)."""
        text = str(exc).replace(self._token, "<token>")
        return f"{type(exc).__name__} ({text[:160]})" if text else type(exc).__name__

    def _upload(self, what: str, method: str, data: dict, files: dict) -> None:
        """POST a multipart upload; tried again only while it fails to connect, so Telegram
        never gets the same pictures twice."""
        import httpx
        if self._http is None:
            self._http = new_http_client()
        not_sent = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
        for attempt in range(len(SEND_PAUSES_S) + 1):
            try:
                resp = self._http.post(self._url(method), data=data, files=files)
                resp.raise_for_status()
                return
            except not_sent as exc:
                if attempt == len(SEND_PAUSES_S):
                    raise TelegramError(f"{what} failed: {self._cause(exc)}",
                                        network=True) from None
                log.warning("%s could not connect: %s; try %d of %d in %g s", what,
                            self._cause(exc), attempt + 2, len(SEND_PAUSES_S) + 1,
                            SEND_PAUSES_S[attempt])
                self._sleep(SEND_PAUSES_S[attempt])
            except httpx.HTTPError as exc:
                # Never include the URL (it holds the token) in the log or the error.
                raise TelegramError(f"{what} failed: {self._cause(exc)}") from None

    def _send_group(self, chat_id: int, photos: list[tuple[bytes, str]]) -> None:
        if len(photos) == 1:
            data, caption = photos[0]
            self._upload("send photo", "sendPhoto",
                         {"chat_id": chat_id, "caption": caption[:1024]},
                         {"photo": ("photo.jpg", data, "image/jpeg")})
            return
        media = [{"type": "photo", "media": f"attach://p{i}", "caption": cap[:1024]}
                 for i, (_, cap) in enumerate(photos)]
        self._upload("send album", "sendMediaGroup",
                     {"chat_id": chat_id, "media": json.dumps(media)},
                     {f"p{i}": (f"p{i}.jpg", d, "image/jpeg") for i, (d, _) in enumerate(photos)})
