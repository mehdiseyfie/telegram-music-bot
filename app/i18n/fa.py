"""Persian messages. Same keys and placeholders as `en.py` (a test enforces it)."""

MESSAGES: dict[str, str] = {
    # Main menu
    "menu.title": (
        "🚀 <b>منوی اصلی</b>\n\n"
        "چطور می‌خواهید امروز به کشف موسیقی بپردازید؟ یکی از گزینه‌های زیر را انتخاب کنید:"
    ),
    "menu.discover_songs": "🎵 کشف آهنگ‌ها",
    "menu.explore_artists": "🎤 جستجوی هنرمندان",
    "menu.playlist_by_mood": "😊 پلی‌لیست بر اساس حال و هوا",
    "menu.dive_into_genres": "🎸 کاوش در ژانرها",
    "menu.change_language": "🌐 تغییر زبان",
    "menu.back": "🔙 بازگشت به منوی اصلی",
    "menu.coming_soon": "این بخش از ربات در حال بازسازی است و به‌زودی برمی‌گردد.",
    # Language
    "language.prompt": "🌐 <b>زبان</b>\n\nلطفاً زبان خود را انتخاب کنید:",
    "language.changed": "زبان روی فارسی تنظیم شد.",
    # Errors
    "errors.generic": "مشکلی در سمت ما پیش آمد. لطفاً چند لحظه دیگر دوباره امتحان کنید.",
    "errors.user_not_found": "حساب شما پیدا نشد. /start را بفرستید و دوباره امتحان کنید.",
    "errors.unknown_choice": "این گزینه دیگر در دسترس نیست. لطفاً دوباره از منو انتخاب کنید.",
}
