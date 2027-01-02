package com.symphonycr.hasscast.ui

import android.app.ActivityManager
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import android.hardware.display.DisplayManager
import android.util.Size
import android.view.Display
import android.view.SurfaceHolder
import android.view.SurfaceView
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.coroutines.withTimeoutOrNull
import kotlin.time.Duration.Companion.seconds

/** The real pixels of the screen. Many 4K televisions draw their interface in Full HD. */
fun panel(context: Context): Size? {
    val memory = context.getSystemService(ActivityManager::class.java)
    val mode = context.getSystemService(DisplayManager::class.java)?.getDisplay(Display.DEFAULT_DISPLAY)?.mode
    return mode?.takeIf { memory?.isLowRamDevice == false }?.run { Size(physicalWidth, physicalHeight) }
}

/** Draws a picture on a surface of its own, as videos do, with the real pixels of the screen. */
@Composable
fun Detail(bitmap: Bitmap, size: Size, rotation: Int, onDrawn: () -> Unit) = key(bitmap, rotation) {
    val done by rememberUpdatedState(onDrawn)
    var drawn by remember { mutableStateOf(false) }
    val view = LocalView.current

    // A surface only appears while the window draws, and a picture that does not move draws nothing.
    suspend fun frame() {
        view.invalidate()
        withFrameNanos { }
    }
    LaunchedEffect(Unit) {
        withTimeoutOrNull(5.seconds) { while (!drawn) frame() } ?: return@LaunchedEffect
        repeat(4) { frame() }
        done()
    }
    AndroidView(
        { context ->
            SurfaceView(context).apply {
                // Above the surface of the videos, below the interface.
                setZOrderMediaOverlay(true)
                holder.setFixedSize(size.width, size.height)
                holder.addCallback(
                    object : SurfaceHolder.Callback {
                        override fun surfaceCreated(holder: SurfaceHolder) = Unit
                        override fun surfaceDestroyed(holder: SurfaceHolder) = Unit
                        override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) {
                            if (draw(holder, bitmap, width, height, rotation)) drawn = true
                        }
                    },
                )
            }
        },
        Modifier.fillMaxSize(),
    )
}

private fun draw(holder: SurfaceHolder, bitmap: Bitmap, width: Int, height: Int, rotation: Int): Boolean {
    val canvas = try {
        holder.lockHardwareCanvas()
    } catch (_: IllegalStateException) {
        // The surface is already gone. The picture of the interface stays.
        null
    } ?: return false
    val (across, down) = if (rotation == 0) bitmap.width to bitmap.height else bitmap.height to bitmap.width
    val scale = minOf(width.toFloat() / across, height.toFloat() / down)
    canvas.drawColor(Color.BLACK)
    canvas.drawBitmap(
        bitmap,
        Matrix().apply {
            setTranslate(-bitmap.width / 2f, -bitmap.height / 2f)
            postRotate(rotation.toFloat())
            postScale(scale, scale)
            postTranslate(width / 2f, height / 2f)
        },
        Paint(Paint.FILTER_BITMAP_FLAG),
    )
    holder.unlockCanvasAndPost(canvas)
    return true
}
