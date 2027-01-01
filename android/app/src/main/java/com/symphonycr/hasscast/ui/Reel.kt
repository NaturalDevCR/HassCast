package com.symphonycr.hasscast.ui

import android.content.Context
import android.os.StatFs
import androidx.annotation.OptIn
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.core.net.toUri
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.VideoSize
import androidx.media3.common.util.UnstableApi
import androidx.media3.database.StandaloneDatabaseProvider
import androidx.media3.datasource.DataSpec
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.datasource.ResolvingDataSource
import androidx.media3.datasource.cache.Cache
import androidx.media3.datasource.cache.CacheDataSource
import androidx.media3.datasource.cache.CacheWriter
import androidx.media3.datasource.cache.LeastRecentlyUsedCacheEvictor
import androidx.media3.datasource.cache.SimpleCache
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.ui.compose.PlayerSurface
import com.symphonycr.hasscast.Video
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.runInterruptible
import java.io.File
import java.io.IOException

/** Plays one video at a time, under the pictures. Televisions often have a single 4K decoder. */
@OptIn(UnstableApi::class)
class Reel(context: Context, cache: Cache, address: () -> Pair<String, String>) {
    private val player = ExoPlayer.Builder(context).build()

    /** Files from HassCast. The address and the key are read late, because both may change. */
    private val house = CacheDataSource.Factory()
        .setCache(cache)
        .setUpstreamDataSourceFactory(
            ResolvingDataSource.Factory(DefaultHttpDataSource.Factory()) { spec ->
                val (base, session) = address()
                spec.buildUpon()
                    .setUri("$base${spec.uri.encodedPath}?${spec.uri.encodedQuery.orEmpty()}".toUri())
                    .setHttpRequestHeaders(mapOf("X-HassCast-Session" to session))
                    .build()
            },
        )
        .setFlags(CacheDataSource.FLAG_IGNORE_CACHE_ON_ERROR)
    private val files = DefaultMediaSourceFactory(house)

    /** Streams from other places never receive the key of this television. */
    private val streams = DefaultMediaSourceFactory(
        DefaultHttpDataSource.Factory().setAllowCrossProtocolRedirects(true),
    )

    /** Whether the current video has a frame on screen. */
    var visible by mutableStateOf(false)
        private set
    private var ratio by mutableFloatStateOf(16f / 9)
    private var failure = CompletableDeferred<PlaybackException>()
    private var onFrame = {}
    private var moving = false

    var paused = true
        set(value) {
            field = value
            player.playWhenReady = moving && !value
        }

    init {
        player.addListener(object : Player.Listener {
            override fun onRenderedFirstFrame() {
                if (!moving) return
                visible = true
                onFrame()
            }

            override fun onVideoSizeChanged(videoSize: VideoSize) {
                if (videoSize.height > 0) {
                    ratio = videoSize.width * videoSize.pixelWidthHeightRatio / videoSize.height
                }
            }

            override fun onPlayerError(error: PlaybackException) {
                failure.complete(error)
            }
        })
    }

    private fun item(path: String, mime: String? = null) = MediaItem.Builder()
        .setUri(if (path.startsWith("/")) "hasscast:$path" else path)
        .setCustomCacheKey(path.takeIf { it.startsWith("/") })
        .setMimeType(mime)
        .build()

    /** Runs until cancelled. Reports whether the video has trouble. */
    suspend fun play(video: Video, trouble: (Boolean) -> Unit) {
        var source = 0
        var failures = 0
        var position = if (video.live) C.TIME_UNSET else (video.position * 1000).toLong()
        moving = true
        player.setAudioAttributes(
            AudioAttributes.Builder().setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).setUsage(C.USAGE_MEDIA).build(),
            video.sound,
        )
        player.trackSelectionParameters = player.trackSelectionParameters.buildUpon()
            .setTrackTypeDisabled(C.TRACK_TYPE_AUDIO, !video.sound)
            .build()
        player.repeatMode = if (video.loop && !video.live) Player.REPEAT_MODE_ONE else Player.REPEAT_MODE_OFF
        onFrame = {
            failures = 0
            trouble(false)
        }
        while (source < video.sources.size) {
            val path = video.sources[source]
            failure = CompletableDeferred()
            val media = item(path, video.mime)
            player.setMediaSource((if (path.startsWith("/")) files else streams).createMediaSource(media), position)
            player.prepare()
            player.playWhenReady = !paused
            val error = failure.await()
            if (visible && !video.live) position = player.currentPosition
            if (error.errorCode in PlaybackException.ERROR_CODE_IO_UNSPECIFIED until 3000 || video.live) {
                // The network may come back. Keep the last frame meanwhile.
                failures++
                if (failures > 3) trouble(true)
                delay(1500L * failures.coerceAtMost(6))
            } else {
                source++
            }
        }
        trouble(true)
    }

    /** Holds the last frame, in silence, while another element covers it. */
    fun freeze() {
        moving = false
        player.playWhenReady = false
    }

    /** Frees the decoder once nothing of the video is on screen. */
    fun clear() {
        freeze()
        visible = false
        player.stop()
        player.clearMediaItems()
    }

    /** Stores the beginning of the next video, so it starts at once. */
    suspend fun warm(video: Video) {
        val path = video.sources.firstOrNull()?.takeIf { it.startsWith("/") } ?: return
        val spec = DataSpec.Builder().setUri("hasscast:$path").setKey(path).setLength(HEAD).build()
        try {
            runInterruptible(Dispatchers.IO) {
                CacheWriter(house.createDataSourceForDownloading(), spec, null, null).cache()
            }
        } catch (_: IOException) {
            // It loads later, when its turn comes.
        }
    }

    fun release() = player.release()

    @Composable
    fun Surface() = PlayerSurface(player, Modifier.aspectRatio(ratio))

    companion object {
        private const val HEAD = 16L * 1024 * 1024
        private var shared: Cache? = null

        /** Repeated videos play from the television. Android may delete them when it needs space. */
        @Synchronized
        fun cache(context: Context): Cache = shared ?: run {
            val folder = File(context.cacheDir, "videos")
            val used = folder.walk().sumOf { if (it.isFile) it.length() else 0 }
            val limit = minOf(4L shl 30, (StatFs(context.cacheDir.path).availableBytes + used) / 4)
            SimpleCache(
                folder,
                LeastRecentlyUsedCacheEvictor(limit),
                StandaloneDatabaseProvider(context.applicationContext),
            )
        }.also { shared = it }
    }
}
