from __future__ import annotations

import html
import re
from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation
from io import BytesIO

import qrcode  # pyright: ignore[reportMissingModuleSource]
from aiogram import F, Router
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    ChosenInlineResult,
    InlineQuery,
    InlineQueryResultArticle,
    InlineQueryResultsButton,
    InputMediaPhoto,
    InputTextMessageContent,
    LinkPreviewOptions,
    Message,
)

from src.bot.keyboards import keyboards
from src.core import managers
from src.core.check_images import render_check_image
from src.core.models import Check

router = Router()


class CheckCreate(StatesGroup):
    amount = State()
    activations = State()
    description = State()
    pin_user = State()
    image = State()


@dataclass(frozen=True)
class Asset:
    code: str
    name: str
    url: str
    decimals: int = 8
    symbol: str | None = None
    emoji: str = "🪙"


ASSETS: tuple[Asset, ...] = (
    Asset("USDT", "Tether", "https://tether.to/", 2, "$", emoji='<tg-emoji emoji-id="5406841020769936275">☺️</tg-emoji>'),
    Asset("TON", "Toncoin", "https://ton.org/", emoji='<tg-emoji emoji-id="5406976471153545018">☺️</tg-emoji>'),
    Asset("SOL", "Solana", "https://solana.com/", emoji='<tg-emoji emoji-id="5407016676342401484">☺️</tg-emoji>'),
    Asset("TRX", "TRON", "https://tron.network/", emoji='<tg-emoji emoji-id="5406978786140918829">☺️</tg-emoji>'),
    Asset("BTC", "Bitcoin", "https://bitcoin.org/", emoji='<tg-emoji emoji-id="5409133571233319295">☺️</tg-emoji>'),
    Asset("ETH", "Ethereum", "https://ethereum.org/", emoji='<tg-emoji emoji-id="5406930321729948822">☺️</tg-emoji>'),
    Asset("DOGE", "Dogecoin", "https://dogecoin.org/", emoji='<tg-emoji emoji-id="5406581441536495663">🐶</tg-emoji>'),
    Asset("LTC", "Litecoin", "https://litecoin.org/", emoji='<tg-emoji emoji-id="5407128573125366746">☺️</tg-emoji>'),
    Asset("BNB", "Binance Coin", "https://binance.org/", emoji='<tg-emoji emoji-id="5406671889252781489">☺️</tg-emoji>'),
    Asset("USDC", "USD Coin", "https://www.centre.io/usdc", 2, "$", emoji='<tg-emoji emoji-id="5406575600380974539">☺️</tg-emoji>'),
    Asset("XAUT", "Tether Gold", "https://gold.tether.to/", emoji='<tg-emoji emoji-id="5407080001340215945">😊</tg-emoji>'),
)

CURRENCY_ALIASES = {
    "$": "USDT",
    "USD": "USDT",
    "USDT": "USDT",
    "TON": "TON",
    "SOL": "SOL",
    "TRX": "TRX",
    "BTC": "BTC",
    "ETH": "ETH",
    "DOGE": "DOGE",
    "LTC": "LTC",
    "BNB": "BNB",
    "USDC": "USDC",
    "XAUT": "XAUT",
}
KNOWN_CURRENCIES = frozenset(asset.code for asset in ASSETS)
ASSET_USD_RATES: dict[str, Decimal] = {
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
}
MIN_CHECK_USD = Decimal("0.02002")
CHECKS_PAGE_SIZE = 10

DEFAULT_CHECK_AMOUNT = Decimal("15")
DEFAULT_CHECK_CURRENCY = "USDT"
USDT_RUB_RATE = Decimal("70.906666666666666667")

CHECK_RE = re.compile(
    r"^\s*(?:(?P<prefix>\$)\s*)?"
    r"(?P<amount>\d+(?:[.,]\d+)?)"
    r"\s*(?P<currency>\$|[a-zA-Z]{2,10})?",
    re.IGNORECASE,
)

START_TEXT = """<tg-emoji emoji-id="5361914370068613491">👛</tg-emoji> <a href="https://t.me/CryptoBotRU/14">Мультивалютный криптокошелёк</a>. Покупайте, продавайте, храните, <a href="https://t.me/CryptoBotRU/228">отправляйте</a> и платите криптовалютой, когда хотите.\n
Подписывайтесь на <a href="https://t.me/CryptoBotRU">наш канал</a> и вступайте в <a href="https://t.me/CryptoBotRussian">наш чат</a>.\n
<tg-emoji emoji-id="5449850741667668411">🌿</tg-emoji> Весенний фестиваль с <b><tg-emoji emoji-id="5361914370068613491">👛</tg-emoji> Crypto Bot! <a href="https://t.me/send/app?startapp=spring-festival">Получить баллы ›</a></b>"""

CHECKS_TEXT = (
    '<a href="https://t.me/CryptoBotRU/23">​</a>Здесь вы можете создать чек для мгновенной отправки криптовалюты любому пользователю. <a href="https://youtu.be/hOxI23ZFtVI">Смотреть видеоинструкцию ›</a>'
)


def _format_decimal(value: Decimal) -> str:
    if value == 0:
        return "0"
    return f"{value.normalize():f}"


def _format_usd(value: Decimal) -> str:
    quantized = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{quantized:f}"


def _asset_by_code(code: str) -> Asset | None:
    code = code.upper()
    return next((asset for asset in ASSETS if asset.code == code), None)


