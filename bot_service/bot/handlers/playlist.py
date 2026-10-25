#local playlist.py
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import CallbackContext
from ..services.spotify import create_playlist, create_playlist_from_song,sp, create_playlist_from_genre, create_playlist_from_artist, create_playlist_from_mood
import logging
from database_service.database.crud import create_playlist_for_database, get_or_create_user, create_playlist_tracks_bulk, update_playlist_track_count
import asyncio
import database_service.database as database
from ..utils.language import get_text
logger = logging.getLogger(__name__)

async def create_playlist_from_inline(update: Update, context: CallbackContext) -> None:
    chosen_result = update.chosen_inline_result
    result_id, item_id = chosen_result.result_id.split('_', 1)
    keyboard = [
        [InlineKeyboardButton("50 tracks", callback_data=f"50_{result_id}_{item_id}"),
         InlineKeyboardButton("100 tracks", callback_data=f"100_{result_id}_{item_id}")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await context.bot.send_message(chat_id=update.effective_user.id, 
                                   text='How many tracks do you want in your playlist?', 
                                   reply_markup=reply_markup)
async def create_playlist_with_count(update: Update, context: CallbackContext, track_count: int, callback_data: str):
    data_type, data_id = callback_data.split('_', 1)
    try:
        with database.SessionLocal() as db:
            # The button may be pressed by someone who only saw an inline result and has no row yet
            user = await asyncio.to_thread(get_or_create_user, db, update.effective_user.id, update.effective_user.username, update.effective_user.language_code)
        
        if data_type == 'mood':
            mood = data_id
            tracks = await create_playlist_from_mood(mood, target_count=track_count)
            playlist_title = f"{mood.capitalize()} Mood Playlist"
        elif data_type == 'genre':
            genre = data_id
            tracks = await create_playlist_from_genre(genre, target_count=track_count)
            playlist_title = f"{genre.capitalize()} Genre Playlist"
        elif data_type in ['song', 'track']:
            tracks = await create_playlist_from_song(data_id, target_count=track_count)
            track = sp.track(data_id)
            playlist_title = f"Playlist inspired by {track['name']}"
        elif data_type == 'artist':
            artist = sp.artist(data_id)
            tracks = await create_playlist_from_artist(artist['name'], target_count=track_count)
            playlist_title = f"Playlist inspired by {artist['name']}"

        if not tracks:
            # Nothing to add, so don't leave an empty playlist on the bot's account
            reply_markup = InlineKeyboardMarkup([[InlineKeyboardButton("Back to Menu", callback_data='menu')]])
            await update.callback_query.edit_message_text(text=get_text(context, 'playlist_no_tracks'), reply_markup=reply_markup)
            return

        # Search may run out before track_count; name the playlist after what was found
        track_uris = [t['uri'] for t in tracks]
        playlist_name = f"{playlist_title} ({len(track_uris)} tracks)"
        
        playlist_link = await create_playlist(playlist_name, track_uris)
        
        with database.SessionLocal() as db:
            db_playlist = await asyncio.to_thread(create_playlist_for_database, db, user.id, playlist_link, playlist_name, f"Created by @AR_MUSICLAND_BOT", created_by=user.username, mood=mood if data_type == 'mood' else None)
        
            # Search results already carry the track details (batch GET /tracks is gone in Development Mode)
            tracks_data = []
            for track in tracks:
                try:
                    tracks_data.append({
                        'playlist_id': db_playlist.spotify_playlist_id,
                        'spotify_track_id': track['id'],
                        'name': track['name'],
                        'artist': track['artists'][0]['name'] if track['artists'] else 'Unknown Artist',
                        'album': track['album']['name'] if track['album'] else 'Unknown Album',
                        'duration_ms': track['duration_ms']
                    })
                except (KeyError, TypeError, IndexError) as e:
                    logger.warning(f"Error processing track: {str(e)}")
                    continue
        
            # Bulk insert tracks
            await asyncio.to_thread(create_playlist_tracks_bulk, db, tracks_data)
        
            # Update playlist track count
            await asyncio.to_thread(update_playlist_track_count, db, db_playlist.spotify_playlist_id, len(tracks_data))
        
        response = get_text(context, 'playlist_created').format(playlist_name, playlist_link)
        if len(track_uris) < track_count:
            response += "\n" + get_text(context, 'playlist_fewer_tracks').format(len(track_uris), track_count)

        keyboard = [
            [InlineKeyboardButton("Create Another Playlist", callback_data=f"create_playlist_{data_type}_{data_id}")],
            [InlineKeyboardButton("Explore More Music", callback_data='menu')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.callback_query.edit_message_text(text=response, reply_markup=reply_markup)
    
    except Exception as e:
        logger.error(f"Error creating playlist: {str(e)}", exc_info=True)
        response = "Oops! We encountered an issue while crafting your perfect playlist. Let's try again!"
        reply_markup = InlineKeyboardMarkup([[InlineKeyboardButton("Back to Menu", callback_data='menu')]])
        await update.callback_query.edit_message_text(text=response, reply_markup=reply_markup)