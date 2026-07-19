from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.filters import Command, Filter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, TelegramObject
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.keyboards import admin_keyboard
from app.security import CredentialCipher, parse_money
from app.services.admin import (
    add_inventory,
    create_category,
    create_product,
    get_admin_stats,
    list_catalog_for_admin,
    update_product_price,
)


class IsAdmin(Filter):
    async def __call__(self, event: TelegramObject, settings: Settings) -> bool:
        user = getattr(event, "from_user", None)
        return bool(user and user.id in settings.admin_ids)


router = Router(name="admin")
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())


class AdminStates(StatesGroup):
    add_category = State()
    add_product = State()
    add_stock = State()
    set_price = State()


async def _admin_home(target: Message) -> None:
    await target.answer(
        "🛠 <b>لوحة تحكم الإدارة</b>\n\nاختر العملية المطلوبة:",
        reply_markup=admin_keyboard(),
    )


@router.message(Command("admin"))
async def admin_home(message: Message, state: FSMContext) -> None:
    await state.clear()
    await _admin_home(message)


@router.callback_query(F.data == "admin:add_category")
async def category_prompt_callback(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.add_category)
    await callback.answer()
    if callback.message:
        await callback.message.answer("أرسل اسم القسم الجديد، مثال: <code>حسابات ChatGPT</code>")


@router.message(Command("add_category"))
async def category_prompt_command(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminStates.add_category)
    await message.answer("أرسل اسم القسم الجديد:")


