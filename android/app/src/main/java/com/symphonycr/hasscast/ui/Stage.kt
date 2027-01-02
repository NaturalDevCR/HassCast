package com.symphonycr.hasscast.ui

import android.content.Context
import android.graphics.Bitmap
import android.os.SystemClock
import androidx.annotation.OptIn
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.lifecycle.compose.LifecycleStartEffect
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.DefaultLivePlaybackSpeedControl
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.compose.PlayerSurface
import androidx.media3.ui.compose.SURFACE_TYPE_SURFACE_VIEW
import androidx.media3.ui.compose.SURFACE_TYPE_TEXTURE_VIEW
import coil3.SingletonImageLoader
import coil3.network.NetworkHeaders
import coil3.network.httpHeaders
import coil3.request.CachePolicy
import coil3.request.ImageRequest
import coil3.request.SuccessResult
import coil3.size.Precision
import coil3.toBitmap
import com.symphonycr.hasscast.Picture
import com.symphonycr.hasscast.Stage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.abs

/**
 * Draws the picture over the previous one, so the screen never goes black.
 * The picture of a video is its first frame, which disappears when the video moves below.
 */
@OptIn(UnstableApi::class)
@Composable
fun Slides(
    slide: Stage.Slide,
    base: String,
    session: String,
    paused: Boolean,
    rotation: Int,
    volume: Int,
    onDrawn: (String, Boolean) -> Unit,
    onTrouble: (String, Boolean) -> Unit,
) {
    val context = LocalContext.current
    val window = LocalWindowInfo.current.containerSize
    val loader = remember { SingletonImageLoader.get(context) }
    var below by remember { mutableStateOf<ImageBitmap?>(null) }
    var above by remember { mutableStateOf<ImageBitmap?>(null) }
    val fade = remember { Animatable(1f) }
    val address by rememberUpdatedState(base to session)
    val report by rememberUpdatedState(onDrawn)
    val complain by rememberUpdatedState(onTrouble)
    var reel by remember { mutableStateOf<Reel?>(null) }
    var rolling by remember { mutableStateOf(false) }
    // The same picture with all its detail, for panels that are larger than the interface.
    var fine by remember { mutableStateOf<Pair<String, Bitmap>?>(null) }
    // The content whose detail is on screen. The one of an earlier slide does not count.
    var detailed by remember { mutableStateOf<String?>(null) }
    val sharp = fine != null && detailed == slide.content
    val panel = remember { panel(context) }

    DisposableEffect(Unit) {
        onDispose { reel?.release() }
    }
    LifecycleStartEffect(paused, reel) {
        reel?.paused = paused
        onStopOrDispose { reel?.paused = true }
    }
    LaunchedEffect(volume, reel) { reel?.volume = volume / 100f }

    fun request(picture: Picture, width: Int = window.width, height: Int = window.height) =
        request(context, picture, address.first, address.second)
            .run { if (rotation == 0) size(width, height) else size(height, width) }

    /** Null when the interface already shows every detail. */
    suspend fun detail(picture: Picture, shown: ImageBitmap): Bitmap? {
        if (panel == null || "/uhd?" !in picture.path || panel.width <= window.width) return null
        val request = request(picture, panel.width, panel.height).memoryCachePolicy(CachePolicy.DISABLED).build()
        val bitmap = (loader.execute(request) as? SuccessResult)?.image?.toBitmap()
        return bitmap?.takeIf { it.width > shown.width }
    }

    LaunchedEffect(slide.content) {
        val video = slide.image.video
        // An empty picture is black.
        var bitmap = if (slide.image.path.isEmpty()) ImageBitmap(1, 1) else null
        for (attempt in 0..2) {
            if (bitmap != null) break
            if (attempt > 0) delay(1000)
            val result = loader.execute(request(slide.image).build())
            bitmap = (result as? SuccessResult)?.image?.toBitmap()?.asImageBitmap()
        }
        if (video != null && bitmap == null) bitmap = ImageBitmap(1, 1)
        if (bitmap == null) {
            report(slide.content, false)
            return@LaunchedEffect
        }
        reel?.freeze()
        // The last frame of a video stays below by itself.
        val covering = rolling && reel?.visible == true
        below = above.takeIf { !covering }
        fade.snapTo(if (above == null) 1f else 0f)
        above = bitmap
        rolling = false
        report(slide.content, true)
        slide.next?.takeIf { it.path.isNotEmpty() }?.let { loader.enqueue(request(it).build()) }
        fade.animateTo(1f, tween(if (slide.transition.type == "cut") 0 else slide.transition.duration))
        below = null
        fine = null
        reel?.clear()
        val coming = slide.next?.video
        if (video == null) launch { fine = detail(slide.image, bitmap)?.let { slide.content to it } }
        if (video == null && coming == null) return@LaunchedEffect
        val current = reel ?: Reel(
            context,
            withContext(Dispatchers.IO) { Reel.cache(context) },
        ) { address }.also { reel = it }
        if (video == null) {
            coming?.let { current.warm(it) }
            return@LaunchedEffect
        }
        rolling = true
        launch {
            snapshotFlow { current.visible }.first { it }
            coming?.let { current.warm(it) }
        }
        current.play(video) { complain(slide.content, it) }
    }
    Box(Modifier.fillMaxSize().background(Color.Black)) {
        fine?.let { (content, bitmap) ->
            if (panel != null) Detail(bitmap, panel, rotation) { detailed = content }
        }
    }
    Box(Modifier.fillMaxSize().turned(rotation).then(if (fine == null) Modifier.background(Color.Black) else Modifier), Alignment.Center) {
        val type = slide.transition.type
        // A turned video belongs to the interface, so the next one would cover the detailed picture.
        reel?.Surface(rotation != 0, if (sharp && rotation != 0) Modifier.alpha(0f) else Modifier)
        below?.let { old ->
            Layer(old, Modifier.graphicsLayer { if (type == "slide") translationX = -fade.value * size.width })
        }
        if (!sharp && (!rolling || reel?.visible != true)) above?.let { Layer(it, Modifier.enter(type) { fade.value }) }
    }
}

