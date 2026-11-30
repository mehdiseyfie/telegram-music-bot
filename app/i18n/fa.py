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
    # Playlists
    "playlists.choose_size": "پلی‌لیست شما چند آهنگ داشته باشد؟",
    "playlists.size": "{count} آهنگ",
    "playlists.building": "⏳ در حال ساخت پلی‌لیست شما… این کار ممکن است تا یک دقیقه طول بکشد.",
    "playlists.ready": "🎉 پلی‌لیست <b>{title}</b> آماده است!",
    "playlists.fewer_tracks": "اسپاتیفای فقط {found} آهنگ از {requested} آهنگ درخواستی شما را داشت.",
    "playlists.open": "🎧 باز کردن در اسپاتیفای",
    "playlists.another": "🔁 ساخت یکی دیگر",
    "playlists.in_flight": "پلی‌لیست قبلی شما هنوز در حال ساخت است. لطفاً صبر کنید تا تمام شود.",
    "playlists.no_tracks": "اسپاتیفای آهنگی برای این انتخاب پیدا نکرد، بنابراین پلی‌لیستی ساخته نشد. انتخاب دیگری را امتحان کنید!",
    "playlists.rate_limited": "اسپاتیفای در حال حاضر شلوغ است. لطفاً یک دقیقه دیگر دوباره امتحان کنید.",
    "playlists.spotify_unavailable": "اسپاتیفای در حال حاضر پاسخ نمی‌دهد. لطفاً چند دقیقه دیگر دوباره امتحان کنید.",
    "playlists.failed": "در ساخت پلی‌لیست شما مشکلی پیش آمد. لطفاً دوباره امتحان کنید.",
    # Errors
    "errors.generic": "مشکلی در سمت ما پیش آمد. لطفاً چند لحظه دیگر دوباره امتحان کنید.",
    "errors.user_not_found": "حساب شما پیدا نشد. /start را بفرستید و دوباره امتحان کنید.",
    "errors.unknown_choice": "این گزینه دیگر در دسترس نیست. لطفاً دوباره از منو انتخاب کنید.",
}
