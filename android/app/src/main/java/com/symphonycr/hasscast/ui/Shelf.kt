package com.symphonycr.hasscast.ui

import android.content.Context
import coil3.SingletonImageLoader
import coil3.request.CachePolicy
import com.symphonycr.hasscast.Element
import com.symphonycr.hasscast.Picture
import com.symphonycr.hasscast.ServerMessage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import kotlin.time.Duration.Companion.milliseconds
import kotlin.time.Duration.Companion.minutes

/** The files of the last playlist, in the caches that playback already uses. */
class Shelf(private val context: Context) {
    private val loader get() = SingletonImageLoader.get(context)

    private fun has(picture: Picture) = loader.diskCache?.openSnapshot(picture.path)?.use { true } ?: false

    /** The part of the playlist that plays without the server. Null when there is none. */
    fun ready(playlist: ServerMessage.Saved): ServerMessage.Saved? {
        val items = playlist.items.mapNotNull { item ->
            val video = item.image.video
            val sources = video?.sources.orEmpty().filter { Reel.stored(context, it) == 1f }
            when {
                !has(item.image) -> null
                video == null -> item
                sources.isEmpty() -> null
                else -> Element(item.image.copy(video = video.copy(sources = sources, position = 0.0)), item.seconds)
            }
        }
        return playlist.copy(items = items).takeIf { items.isNotEmpty() }
    }

    /** Deletes every copy. A television that leaves the house keeps nothing. */
    suspend fun empty() = withContext(Dispatchers.IO) {
        loader.memoryCache?.clear()
        loader.diskCache?.clear()
        Reel.forget(context)
    }

    /** Loads what is missing, slowly, because the presentation comes first. */
    suspend fun fill(playlist: ServerMessage.Saved, address: () -> Pair<String, String>) = withContext(Dispatchers.IO) {
        for (picture in playlist.items.map { it.image }.distinctBy { it.path }) {
            if (picture.path.isEmpty() || has(picture)) continue
            delay(500.milliseconds)
            val (base, session) = address()
            // Only the file matters here, so the smallest picture is enough.
            loader.execute(
                request(context, picture, base, session).size(64).memoryCachePolicy(CachePolicy.DISABLED).build(),
            )
        }
        val videos = playlist.items.mapNotNull { it.image.video?.sources }.flatten().distinct()
        while (true) {
            delay(1.minutes)
            // A video that already played is almost complete. The others are not worth the traffic.
            for (path in videos) if (Reel.stored(context, path) in 0.5f..<1f) Reel.complete(context, path, address)
        }
    }
}