@router.message(AdminStates.add_category, ~F.text.startswith("/"))
async def category_receive(
    message: Message,
    state: FSMContext,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    try:
        category = await create_category(session_factory, message.text or "")
    except (ValueError, IntegrityError):
        await message.answer("الاسم غير صالح أو أن القسم موجود مسبقًا. أرسل اسمًا آخر.")
        return
    await state.clear()
    await message.answer(
        f"✅ أُضيف القسم <b>{escape(category.name)}</b> بالرقم <code>{category.id}</code>."
    )
    await _admin_home(message)


async def _product_prompt(target: Message, state: FSMContext) -> None:
    await state.set_state(AdminStates.add_product)
    await target.answer(
        "أرسل بيانات المنتج بهذا الشكل:\n"
        "<code>رقم_القسم | اسم المنتج | السعر | الوصف</code>\n\n"
        "مثال:\n<code>1 | ChatGPT Plus شهر | 20.00 | حساب جاهز وتسليم فوري</code>"
    )


@router.callback_query(F.data == "admin:add_product")
async def product_prompt_callback(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message:
        await _product_prompt(callback.message, state)


@router.message(Command("add_product"))
async def product_prompt_command(message: Message, state: FSMContext) -> None:
    await _product_prompt(message, state)


@router.message(AdminStates.add_product, ~F.text.startswith("/"))
async def product_receive(
    message: Message,
    state: FSMContext,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    parts = [part.strip() for part in (message.text or "").split("|", 3)]
    if len(parts) != 4:
        await message.answer("الصيغة غير صحيحة. استخدم: <code>القسم | الاسم | السعر | الوصف</code>")
        return
    try:
        product = await create_product(
            session_factory, int(parts[0]), parts[1], parse_money(parts[2]), parts[3]
        )
    except (ValueError, IntegrityError):
        await message.answer("تعذر إضافة المنتج. تحقق من رقم القسم والاسم والسعر.")
        return
    await state.clear()
    await message.answer(
        f"✅ أُضيف المنتج <b>{escape(product.name)}</b> بالرقم <code>{product.id}</code>."
    )
    await _admin_home(message)


async def _stock_prompt(target: Message, state: FSMContext) -> None:
    await state.set_state(AdminStates.add_stock)
    await target.answer(
        "أرسل رقم المنتج في السطر الأول، ثم كل حساب في سطر مستقل:\n\n"
        "<code>رقم_المنتج\nemail@example.com|password|معلومة اختيارية\n"
        "email2@example.com|password2</code>\n\n"
        "تُشفّر البيانات قبل حفظها، وتُتجاهل النسخ المكررة تلقائيًا."
    )


@router.callback_query(F.data == "admin:add_stock")
async def stock_prompt_callback(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message:
        await _stock_prompt(callback.message, state)


@router.message(Command("add_stock"))
async def stock_prompt_command(message: Message, state: FSMContext) -> None:
    await _stock_prompt(message, state)


@router.message(AdminStates.add_stock, ~F.text.startswith("/"))
async def stock_receive(
    message: Message,
    state: FSMContext,
    session_factory: async_sessionmaker[AsyncSession],
    cipher: CredentialCipher,
) -> None:
    lines = [line.strip() for line in (message.text or "").splitlines() if line.strip()]
    if len(lines) < 2:
        await message.answer("يجب إرسال رقم المنتج وحساب واحد على الأقل.")
        return
    try:
        product_id = int(lines[0])
    except ValueError:
        await message.answer("السطر الأول يجب أن يكون رقم المنتج.")
        return
    credentials: list[tuple[str, str, str | None]] = []
    for line in lines[1:]:
        parts = [part.strip() for part in line.split("|", 2)]
        if len(parts) >= 2:
            credentials.append((parts[0], parts[1], parts[2] if len(parts) == 3 else None))
    try:
        inserted, skipped = await add_inventory(session_factory, cipher, product_id, credentials)
    except ValueError as exc:
        await message.answer(f"تعذر إضافة المخزون: {escape(str(exc))}")
        return
    try:
        await message.delete()
    except Exception:
        # Deletion is a best-effort privacy measure; encrypted database storage is still enforced.
        pass
    await state.clear()
    await message.answer(
        f"✅ أُضيف <b>{inserted}</b> حسابًا للمخزون.\n"
        f"تم تجاهل <b>{skipped}</b> سطرًا مكررًا أو غير صالح."
    )
    await _admin_home(message)


async def _price_prompt(target: Message, state: FSMContext) -> None:
    await state.set_state(AdminStates.set_price)
    await target.answer(
        "أرسل رقم المنتج والسعر الجديد هكذا:\n<code>رقم_المنتج | السعر</code>\n"
        "مثال: <code>2 | 17.50</code>"
    )


@router.callback_query(F.data == "admin:set_price")
async def price_prompt_callback(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message:
        await _price_prompt(callback.message, state)


@router.message(Command("set_price"))
async def price_prompt_command(message: Message, state: FSMContext) -> None:
    await _price_prompt(message, state)


@router.message(AdminStates.set_price, ~F.text.startswith("/"))
async def price_receive(
    message: Message,
    state: FSMContext,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    parts = [part.strip() for part in (message.text or "").split("|", 1)]
    if len(parts) != 2:
        await message.answer("استخدم الصيغة: <code>رقم_المنتج | السعر</code>")
        return
    try:
        product = await update_product_price(session_factory, int(parts[0]), parse_money(parts[1]))
    except ValueError:
        await message.answer("رقم المنتج أو السعر غير صالح.")
        return
    await state.clear()
    await message.answer(
        f"✅ أصبح سعر <b>{escape(product.name)}</b> هو <b>${product.price:.2f}</b>."
    )
    await _admin_home(message)


@router.callback_query(F.data == "admin:catalog")
async def catalog_callback(
    callback: CallbackQuery, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    categories, products = await list_catalog_for_admin(session_factory)
    lines = ["📋 <b>الكتالوج والمخزون</b>", "", "<b>الأقسام:</b>"]
    lines.extend(f"<code>{item.id}</code> — {escape(item.name)}" for item in categories)
    lines.extend(["", "<b>المنتجات:</b>"])
    lines.extend(
        f"<code>{product.id}</code> — {escape(product.name)} — ${product.price:.2f} — مخزون {stock}"
        for product, stock in products
    )
    await callback.answer()
    if callback.message:
        await callback.message.answer("\n".join(lines)[:4000], reply_markup=admin_keyboard())


@router.callback_query(F.data == "admin:stats")
async def stats_callback(
    callback: CallbackQuery, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    stats = await get_admin_stats(session_factory)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "📊 <b>إحصائيات المتجر</b>\n\n"
            f"الأعضاء: <b>{stats.users}</b>\n"
            f"المبيعات: <b>{stats.sales_count}</b>\n"
            f"إيرادات المبيعات: <b>${stats.sales_revenue:.2f}</b>\n"
            f"إجمالي الشحنات: <b>${stats.topups_total:.2f}</b>\n"
            f"المخزون المتاح: <b>{stats.available_stock}</b>",
            reply_markup=admin_keyboard(),
        )


@router.message(Command("stats"))
async def stats_command(
    message: Message, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    stats = await get_admin_stats(session_factory)
    await message.answer(
        f"الأعضاء: {stats.users}\nالمبيعات: {stats.sales_count}\n"
        f"الإيرادات: ${stats.sales_revenue:.2f}\nالشحنات: ${stats.topups_total:.2f}\n"
        f"المخزون: {stats.available_stock}"
    )


@router.message(Command("cancel"))
async def admin_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("تم إلغاء عملية الإدارة.", reply_markup=admin_keyboard())