def _label(amount: Decimal, currency: str) -> str:
    return f"{_format_decimal(amount)} {currency.upper()}"


def _rub_amount(amount: Decimal, currency: str) -> str:
    if currency.upper() != "USDT":
        return "0.00"
    return f"{amount * USDT_RUB_RATE:,.2f}"


def _usd_rate(currency: str) -> Decimal:
    return ASSET_USD_RATES.get(currency.upper(), Decimal("1"))


def _usd_amount(amount: Decimal, currency: str) -> Decimal:
    return amount * _usd_rate(currency)


def _btc_equivalent_text(total_usd: Decimal) -> str:
    if total_usd <= 0:
        return "0"

    satoshi = Decimal("0.00000001")
    btc_amount = (total_usd / _usd_rate("BTC")).quantize(
        satoshi,
        rounding=ROUND_DOWN,
    )
    if btc_amount <= 0:
        return f"< {satoshi}"
    return _format_decimal(btc_amount)


def _min_check_amount(currency: str) -> Decimal:
    amount = (MIN_CHECK_USD / _usd_rate(currency)).quantize(
        Decimal("0.00000001"),
        rounding=ROUND_DOWN,
    )
    return max(amount, Decimal("0.00000001"))


def _max_activations(balance: Decimal, amount: Decimal) -> int:
    if amount <= 0:
        return 0
    return max(0, min(48, int(balance // amount)))


def _minimum_balance_text(currency: str) -> str:
    min_amount = _min_check_amount(currency)
    return f"Минимальная сумма для создания чека: {_label(min_amount, currency)} (${_format_decimal(MIN_CHECK_USD)})."


async def _check_minimum_check_balance(
    tg_user_id: int, currency: str
) -> tuple[bool, Decimal, Decimal]:
    await managers.users.ensure_user(tg_user_id)
    await managers.wallets.ensure_wallet(tg_user_id)
    await _ensure_assets()

    balance = await managers.wallet_balances.get_user_balance(tg_user_id, currency)
    min_amount = _min_check_amount(currency)
    return balance >= min_amount, balance, min_amount


async def _has_any_minimum_check_balance(tg_user_id: int) -> bool:
    await managers.users.ensure_user(tg_user_id)
    await managers.wallets.ensure_wallet(tg_user_id)
    await _ensure_assets()

    for asset in ASSETS:
        balance = await managers.wallet_balances.get_user_balance(
            tg_user_id, asset.code
        )
        if balance >= _min_check_amount(asset.code):
            return True
    return False


def _check_text(amount: Decimal, currency: str) -> str:
    label = _label(amount, currency)
    return (
        f"Чек на {label} (${_format_usd(_usd_amount(amount, currency))}).\n"
    )


def _inline_button(
    text: str,
    start_parameter: str = "wallet",
) -> InlineQueryResultsButton:
    return InlineQueryResultsButton(
        text=text[:64],
        start_parameter=start_parameter,
    )


def _public_check_text(check: Check) -> str:
    currency = check.currency
    label = _label(check.amount, currency.code)
    text = f"Чек на {label} (${_format_usd(_usd_amount(check.amount, currency.code))})."
    if check.description:
        text += f"\n\n{html.escape(check.description)}"
    if check.activations > 1:
        text += f"\n\nАктиваций осталось: {check.activations_left}/{check.activations}"
    if check.pinned_tg_user_id is not None:
        text += "\n\nЧек закреплен за выбранным пользователем."
    return text


def _created_check_text(check: Check, link: str) -> str:
    currency = check.currency.code
    asset = _asset_by_code(currency)
    activations_text = (
        "<b>Любой</b> может активировать этот чек."
        if check.pinned_tg_user_id is None
        else f"Чек закреплен за пользователем {check.pinned_tg_user_id}."
    )
    if check.activations > 1:
        activations_text += f"\nКоличество активаций: {check.activations}."
    return (
        "<b>Чек\n\n"
        f"Сумма: {asset.emoji if asset else "🪙"} {_label(check.amount, currency)} (${_format_usd(_usd_amount(check.amount, currency))})\n\n</b>"
        f"{activations_text}\n\n"
        "Скопируйте ссылку, чтобы поделиться чеком:\n"
        f'<span class="tg-spoiler">{html.escape(link)}</span>\n\n'
        "<i><b>⚠️ Никогда не делайте</b> скриншот вашего чека и не отправляйте его никому! Ссылку на чек могут использовать мошенники, чтобы получить доступ к вашим средствам.</i>"
    )


def _received_text(amount: Decimal, currency: str) -> str:
    asset = _asset_by_code(currency)
    return f"📥 Вы получили {asset.emoji if asset else "🪙"} {_label(amount, currency)} (${_format_usd(_usd_amount(amount, currency))})."


def _parse_amount_currency(query: str) -> tuple[Decimal, str, str] | None:
    match = CHECK_RE.match(query)
    if not match:
        return None

    try:
        amount = Decimal(match.group("amount").replace(",", "."))
    except (InvalidOperation, AttributeError):
        return None
    if amount <= 0:
        return None

    raw_currency = (
        match.group("prefix") or match.group("currency") or DEFAULT_CHECK_CURRENCY
    )
    currency = CURRENCY_ALIASES.get(raw_currency.upper())
    if currency is None:
        return None

    return amount, currency, query[match.end() :].strip()


def _parse_check_query(query: str) -> tuple[Decimal, str, str | None] | None:
    parsed = _parse_amount_currency(query)
    if parsed is None:
        return None

    amount, currency, rest = parsed
    comment = None
    if rest:
        parts = rest.split(maxsplit=1)
        if parts[0].startswith("@"):
            comment = parts[1] if len(parts) > 1 else None
        else:
            comment = rest
    return amount, currency, comment


def _parse_inline_currency_shortcut(query: str) -> tuple[Decimal, str, str | None] | None:
    stripped = query.strip()
    if not stripped:
        return None

    raw_currency, _, rest = stripped.partition(" ")
    currency = CURRENCY_ALIASES.get(raw_currency.upper())
    if currency != DEFAULT_CHECK_CURRENCY:
        return None

    comment = None
    rest = rest.strip()
    if rest:
        parts = rest.split(maxsplit=1)
        if parts[0].startswith("@"):
            comment = parts[1] if len(parts) > 1 else None
        else:
            comment = rest
    return DEFAULT_CHECK_AMOUNT, currency, comment


async def _resolve_addcoins_target(message: Message, rest: str) -> int | None:
    for entity in message.entities or []:
        if entity.type == "text_mention" and entity.user is not None:
            return entity.user.id

    target = rest.split(maxsplit=1)[0] if rest else ""
    if not target:
        return None

    if target.isdigit():
        return int(target)

    if not target.startswith("@"):
        return None

    bot = message.bot
    if bot is None:
        return None

    try:
        chat = await bot.get_chat(target)
    except Exception:
        return None
    return chat.id


async def _check_link_for_bot(bot, token: str) -> str:
    me = await bot.get_me()
    username = me.username or "bot"
    return f"t.me/{username}?start=check_{token}"


def _qr_file(link: str) -> BufferedInputFile:
    image = qrcode.make(link)
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return BufferedInputFile(buffer.getvalue(), filename="check_qr.png")


def _check_photo_file(amount: Decimal, currency: str) -> BufferedInputFile:
    return BufferedInputFile(
        render_check_image(
            amount=amount,
            currency=currency,
            usd_amount=_usd_amount(amount, currency),
        ),
        filename=f"check_{currency.lower()}.png",
    )


def _message_photo_file_id(message: Message) -> str | None:
    if not message.photo:
        return None
    return message.photo[-1].file_id


async def _ensure_check_image_file_id(
    bot,
    owner_tg_user_id: int | None,
    check: Check,
) -> str | None:
    if check.image_file_id:
        return check.image_file_id
    if bot is None or owner_tg_user_id is None:
        return None

    try:
        uploaded_message = await bot.send_photo(
            owner_tg_user_id,
            _check_photo_file(check.amount, check.currency.code),
            disable_notification=True,
        )
    except Exception:
        return None

    file_id = _message_photo_file_id(uploaded_message)
    try:
        await bot.delete_message(owner_tg_user_id, uploaded_message.message_id)
    except Exception:
        pass

    if file_id is None:
        return None

    await managers.checks.set_image(check.token, file_id)
    check.image_file_id = file_id
    return file_id


async def _answer_check_with_photo(
    message: Message,
    *,
    amount: Decimal,
    currency: str,
    caption: str,
    reply_markup,
    image_file_id: str | None = None,
    token: str | None = None,
) -> bool:
    photo: str | BufferedInputFile = image_file_id or _check_photo_file(amount, currency)
    try:
        sent_message = await message.answer_photo(
            photo,
            caption=caption,
            show_caption_above_media=True,
            reply_markup=reply_markup,
        )
    except Exception:
        return False

    if image_file_id is not None:
        return True

    file_id = _message_photo_file_id(sent_message)
    if file_id is not None and token is not None:
        await managers.checks.set_image(token, file_id)

    return True


async def _send_created_check_card(message: Message, check: Check) -> None:
    link = await _check_link_for_bot(message.bot, check.token)
    if await _answer_check_with_photo(
        message,
        amount=check.amount,
        currency=check.currency.code,
        caption=_created_check_text(check, link),
        reply_markup=keyboards.check_manage_menu(check.token),
        image_file_id=check.image_file_id,
        token=check.token,
    ):
        return
    await message.answer(
        _created_check_text(check, link),
        reply_markup=keyboards.check_manage_menu(check.token),
    )


async def _send_check_card(
    event: Message | CallbackQuery,
    check: Check,
    *,
    page: int = 0,
) -> None:
    link = await _check_link_for_bot(event.bot, check.token)
    text = _created_check_text(check, link)
    reply_markup = keyboards.check_manage_menu(check.token, page=page)
    if isinstance(event, CallbackQuery):
        await event.answer()
        callback_message = event.message
        if isinstance(callback_message, Message):
            await callback_message.edit_text(text, reply_markup=reply_markup)
        return
    await event.answer(text, reply_markup=reply_markup)


async def _get_owned_check(token: str, tg_user_id: int) -> Check | None:
    check = await managers.checks.get(token)
    if check is None:
        return None
    if check.creator.tg_user_id != tg_user_id:
        return None
    return check


def _parse_checks_page(data: str | None) -> int:
    if not data:
        return 0
    parts = data.split(":")
    if len(parts) < 3:
        return 0
    try:
        return max(0, int(parts[2]))
    except ValueError:
        return 0


def _parse_page_token(data: str | None, prefix: str) -> tuple[int, str]:
    raw = (data or "").removeprefix(prefix)
    page_text, separator, token = raw.partition(":")
    if not separator:
        return 0, page_text
    try:
        page = max(0, int(page_text))
    except ValueError:
        return 0, raw
    return page, token


def _checks_list_rows(checks: list[Check]) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    for check in checks:
        if check.activations_left <= 0:
            continue
        currency = check.currency.code
        asset = _asset_by_code(currency)
        rows.append(
            (
                asset.emoji if asset else "🪙",
                check.token,
                f"{_label(check.amount, currency)}",
            )
        )
    return rows


async def _send_checks_list(event: Message | CallbackQuery, page: int = 0) -> None:
    tg_user = event.from_user
    if tg_user is None:
        return
    total_count = await managers.checks.count_active_for_creator(tg_user.id)
    total_pages = max(1, (total_count + CHECKS_PAGE_SIZE - 1) // CHECKS_PAGE_SIZE)
    page = min(max(0, page), total_pages - 1)
    checks = await managers.checks.list_active_for_creator(
        tg_user.id,
        offset=page * CHECKS_PAGE_SIZE,
        limit=CHECKS_PAGE_SIZE,
    )
    text = (
        "Здесь вы можете управлять своими созданными чеками.\n\n"
        if total_count
        else "У вас пока нет активных чеков."
    )
    await _send_or_edit_menu(
        event,
        text,
        keyboards.checks_list_menu(
            _checks_list_rows(checks),
            page=page,
            total_pages=total_pages,
        ),
    )


def _parse_decimal_input(text: str | None) -> Decimal | None:
    if not text:
        return None
    match = re.search(r"\d+(?:[.,]\d+)?", text)
    if not match:
        return None
    try:
        amount = Decimal(match.group(0).replace(",", "."))
    except InvalidOperation:
        return None
    return amount if amount > 0 else None


async def _prompt_check_amount(
    callback: CallbackQuery, state: FSMContext, code: str
) -> None:
    if callback.from_user is None:
        return
    has_minimum, balance, min_amount = await _check_minimum_check_balance(
        callback.from_user.id,
        code,
    )
    if not has_minimum:
        await state.clear()
        await callback.answer(
            f"{_minimum_balance_text(code)}\nВаш баланс: {_label(balance, code)}.",
            show_alert=True,
        )
        return

    await state.set_state(CheckCreate.amount)
    await state.update_data(
        currency=code,
        balance=str(balance),
        min_amount=str(min_amount),
    )
    text = (
        f"Пришлите сумму чека в {code}. Если вы хотите создать мультичек, "
        "введите кратную вашему балансу сумму одной активации.\n\n"
        f"Ваш баланс: {_label(balance, code)} (${_format_usd(_usd_amount(balance, code))})"
    )
    callback_message = callback.message
    await callback.answer()
    if isinstance(callback_message, Message):
        await callback_message.edit_text(
            text,
            reply_markup=keyboards.amount_menu(
                _label(min_amount, code),
                _label(balance, code),
            ),
        )


async def _prompt_check_activations(
    event: Message | CallbackQuery,
    state: FSMContext,
    amount: Decimal,
) -> None:
    data = await state.get_data()
    code = str(data["currency"])
    balance = Decimal(str(data["balance"]))
    min_amount = Decimal(str(data["min_amount"]))

    if amount < min_amount:
        text = f"Минимальная сумма: {_label(min_amount, code)}."
    elif amount > balance:
        text = f"Недостаточно средств. Ваш баланс: {_label(balance, code)}."
    else:
        text = ""
    if text:
        if isinstance(event, CallbackQuery):
            await event.answer(text, show_alert=True)
        else:
            await event.answer(text)
        return

    max_count = _max_activations(balance, amount)
    if max_count < 1:
        text = "Недостаточно средств для создания чека."
        if isinstance(event, CallbackQuery):
            await event.answer(text, show_alert=True)
        else:
            await event.answer(text)
        return

    await state.set_state(CheckCreate.activations)
    await state.update_data(amount=str(amount), max_activations=max_count)
    text = "Пришлите количество активаций, чтобы создать мультичек (до 48 активаций)."
    if isinstance(event, CallbackQuery):
        await event.answer()
        callback_message = event.message
        if isinstance(callback_message, Message):
            await callback_message.edit_text(
                text,
                reply_markup=keyboards.activations_menu(max_count),
            )
    else:
        await event.answer(text, reply_markup=keyboards.activations_menu(max_count))


async def _create_check_from_state(
    message: Message,
    state: FSMContext,
    activations: int,
    creator_tg_user_id: int,
) -> None:
    data = await state.get_data()
    code = str(data["currency"])
    amount = Decimal(str(data["amount"]))
    max_activations = int(data["max_activations"])
    if activations < 1 or activations > max_activations or activations > 48:
        await message.answer(f"Введите количество от 1 до {max_activations}.")
        return

    has_minimum, balance, min_amount = await _check_minimum_check_balance(
        creator_tg_user_id,
        code,
    )
    if not has_minimum:
        await message.answer(
            f"{_minimum_balance_text(code)}\nВаш баланс: {_label(balance, code)}."
        )
        return

    required_amount = amount * activations
    if balance < required_amount:
        await message.answer(
            "Недостаточно средств для создания чека.\n"
            f"Нужно: {_label(required_amount, code)}.\n"
            f"Ваш баланс: {_label(balance, code)}."
        )
        return

    asset = _asset_by_code(code)
    check = await managers.checks.create_check(
        creator_tg_user_id,
        code,
        amount,
        activations=activations,
        currency_name=asset.name if asset is not None else code,
    )
    check = await managers.checks.get(check.token) or check
    await state.clear()
    await _send_created_check_card(message, check)


async def _ensure_assets() -> None:
    for asset in ASSETS:
        await managers.currencies.ensure_currency(
            asset.code,
            name=asset.name,
            decimals=asset.decimals,
            symbol=asset.symbol,
        )


async def _wallet_text(tg_user_id: int) -> str:
    await managers.users.ensure_user(tg_user_id)
    await managers.wallets.ensure_wallet(tg_user_id)
    await _ensure_assets()

    total_usd = Decimal("0")
    lines = ['<tg-emoji emoji-id="5310191758255099001">👛</tg-emoji> <b>Кошелёк</b>', ""]
    for asset in ASSETS:
        amount = await managers.wallet_balances.get_user_balance(tg_user_id, asset.code)
        total_usd += _usd_amount(amount, asset.code)
        lines.append(
            f'{asset.emoji} <a href="{asset.url}">{html.escape(asset.name)}</a>: '
            f"{_format_decimal(amount)} {asset.code}"
        )
        lines.append("")
    lines.append(f"≈ {_btc_equivalent_text(total_usd)} BTC (${total_usd.normalize():f})")
    return "\n".join(lines)


async def _send_or_edit_menu(event: Message | CallbackQuery, text: str, reply_markup, link_preview_options: LinkPreviewOptions | None = None):
    if isinstance(event, CallbackQuery):
        await event.answer()
        callback_message = event.message
        if isinstance(callback_message, Message):
            await callback_message.edit_text(text, reply_markup=reply_markup, link_preview_options=link_preview_options)
        return
    await event.answer(text, reply_markup=reply_markup, link_preview_options=link_preview_options)


async def _send_check_message(
    message: Message,
    creator_tg_user_id: int,
    amount: Decimal,
    currency: str,
    comment: str | None = None,
) -> None:
    has_minimum, balance, min_amount = await _check_minimum_check_balance(
        creator_tg_user_id,
        currency,
    )
    if not has_minimum:
        await message.answer(
            f"{_minimum_balance_text(currency)}\nВаш баланс: {_label(balance, currency)}."
        )
        return
    if amount < min_amount:
        await message.answer(_minimum_balance_text(currency))
        return
    if amount > balance:
        await message.answer(
            "Недостаточно средств для создания чека.\n"
            f"Нужно: {_label(amount, currency)}.\n"
            f"Ваш баланс: {_label(balance, currency)}."
        )
        return

    asset = _asset_by_code(currency)
    check = await managers.checks.create_check(
        creator_tg_user_id,
        currency,
        amount,
        comment=comment,
        currency_name=asset.name if asset else currency,
    )
    label = _label(amount, currency)
    if await _answer_check_with_photo(
        message,
        amount=amount,
        currency=currency,
        caption=_check_text(amount, currency),
        reply_markup=keyboards.claim_check(check.token, label),
        image_file_id=check.image_file_id,
        token=check.token,
    ):
        return
    await message.answer(
        _check_text(amount, currency),
        reply_markup=keyboards.claim_check(check.token, label),
    )


@router.message(Command("start"))
async def start(message: Message, command: CommandObject) -> None:
    if message.from_user is not None:
        await managers.users.ensure_user(message.from_user.id)
    if message.from_user is not None and command.args == "wallet":
        await message.answer(
            await _wallet_text(message.from_user.id),
            reply_markup=keyboards.wallet_menu(),
        )
        return
    if command.args == "inline_help":
        await message.answer(
            "Формат inline-чека: <code>10 USDT</code>, <code>0.5 TON</code> или <code>10$</code>."
        )
        return
    if (
        message.from_user is not None
        and command.args
        and command.args.startswith("check_")
    ):
        token = command.args.removeprefix("check_")
        try:
            claimed = await managers.checks.claim(token, message.from_user.id)
        except ValueError as exc:
            if str(exc) == "SELF_CLAIM":
                await message.answer("Нельзя получить собственный чек.")
                return
            if str(exc) == "PINNED_USER":
                await message.answer("Этот чек закреплен за другим пользователем.")
                return
            if str(exc) == "INSUFFICIENT_FUNDS":
                await message.answer(
                    "Чек временно недоступен: недостаточно средств у отправителя."
                )
                return
            raise
        if claimed is None:
            await message.answer("Чек не найден.")
            return
        if claimed.already_claimed:
            await message.answer("Этот чек уже активирован.")
            return
        await message.answer(
            _received_text(claimed.check.amount, claimed.currency.code)
        )
        return
    await message.answer(START_TEXT, reply_markup=keyboards.main_menu())


@router.callback_query(F.data == "menu:start")
async def start_callback(callback: CallbackQuery) -> None:
    if callback.from_user is not None:
        await managers.users.ensure_user(callback.from_user.id)
    await _send_or_edit_menu(callback, START_TEXT, keyboards.main_menu())


@router.message(Command("wallet"))
async def wallet(message: Message) -> None:
    if message.from_user is None:
        return
    await message.answer(
        await _wallet_text(message.from_user.id),
        reply_markup=keyboards.wallet_menu(),
    )


@router.callback_query(F.data == "menu:wallet")
async def wallet_callback(callback: CallbackQuery) -> None:
    if callback.from_user is None:
        return
    await _send_or_edit_menu(
        callback,
        await _wallet_text(callback.from_user.id),
        keyboards.wallet_menu(),
    )


@router.message(Command("checks"))
async def checks(message: Message) -> None:
    if message.from_user is not None:
        await managers.users.ensure_user(message.from_user.id)
    await message.answer(CHECKS_TEXT, reply_markup=keyboards.checks_menu(), link_preview_options=LinkPreviewOptions(is_disabled=False))


@router.callback_query(F.data == "menu:checks")
async def checks_callback(callback: CallbackQuery) -> None:
    if callback.from_user is not None:
        await managers.users.ensure_user(callback.from_user.id)
    await _send_or_edit_menu(callback, CHECKS_TEXT, keyboards.checks_menu(), link_preview_options=LinkPreviewOptions(is_disabled=False),)


@router.callback_query(F.data == "checks:create")
async def create_check_callback(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.from_user is not None and not await _has_any_minimum_check_balance(
        callback.from_user.id
    ):
        await callback.answer(
            "Для создания чека нужен баланс от 0.02002 USDT или эквивалент в другой валюте.",
            show_alert=True,
        )
        return
    await callback.answer()
    callback_message = callback.message
    if not isinstance(callback_message, Message):
        return
    await callback_message.edit_text(
        "Выберите криптовалюту для создания чека.",
        reply_markup=keyboards.currencies_menu([asset.code for asset in ASSETS]),
    )


@router.callback_query(F.data.startswith("check_currency:"))
async def select_check_currency(callback: CallbackQuery, state: FSMContext) -> None:
    code = (callback.data or "").removeprefix("check_currency:").upper()
    if code not in KNOWN_CURRENCIES:
        await callback.answer("Валюта не поддерживается.", show_alert=True)
        return
    await _prompt_check_amount(callback, state, code)


@router.callback_query(CheckCreate.amount, F.data.startswith("check_amount:"))
async def select_check_amount(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    kind = (callback.data or "").removeprefix("check_amount:")
    amount = (
        Decimal(str(data["min_amount"]))
        if kind == "min"
        else Decimal(str(data["balance"]))
    )
    await _prompt_check_activations(callback, state, amount)


@router.message(CheckCreate.amount)
async def receive_check_amount(message: Message, state: FSMContext) -> None:
    amount = _parse_decimal_input(message.text)
    if amount is None:
        await message.answer("Пришлите сумму числом.")
        return
    await _prompt_check_activations(message, state, amount)


@router.callback_query(CheckCreate.activations, F.data.startswith("check_activations:"))
async def select_check_activations(callback: CallbackQuery, state: FSMContext) -> None:
    callback_message = callback.message
    if callback.from_user is None or not isinstance(callback_message, Message):
        return
    try:
        activations = int((callback.data or "").removeprefix("check_activations:"))
    except ValueError:
        await callback.answer("Некорректное количество.", show_alert=True)
        return
    await callback.answer()
    await _create_check_from_state(
        callback_message, state, activations, callback.from_user.id
    )


@router.message(CheckCreate.activations)
async def receive_check_activations(message: Message, state: FSMContext) -> None:
    if message.from_user is None:
        return
    try:
        activations = int((message.text or "").strip())
    except ValueError:
        await message.answer("Пришлите количество активаций числом.")
        return
    await _create_check_from_state(message, state, activations, message.from_user.id)


@router.callback_query(F.data == "checks:noop")
async def checks_noop_callback(callback: CallbackQuery) -> None:
    await callback.answer()


@router.callback_query(F.data.startswith("checks:list"))
async def checks_list_callback(callback: CallbackQuery) -> None:
    await _send_checks_list(callback, _parse_checks_page(callback.data))


@router.callback_query(F.data.startswith("check_open:"))
async def open_check_callback(callback: CallbackQuery) -> None:
    page, token = _parse_page_token(callback.data, "check_open:")
    check = await _get_owned_check(token, callback.from_user.id)
    if check is None:
        await callback.answer("Чек не найден.", show_alert=True)
        return
    await _send_check_card(callback, check, page=page)


@router.callback_query(F.data.startswith("check_qr:"))
async def show_check_qr(callback: CallbackQuery) -> None:
    _, token = _parse_page_token(callback.data, "check_qr:")
    check = await _get_owned_check(token, callback.from_user.id)
    if check is None:
        await callback.answer("Чек не найден.", show_alert=True)
        return
    link = await _check_link_for_bot(callback.bot, check.token)
    await callback.answer()
    callback_message = callback.message
    if isinstance(callback_message, Message):
        await callback_message.answer_photo(_qr_file(link), caption=link)


@router.callback_query(F.data.startswith("check_desc:"))
async def request_check_description(callback: CallbackQuery, state: FSMContext) -> None:
    page, token = _parse_page_token(callback.data, "check_desc:")
    check = await _get_owned_check(token, callback.from_user.id)
    if check is None:
        await callback.answer("Чек не найден.", show_alert=True)
        return
    await state.set_state(CheckCreate.description)
    await state.update_data(token=token, page=page)
    await callback.answer()
    callback_message = callback.message
    if isinstance(callback_message, Message):
        await callback_message.answer(
            "Пришлите описание для чека. Чтобы удалить описание, отправьте «-»."
        )


@router.message(CheckCreate.description)
async def receive_check_description(message: Message, state: FSMContext) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    token = str(data.get("token", ""))
    page = int(data.get("page", 0))
    check = await _get_owned_check(token, message.from_user.id)
    if check is None:
        await state.clear()
        await message.answer("Чек не найден.")
        return

    raw_description = (message.text or "").strip()
    description = None if raw_description in {"", "-"} else raw_description[:256]
    await managers.checks.update_description(token, description)
    check = await managers.checks.get(token) or check
    await state.clear()
    await message.answer("Описание обновлено.")
    await _send_check_card(message, check, page=page)


@router.callback_query(F.data.startswith("check_pin:"))
async def request_check_pin(callback: CallbackQuery, state: FSMContext) -> None:
    page, token = _parse_page_token(callback.data, "check_pin:")
    check = await _get_owned_check(token, callback.from_user.id)
    if check is None:
        await callback.answer("Чек не найден.", show_alert=True)
        return
    await state.set_state(CheckCreate.pin_user)
    await state.update_data(token=token, page=page)
    await callback.answer()
    callback_message = callback.message
    if isinstance(callback_message, Message):
        await callback_message.answer(
            "Пришлите @username или Telegram ID пользователя. Чтобы снять закрепление, отправьте «-»."
        )


@router.message(CheckCreate.pin_user)
async def receive_check_pin(message: Message, state: FSMContext) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    token = str(data.get("token", ""))
    page = int(data.get("page", 0))
    check = await _get_owned_check(token, message.from_user.id)
    if check is None:
        await state.clear()
        await message.answer("Чек не найден.")
        return

    raw_target = (message.text or "").strip()
    if raw_target in {"", "-"}:
        target_tg_user_id = None
    else:
        target_tg_user_id = await _resolve_addcoins_target(message, raw_target)
        if target_tg_user_id is None:
            await message.answer(
                "Не удалось определить пользователя. Пришлите @username или Telegram ID."
            )
            return

    await managers.checks.pin_to_user(token, target_tg_user_id)
    check = await managers.checks.get(token) or check
    await state.clear()
    await message.answer("Закрепление обновлено.")
    await _send_check_card(message, check, page=page)


@router.callback_query(F.data.startswith("check_image:"))
async def request_check_image(callback: CallbackQuery, state: FSMContext) -> None:
    page, token = _parse_page_token(callback.data, "check_image:")
    check = await _get_owned_check(token, callback.from_user.id)
    if check is None:
        await callback.answer("Чек не найден.", show_alert=True)
        return
    await state.set_state(CheckCreate.image)
    await state.update_data(token=token, page=page)
    await callback.answer()
    callback_message = callback.message
    if isinstance(callback_message, Message):
        await callback_message.answer(
            "Пришлите картинку для чека. Чтобы удалить картинку, отправьте «-»."
        )


@router.message(CheckCreate.image)
async def receive_check_image(message: Message, state: FSMContext) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    token = str(data.get("token", ""))
    page = int(data.get("page", 0))
    check = await _get_owned_check(token, message.from_user.id)
    if check is None:
        await state.clear()
        await message.answer("Чек не найден.")
        return

    if (message.text or "").strip() == "-":
        image_file_id = None
    elif message.photo:
        image_file_id = message.photo[-1].file_id
    else:
        await message.answer("Пришлите фото или «-», чтобы удалить картинку.")
        return

    await managers.checks.set_image(token, image_file_id)
    check = await managers.checks.get(token) or check
    await state.clear()
    await message.answer("Картинка обновлена.")
    await _send_check_card(message, check, page=page)


@router.callback_query(F.data.startswith("check_delete:"))
async def delete_check_callback(callback: CallbackQuery) -> None:
    page, token = _parse_page_token(callback.data, "check_delete:")
    check = await _get_owned_check(token, callback.from_user.id)
    if check is None:
        await callback.answer("Чек не найден.", show_alert=True)
        return
    await managers.checks.delete(token)
    await _send_checks_list(callback, page=page)


@router.message(Command("check"))
async def create_check_command(message: Message, command: CommandObject) -> None:
    if message.from_user is None:
        return

    parsed = _parse_check_query(command.args or "")
    if parsed is None:
        parsed = (DEFAULT_CHECK_AMOUNT, DEFAULT_CHECK_CURRENCY, None)
    amount, currency, comment = parsed
    await _send_check_message(message, message.from_user.id, amount, currency, comment)


@router.message(Command("addcoins"))
async def addcoins(message: Message, command: CommandObject) -> None:
    if message.from_user is None:
        return
    if not await managers.users.is_admin(message.from_user.id):
        return

    parsed = _parse_amount_currency(command.args or "")
    if parsed is None:
        await message.answer("Использование: <code>/addcoins 15 USDT @username</code>")
        return

    amount, currency, rest = parsed
    if currency not in KNOWN_CURRENCIES:
        await message.answer(
            f"Валюта <code>{html.escape(currency)}</code> не поддерживается."
        )
        return

    target_tg_user_id = await _resolve_addcoins_target(message, rest)
    if target_tg_user_id is None:
        await message.answer(
            "Не удалось определить пользователя. Используйте @username или Telegram ID."
        )
        return

    asset = _asset_by_code(currency)
    balance, _ = await managers.wallet_balances.apply_user_amount(
        target_tg_user_id,
        currency,
        amount,
        reason=f"admin_add:{message.from_user.id}",
        allow_negative=False,
        currency_name=asset.name if asset is not None else currency,
    )
    await message.answer(
        "✅ Добавлено "
        f"{_label(amount, currency)} пользователю <code>{target_tg_user_id}</code>.\n"
        f"Баланс: {_label(balance.amount, currency)}."
    )


@router.callback_query(F.data.startswith("check:"))
async def claim_check(callback: CallbackQuery) -> None:
    data = callback.data or ""
    if data == "check:claimed":
        await callback.answer("Этот чек уже получен.")
        return

    token = data.removeprefix("check:")
    try:
        claimed = await managers.checks.claim(token, callback.from_user.id)
    except ValueError as exc:
        if str(exc) == "SELF_CLAIM":
            await callback.answer("Нельзя получить собственный чек.", show_alert=True)
            return
        if str(exc) == "PINNED_USER":
            await callback.answer(
                "Этот чек закреплен за другим пользователем.", show_alert=True
            )
            return
        if str(exc) == "INSUFFICIENT_FUNDS":
            await callback.answer(
                "У отправителя недостаточно средств.", show_alert=True
            )
            return
        raise

    if claimed is None:
        await callback.answer("Чек не найден.", show_alert=True)
        return

    amount = claimed.check.amount
    currency = claimed.currency.code
    label = _label(amount, currency)
    bot = callback.bot

    should_close_check = claimed.check.activations_left <= 0

    if claimed.already_claimed:
        await callback.answer("Этот чек уже получен.", show_alert=True)
    else:
        await callback.answer("Чек получен.")
        try:
            if bot is not None:
                await bot.send_message(
                    callback.from_user.id,
                    _received_text(amount, currency),
                )
        except Exception:
            pass

    if not should_close_check:
        return

    reply_markup = keyboards.claimed_check(label)
    callback_message = callback.message
    if isinstance(callback_message, Message):
        await callback_message.edit_reply_markup(reply_markup=reply_markup)
    elif callback.inline_message_id and bot is not None:
        await bot.edit_message_reply_markup(
            inline_message_id=callback.inline_message_id,
            reply_markup=reply_markup,
        )


@router.inline_query()
async def inline_check(inline_query: InlineQuery) -> None:
    if inline_query.from_user is None:
        return

    query = inline_query.query.strip()
    if query.startswith("check:"):
        token = query.removeprefix("check:").strip()
        check = await managers.checks.get(token)
        if (
            check is None
            or check.creator.tg_user_id != inline_query.from_user.id
            or check.activations_left <= 0
        ):
            await inline_query.answer([], cache_time=1, is_personal=True)
            return

        currency = check.currency.code
        label = _label(check.amount, currency)
        reply_markup = keyboards.claim_check(check.token, label)
        result = InlineQueryResultArticle(
            id=check.token,
            title=f"Чек на {label}",
            description="Отправить чек в выбранный чат",
            input_message_content=InputTextMessageContent(
                message_text=_public_check_text(check),
                parse_mode=ParseMode.HTML,
            ),
            reply_markup=reply_markup,
        )
        await inline_query.answer([result], cache_time=1, is_personal=True)
        return

    parsed = _parse_check_query(query)
    if parsed is None:
        parsed = _parse_inline_currency_shortcut(query)
    if parsed is None:
        await inline_query.answer(
            [],
            cache_time=1,
            is_personal=True,
            button=_inline_button("Формат: 10 USDT или 10$.", "inline_help"),
        )
        return

    amount, currency, comment = parsed
    has_minimum, balance, min_amount = await _check_minimum_check_balance(
        inline_query.from_user.id,
        currency,
    )
    if not has_minimum or amount < min_amount or amount > balance:
        if amount < min_amount:
            button_text = f"Минимум: {_label(min_amount, currency)}"
        elif amount > balance:
            button_text = f"Недостаточно средств: {_label(balance, currency)}"
        else:
            button_text = _minimum_balance_text(currency)
        await inline_query.answer(
            [],
            cache_time=1,
            is_personal=True,
            button=_inline_button(button_text, "wallet"),
        )
        return

    asset = _asset_by_code(currency)
    check = await managers.checks.create_check(
        inline_query.from_user.id,
        currency,
        amount,
        comment=comment,
        currency_name=asset.name if asset else currency,
    )
    label = _label(amount, currency)
    result = InlineQueryResultArticle(
        id=check.token,
        title=f"Чек на {label}",
        description="Отправить чек в выбранный чат",
        input_message_content=InputTextMessageContent(
            message_text=_check_text(amount, currency),
            parse_mode=ParseMode.HTML,
        ),
        reply_markup=keyboards.claim_check(check.token, label),
    )
    await inline_query.answer([result], cache_time=1, is_personal=True)


@router.chosen_inline_result()
async def chosen_inline_result(chosen: ChosenInlineResult) -> None:
    if chosen.from_user is None or not chosen.inline_message_id:
        return

    check = await managers.checks.get(chosen.result_id)
    if check is None or check.creator.tg_user_id != chosen.from_user.id:
        return

    image_file_id = await _ensure_check_image_file_id(
        chosen.bot,
        chosen.from_user.id,
        check,
    )
    if image_file_id is None:
        return

    currency = check.currency.code
    label = _label(check.amount, currency)
    caption = (
        _public_check_text(check)
        if chosen.query.strip().startswith("check:")
        else _check_text(check.amount, currency)
    )
    try:
        await chosen.bot.edit_message_media(  # type: ignore
            inline_message_id=chosen.inline_message_id,
            media=InputMediaPhoto(
                media=image_file_id,
                caption=caption,
                parse_mode=ParseMode.HTML,
                show_caption_above_media=True,
            ),
            reply_markup=keyboards.claim_check(check.token, label),
        )
    except Exception:
        return
