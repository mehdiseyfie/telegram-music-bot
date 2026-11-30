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
    # Language
    "language.prompt": "🌐 <b>زبان</b>\n\nلطفاً زبان خود را انتخاب کنید:",
    "language.changed": "زبان روی فارسی تنظیم شد.",
    # Browsing
    "catalog.songs_prompt": "🎵 <b>کشف آهنگ‌ها</b>\n\nروی دکمه زیر بزنید و نام یک آهنگ را بنویسید، سپس آهنگ را انتخاب کنید تا بر اساس آن پلی‌لیست بسازیم.\n\nدر هر چت دیگری هم کار می‌کند: @{bot} و سپس نام آهنگ را بنویسید.",
    "catalog.search_songs": "🔍 جستجوی آهنگ",
    "catalog.artists_prompt": "🎤 <b>جستجوی هنرمندان</b>\n\nروی دکمه زیر بزنید و نام یک هنرمند را بنویسید، سپس هنرمند را انتخاب کنید تا از آثارش پلی‌لیست بسازیم.\n\nدر هر چت: @{bot} artist: و سپس نام را بنویسید.",
    "catalog.search_artists": "🔍 جستجوی هنرمند",
    "catalog.moods_title": "😊 <b>پلی‌لیست بر اساس حال و هوا</b>\n\nامروز چه حسی دارید؟",
    "catalog.mood.happy": "😊 شاد",
    "catalog.mood.sad": "😢 غمگین",
    "catalog.mood.energetic": "⚡ پرانرژی",
    "catalog.mood.calm": "🌿 آرام",
    "catalog.mood.romantic": "❤️ عاشقانه",
    "catalog.mood.angry": "😠 خشمگین",
    "catalog.genres_title": "🎸 <b>ژانرها</b> (صفحه {page} از {pages})\n\nیک ژانر انتخاب کنید یا آن را جستجو کنید.",
    "catalog.search_genres": "🔍 جستجوی ژانر",
    "catalog.previous": "◀️ قبلی",
    "catalog.next": "بعدی ▶️",
    "catalog.make_playlist": "✨ ساخت پلی‌لیست از این",
    "catalog.inline_track": "🎵 <b>{name}</b> — {artist}",
    "catalog.inline_artist": "🎤 <b>{name}</b>",
    "catalog.inline_artist_description": "هنرمند · برای اشتراک بزنید، سپس پلی‌لیست بسازید",
    "catalog.inline_genre": "🎸 <b>{name}</b>",
    "catalog.inline_genre_description": "ساخت پلی‌لیست {name}",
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
    # Channel membership
    "subscription.required": "📢 <b>عضویت در کانال</b>\n\nبرای استفاده از این ربات، ابتدا در کانال ما عضو شوید و سپس «عضو شدم» را بزنید.",
    "subscription.join_button": "📢 عضویت در کانال",
    "subscription.check_button": "✅ عضو شدم",
    "subscription.thanks": "از عضویت شما متشکریم! 🎉",
    "subscription.not_yet": "هنوز در کانال عضو نشده‌اید. عضو شوید و دوباره «عضو شدم» را بزنید.",
    "subscription.inline_button": "برای استفاده از ربات در کانال ما عضو شوید",
    # Errors
    "errors.rate_limited": "کمی سریع پیش می‌روید! لطفاً {seconds} ثانیه صبر کنید و دوباره امتحان کنید.",
    "errors.generic": "مشکلی در سمت ما پیش آمد. لطفاً چند لحظه دیگر دوباره امتحان کنید.",
    "errors.user_not_found": "حساب شما پیدا نشد. /start را بفرستید و دوباره امتحان کنید.",
    "errors.unknown_choice": "این گزینه دیگر در دسترس نیست. لطفاً دوباره از منو انتخاب کنید.",
}