@Composable
private fun Layer(bitmap: ImageBitmap, modifier: Modifier) = Image(
    bitmap,
    null,
    modifier.fillMaxSize().background(Color.Black),
    contentScale = ContentScale.Fit,
)

/** Reads the progress while drawing, which keeps slow televisions smooth. */
private fun Modifier.enter(type: String, progress: () -> Float) = when (type) {
    "slide" -> graphicsLayer { translationX = (1 - progress()) * size.width }
    "wipe" -> drawWithContent { clipRect(right = size.width * progress()) { this@drawWithContent.drawContent() } }
    "zoom" -> graphicsLayer {
        alpha = progress()
        scaleX = 1.15f - 0.15f * progress()
        scaleY = scaleX
    }

    else -> graphicsLayer { alpha = progress() }
}

/** The revision is part of the path, so a cached picture is always the right one. */
internal fun request(context: Context, picture: Picture, base: String, session: String): ImageRequest.Builder {
    val local = picture.path.startsWith("file:")
    val builder = ImageRequest.Builder(context)
        .data(if (local) picture.path else base + picture.path)
        .memoryCacheKey(picture.path)
        .diskCacheKey(picture.path)
        .precision(Precision.INEXACT)
    if (!local) {
        builder.httpHeaders(NetworkHeaders.Builder().set("X-HassCast-Session", session).build())
    }
    return builder
}

@OptIn(UnstableApi::class)
@Composable
fun Countdown(
    stage: Stage.Live,
    base: String,
    clock: Long?,
    frozen: Boolean,
    rotation: Int,
    onDrawn: (String, Boolean) -> Unit,
) {
    val context = LocalContext.current
    val report by rememberUpdatedState(onDrawn)
    val player = remember {
        ExoPlayer.Builder(context)
            // A short stall must not delay the clock for the rest of the countdown.
            .setLivePlaybackSpeedControl(
                DefaultLivePlaybackSpeedControl.Builder().setTargetLiveOffsetIncrementOnRebufferMs(0).build(),
            )
            .build()
    }
    var failures by remember(stage.content) { mutableIntStateOf(0) }
    val present by rememberUpdatedState(clock)

    // How far the clock of this device is ahead of the server.
    fun measure() = present?.let { System.currentTimeMillis() - SystemClock.elapsedRealtime() - it } ?: 0
    var shift by remember(stage.content) { mutableLongStateOf(measure()) }

    DisposableEffect(player) {
        onDispose { player.release() }
    }
    DisposableEffect(stage.content, shift) {
        val listener = object : Player.Listener {
            override fun onRenderedFirstFrame() {
                failures = 0
                report(stage.content, true)
            }

            override fun onPlayerError(error: PlaybackException) {
                failures++
            }
        }
        player.addListener(listener)
        player.setMediaItem(
            MediaItem.Builder()
                .setUri("$base${stage.path}?shift=${shift / 1000.0}")
                .setMimeType(MimeTypes.APPLICATION_M3U8)
                // Every segment carries its instant. Show each one exactly then.
                .setLiveConfiguration(
                    MediaItem.LiveConfiguration.Builder()
                        .setTargetOffsetMs(0)
                        .setMinPlaybackSpeed(0.95f)
                        .setMaxPlaybackSpeed(1.05f)
                        .build(),
                )
                .build(),
        )
        player.prepare()
        onDispose { player.removeListener(listener) }
    }
    LaunchedEffect(failures) {
        if (failures == 0) return@LaunchedEffect
        // The server sends a new address when this one is no longer valid.
        if (failures > 3) report(stage.content, false)
        delay(1500)
        player.seekToDefaultPosition()
        player.prepare()
    }
    LaunchedEffect(stage.content) {
        while (true) {
            delay(5000)
            // A television may correct its clock some time after it starts.
            if (abs(measure() - shift) > 500) shift = measure()
            // Small differences disappear by playing slightly faster.
            val late = player.currentLiveOffset
            if (player.isPlaying && late != C.TIME_UNSET && abs(late) > 2500) player.seekToDefaultPosition()
        }
    }
    LifecycleStartEffect(frozen) {
        // A shared clock cannot wait. Return to the present after a pause.
        if (!frozen && player.playbackState != Player.STATE_IDLE && player.currentPosition != C.TIME_UNSET) {
            player.seekToDefaultPosition()
        }
        player.playWhenReady = !frozen
        onStopOrDispose { player.playWhenReady = false }
    }
    Box(Modifier.fillMaxSize().turned(rotation).background(Color.Black), Alignment.Center) {
        PlayerSurface(
            player,
            Modifier.aspectRatio(16f / 9f),
            if (rotation == 0) SURFACE_TYPE_SURFACE_VIEW else SURFACE_TYPE_TEXTURE_VIEW,
        )
    }
}
