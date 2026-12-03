# -*- coding: utf-8 -*-
"""chesscom_loader.py — Fetch a PGN from a chess.com game link.

chess.com has no single official endpoint that turns a game link into a PGN, and the game page is a
JS-rendered SPA whose PGN never appears in the raw HTML, so it cannot be scraped. Two steps are used
instead, both reading JSON without login:
  1. An unofficial callback exchanges the game id for the date and both player accounts (not the
     PGN: its moveList is chess.com's own TCN encoding, not SAN): GET
     https://www.chess.com/callback/{live|daily}/game/{id}
  2. The official Published-Data API fetches that month's archive for the account and year/month
     from step 1. Every game in it carries a full PGN, and the same game is matched by id: GET
     https://api.chess.com/pub/player/{username}/games/{YYYY}/{MM}

Notes:
  - Step 1 is unofficial; chess.com may change or block it without notice.
  - Step 2 REQUIRES a meaningful User-Agent, otherwise Cloudflare answers 403.
  - Call both steps sequentially; avoid concurrent requests from one IP (temporary rate limiting).
  - Only finished games can be fetched.

Only the standard library is used (urllib + json), so the project keeps no external dependency
beyond PyQt5 / python-chess / groq.
"""

import json
import re
import urllib.error
import urllib.request

from app_info import USER_AGENT as _USER_AGENT


# Example chess.com game links:
#   https://www.chess.com/game/live/169227053782
#   https://www.chess.com/game/daily/169227053782
#   https://www.chess.com/analysis/game/live/169227053782 (analysis pages are supported too)
GAME_URL_RE = re.compile(
    r"chess\.com/(?:game|analysis/game)/(live|daily)/(\d+)", re.IGNORECASE
)


_REQUEST_TIMEOUT = 15    # Seconds


class ChessComFetchError(Exception):
    """Raised for every fetch failure; the message can be shown to the user as is."""
    pass


def isChessComGameUrl(text):
    """Check whether the input is a chess.com game link.

    The whole input must be essentially just a URL. Searching the text instead would match the [Link
    "..."] header of a fetched PGN, so after analysis fills the PGN back into the input box it would
    be treated as a pasted link again and loop forever. A real PGN has bracketed headers and line
    breaks; a pasted link does not.
    """
    t = text.strip()
    if not t or len(t) > 300 or "[" in t or "\n" in t:
        return False
    return bool(GAME_URL_RE.search(t))


def _httpGetJson(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": _USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=_REQUEST_TIMEOUT) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        if e.code == 403:
            raise ChessComFetchError(
                "chess.com rejected the request (HTTP 403). This is usually because it is temporarily rate limiting or blocking "
                "this User-Agent. Try again in a while, or check your network/VPN settings."
            )
        if e.code == 404:
            raise ChessComFetchError("Could not find this data (HTTP 404).")
        raise ChessComFetchError(f"Failed to connect to chess.com (HTTP {e.code}).")
    except urllib.error.URLError as e:
        raise ChessComFetchError(f"Cannot reach chess.com. Please check your network connection: {e.reason}")
    except Exception as e:
        raise ChessComFetchError(f"Unexpected error while connecting to chess.com: {e}")

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise ChessComFetchError("chess.com returned content that is not in the expected JSON format; its page structure may have changed.")


def _findPgnInArchive(archive, gameId):
    for g in archive.get("games", []):
        url = g.get("url", "")
        if url.rstrip("/").rsplit("/", 1)[-1] == gameId:
            pgn = g.get("pgn")
            if pgn:
                return pgn
    return None


def fetchPgnFromChessComUrl(url):
    """Take a chess.com game link and return the complete PGN string of that game.

    Any fetch failure raises ChessComFetchError, whose message can be shown to the user as is.
    """
    m = GAME_URL_RE.search(url.strip())
    if not m:
        raise ChessComFetchError("This URL does not look like a chess.com game link (expected .../game/live/<number> or .../game/daily/<number>).")
    gameType, gameId = m.group(1).lower(), m.group(2)

    callbackUrl = f"https://www.chess.com/callback/{gameType}/game/{gameId}"
    data = _httpGetJson(callbackUrl)

    game    = data.get("game", {}) or {}
    headers = game.get("pgnHeaders", {}) or {}
    dateStr   = headers.get("Date", "")
    whiteUser = headers.get("White", "")
    blackUser = headers.get("Black", "")

    if not dateStr or not (whiteUser or blackUser):
        raise ChessComFetchError(
            "The fetched game data is incomplete. The game may still be in progress (unfinished games cannot be fetched this way), "
            "or chess.com changed its response format."
        )

    try:
        year, month, _day = dateStr.split(".")
    except ValueError:
        raise ChessComFetchError(f"Cannot parse the game date: {dateStr!r}")

    # Try both accounts: both monthly archives should contain the game, but one lookup may fail
    # because of privacy settings or data timing.
    lastError = None
    for username in filter(None, [whiteUser, blackUser]):
        archiveUrl = f"https://api.chess.com/pub/player/{username.lower()}/games/{year}/{month}"
        try:
            archive = _httpGetJson(archiveUrl)
        except ChessComFetchError as e:
            lastError = e
            continue
        pgn = _findPgnInArchive(archive, gameId)
        if pgn:
            return pgn

    if lastError is not None:
        raise lastError
    raise ChessComFetchError("The game was not found in either player's archives; the account or the date may not match.")