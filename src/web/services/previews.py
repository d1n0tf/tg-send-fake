from __future__ import annotations

import html
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from pathlib import Path
from typing import Callable

import uvicorn
from aiogram import Bot
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from src.core import managers
from src.core.check_images import render_check_image
from src.core.check_previews import (
    build_check_preview_image_url,
    build_check_preview_url,
    check_preview_version,
)
from src.core.models import Check


@dataclass
class PreviewServiceConfig:
    host: str = "0.0.0.0"
    port: int = 8080


def _format_decimal(value: Decimal) -> str:
    if value == 0:
        return "0"
    return f"{value.normalize():f}"


def _format_usd(value: Decimal) -> str:
    quantized = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{quantized:f}"


def _usd_rate(currency: str) -> Decimal:
    return {
        "USDT": Decimal("1"),
        "USDC": Decimal("1"),
        "TON": Decimal("2.1"),
        "SOL": Decimal("150"),
        "TRX": Decimal("0.3"),
        "BTC": Decimal("65000"),
        "ETH": Decimal("3000"),
        "DOGE": Decimal("0.2"),
        "LTC": Decimal("100"),
        "BNB": Decimal("600"),
        "XAUT": Decimal("3000"),
    }.get(currency.upper(), Decimal("1"))


def _usd_amount(amount: Decimal, currency: str) -> Decimal:
    return amount * _usd_rate(currency)


def _label(amount: Decimal, currency: str) -> str:
    return f"{_format_decimal(amount)} {currency.upper()}"


def _preview_title(check: Check) -> str:
    currency = check.currency.code
    return f"Чек на {_label(check.amount, currency)} (${_format_usd(_usd_amount(check.amount, currency))})"


def _preview_description(check: Check) -> str:
    if check.description:
        return check.description
    if check.comment:
        return check.comment

    currency = check.currency.code
    label = _label(check.amount, currency)
    if check.activations > 1:
        return f"Откройте чек в Telegram, чтобы получить {label}. Доступно активаций: {check.activations_left}/{check.activations}."
    return f"Откройте чек в Telegram, чтобы получить {label}."


def _image_content_type(file_path: str | None) -> str:
    suffix = Path(file_path or "").suffix.lower()
    return {
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
    }.get(suffix, "image/jpeg")


class PreviewService:
    def __init__(
        self,
        *,
        bot_provider: Callable[[], Bot],
        service_config: PreviewServiceConfig,
    ) -> None:
        self._bot_provider = bot_provider
        self._config = service_config
        self._server: uvicorn.Server | None = None
        self._bot_username: str | None = None
        self.app = FastAPI(
            title="Check Preview",
            docs_url=None,
            redoc_url=None,
            openapi_url=None,
        )
        self._register_routes()

    async def _bot_start_url(self, token: str) -> str:
        if self._bot_username is None:
            bot = self._bot_provider()
            me = await bot.get_me()
            self._bot_username = me.username or "bot"
        return f"https://t.me/{self._bot_username}?start=check_{token}"

    async def _download_check_image(self, check: Check) -> tuple[bytes, str]:
        if check.image_file_id:
            try:
                bot = self._bot_provider()
                telegram_file = await bot.get_file(check.image_file_id)
                buffer = BytesIO()
                await bot.download(telegram_file, destination=buffer)
                return buffer.getvalue(), _image_content_type(telegram_file.file_path)
            except Exception:
                pass

        return (
            render_check_image(
                amount=check.amount,
                currency=check.currency.code,
                usd_amount=_usd_amount(check.amount, check.currency.code),
            ),
            "image/png",
        )

    def _register_routes(self) -> None:
        @self.app.get("/health")
        async def health() -> dict[str, str]:
            return {"status": "ok"}

        @self.app.get("/checks/{token}", response_class=HTMLResponse)
        async def check_preview_page(request: Request, token: str) -> HTMLResponse:
            check = await managers.checks.get(token)
            if check is None:
                raise HTTPException(status_code=404, detail="Check not found")

            version = check_preview_version(check)
            preview_url = build_check_preview_url(check.token, version=version) or str(
                request.url
            )
            image_url = build_check_preview_image_url(
                check.token, version=version
            ) or str(request.url_for("check_preview_image", token=check.token))
            claim_url = await self._bot_start_url(check.token)

            title = _preview_title(check)
            description = _preview_description(check)
            body_state = (
                "Чек уже получен."
                if check.activations_left <= 0
                else "Откройте чек через Telegram, чтобы забрать его."
            )

            escaped_title = html.escape(title, quote=True)
            escaped_description = html.escape(description, quote=True)
            escaped_claim_url = html.escape(claim_url, quote=True)
            escaped_preview_url = html.escape(preview_url, quote=True)
            escaped_image_url = html.escape(image_url, quote=True)

            page = f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escaped_title}</title>
  <meta name="description" content="{escaped_description}">
  <meta name="robots" content="noindex,nofollow,noarchive">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="Crypto Checks">
  <meta property="og:title" content="{escaped_title}">
  <meta property="og:description" content="{escaped_description}">
  <meta property="og:url" content="{escaped_preview_url}">
  <meta property="og:image" content="{escaped_image_url}">
  <meta name="twitter:card" content="summary_large_image">
  <style>
    :root {{
      color-scheme: light;
      font-family: Arial, sans-serif;
    }}
    body {{
      margin: 0;
      background: linear-gradient(180deg, #0b8d8c 0%, #0c585c 100%);
      color: #f5fbfb;
      min-height: 100vh;
      display: grid;
      place-items: center;
      padding: 24px;
    }}
    main {{
      width: min(560px, 100%);
      background: rgba(10, 32, 36, 0.38);
      border: 1px solid rgba(255, 255, 255, 0.16);
      border-radius: 24px;
      padding: 28px;
      backdrop-filter: blur(16px);
      box-shadow: 0 24px 70px rgba(0, 0, 0, 0.28);
    }}
    h1 {{
      margin: 0 0 12px;
      font-size: clamp(28px, 5vw, 42px);
      line-height: 1.05;
    }}
    p {{
      margin: 0 0 12px;
      font-size: 16px;
      line-height: 1.55;
      color: rgba(245, 251, 251, 0.92);
    }}
    a {{
      display: inline-block;
      margin-top: 8px;
      background: #f5fbfb;
      color: #0c585c;
      text-decoration: none;
      font-weight: 700;
      padding: 14px 18px;
      border-radius: 999px;
    }}
  </style>
</head>
<body>
  <main>
    <h1>{html.escape(title)}</h1>
    <p>{html.escape(description)}</p>
    <p>{html.escape(body_state)}</p>
    <a href="{escaped_claim_url}">Открыть в Telegram</a>
  </main>
</body>
</html>"""
            return HTMLResponse(page)

        @self.app.get("/checks/{token}/image", name="check_preview_image")
        async def check_preview_image(token: str) -> Response:
            check = await managers.checks.get(token)
            if check is None:
                raise HTTPException(status_code=404, detail="Check not found")

            data, content_type = await self._download_check_image(check)
            return Response(
                content=data,
                media_type=content_type,
                headers={"Cache-Control": "public, max-age=300"},
            )

    async def run(self) -> None:
        config = uvicorn.Config(
            app=self.app,
            host=self._config.host,
            port=self._config.port,
            log_level="info",
        )
        self._server = uvicorn.Server(config)
        await self._server.serve()

    async def close(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
