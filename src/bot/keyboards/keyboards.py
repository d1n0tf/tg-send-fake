from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

INLINE_CHECK_PLACEHOLDER = "10$ @username Comment..."


def main_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text='Кошелёк', icon_custom_emoji_id="5310191758255099001", callback_data="menu:wallet"),
        InlineKeyboardButton(text='Чеки', icon_custom_emoji_id="5311998535032409760", callback_data="menu:checks"),
    )
    return kb.as_markup()


def wallet_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="‹ Назад", callback_data="menu:start"))
    return kb.as_markup()


def checks_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="Создать чек", callback_data="checks:create"))
    kb.row(
        InlineKeyboardButton(
            text="Создать из чата",
            switch_inline_query="",
        )
    )
    kb.row(InlineKeyboardButton(text="Активные чеки", callback_data="checks:list"))
    kb.row(InlineKeyboardButton(text="‹ Назад", callback_data="menu:start"))
    return kb.as_markup()


def currencies_menu(codes: list[str]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    row = []
    for code in codes:
        row.append(InlineKeyboardButton(text=code, callback_data=f"check_currency:{code}"))
        if len(row) == 3:
            kb.row(*row)
            row = []
    if row:
        kb.row(*row)
    kb.row(InlineKeyboardButton(text="‹ Назад к чекам", callback_data="menu:checks"))
    return kb.as_markup()


def amount_menu(min_label: str, max_label: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text=f"Мин. {min_label}", callback_data="check_amount:min"),
        InlineKeyboardButton(text=f"Макс. {max_label}", callback_data="check_amount:max"),
    )
    kb.row(InlineKeyboardButton(text="‹ Назад", callback_data="checks:create"))
    return kb.as_markup()


def activations_menu(max_count: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="Пропустить", callback_data="check_activations:1"),
        InlineKeyboardButton(text=f"Макс. {max_count}", callback_data=f"check_activations:{max_count}"),
    )
    kb.row(InlineKeyboardButton(text="‹ Назад", callback_data="checks:create"))
    return kb.as_markup()


def check_manage_menu(token: str, page: int = 0) -> InlineKeyboardMarkup:
    page = max(0, page)
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="Поделиться чеком", switch_inline_query=f"check:{token}"))
    kb.row(InlineKeyboardButton(text="Показать QR-код", callback_data=f"check_qr:{page}:{token}"))
    kb.row(InlineKeyboardButton(text="Добавить описание", callback_data=f"check_desc:{page}:{token}"))
    kb.row(InlineKeyboardButton(text="Закрепить за пользователем", callback_data=f"check_pin:{page}:{token}"))
    kb.row(InlineKeyboardButton(text="Добавить картинку", callback_data=f"check_image:{page}:{token}"))
    kb.row(InlineKeyboardButton(text="Удалить чек", callback_data=f"check_delete:{page}:{token}"))
    kb.row(InlineKeyboardButton(text="‹ Назад к списку чеков", callback_data="menu:checks"))
    return kb.as_markup()

    
def checks_list_menu(
    rows: list[tuple[str, str, str]],
    *,
    page: int,
    total_pages: int,
) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    row = []
    for k, (emoji, token, label) in enumerate(rows):
        # if s := emoji.find('="'):
        #     emoji = emoji[s + 2:]
        #     text, icon_custom_emoji_id = label, emoji[:emoji.find('"')]
        # else:
        #     text, icon_custom_emoji_id = f"{emoji} {label}", None
        text, icon_custom_emoji_id = label, None
        row.append(InlineKeyboardButton(text=text, icon_custom_emoji_id=icon_custom_emoji_id, callback_data=f"check_open:{page}:{token}"))
        if k % 2 != 0:
            kb.row(*row)
            row = []
    if row:
        kb.row(*row)
    if total_pages > 1:
        prev_page = max(0, page - 1)
        next_page = min(total_pages - 1, page + 1)
        kb.row(
            InlineKeyboardButton(text="‹", callback_data=f"checks:list:{prev_page}"),
            InlineKeyboardButton(text=f"{page + 1}/{total_pages}", callback_data="checks:noop"),
            InlineKeyboardButton(text="›", callback_data=f"checks:list:{next_page}"),
        )
    kb.row(InlineKeyboardButton(text="‹ Назад", callback_data="menu:checks"))
    return kb.as_markup()


def claim_check(token: str, label: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text=f"Получить {label}", callback_data=f"check:{token}")
    )
    return kb.as_markup()


def claimed_check(label: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text=f"✅ Получено {label}", callback_data="check:claimed")
    )
    return kb.as_markup()
