package com.symphonycr.hasscast.ui

import android.os.SystemClock
import androidx.compose.foundation.MarqueeSpacing
import androidx.compose.foundation.background
import androidx.compose.foundation.basicMarquee
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.dp
import androidx.tv.material3.MaterialTheme
import androidx.tv.material3.Text
import com.symphonycr.hasscast.Overlay
import kotlinx.coroutines.delay
import java.time.DateTimeException
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle

/** Turns everything inside, for screens that hang upright. */
fun Modifier.turned(degrees: Int) = if (degrees == 0) {
    this
} else {
    layout { measurable, space ->
        val placeable = measurable.measure(
            Constraints(space.minHeight, space.maxHeight, space.minWidth, space.maxWidth),
        )
        layout(placeable.height, placeable.width) {
            val offset = (placeable.height - placeable.width) / 2
            placeable.placeWithLayer(offset, -offset) { rotationZ = degrees.toFloat() }
        }
    }
}

private val Shade = Color(0xD9071624)

/** Text that an automation puts over the presentation. */
@Composable
fun BoxScope.Caption(overlay: Overlay, clock: Long?) {
    val edge = if (overlay.position == "top") Alignment.TopCenter else Alignment.BottomCenter
    val large = MaterialTheme.typography.headlineMedium
    if (overlay.style == "ticker") {
        // Short texts repeat, so the line always moves.
        val line = remember(overlay.text) { List(200 / (overlay.text.length + 7) + 1) { overlay.text }.joinToString("   •   ") }
        Text(
            line,
            Modifier
                .align(edge)
                .fillMaxWidth()
                .background(Shade)
                .padding(vertical = 14.dp)
                .basicMarquee(Int.MAX_VALUE, repeatDelayMillis = 0, initialDelayMillis = 0, spacing = MarqueeSpacing(48.dp), velocity = 60.dp),
            color = Color.White,
            maxLines = 1,
            style = large,
        )
        return
    }
    Column(
        Modifier
            .align(edge)
            .padding(Safe)
            .clip(RoundedCornerShape(20.dp))
            .background(Shade)
            .padding(horizontal = 28.dp, vertical = 14.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        if (overlay.style == "clock") {
            Text(time(overlay.zone, clock), color = Color.White, style = MaterialTheme.typography.displayMedium)
        }
        if (overlay.text.isNotEmpty()) {
            Text(
                overlay.text,
                color = Color.White,
                textAlign = TextAlign.Center,
                maxLines = 6,
                overflow = TextOverflow.Ellipsis,
                style = large,
            )
        }
    }
}

/** The time of the server, because the clock of a television may be wrong. */
@Composable
private fun time(zone: String?, clock: Long?): String {
    val locale = LocalConfiguration.current.locales[0]
    val format = remember(locale, zone) {
        val place = try {
            ZoneId.of(zone.orEmpty())
        } catch (_: DateTimeException) {
            ZoneId.systemDefault()
        }
        DateTimeFormatter.ofLocalizedTime(FormatStyle.SHORT).withLocale(locale).withZone(place)
    }

    fun now() = clock?.let { SystemClock.elapsedRealtime() + it } ?: System.currentTimeMillis()
    val time by produceState(now(), clock) {
        while (true) {
            value = now()
            delay(1000 - value % 1000)
        }
    }
    return format.format(Instant.ofEpochMilli(time))
}

/** The name in large letters, to find this television among others. */
@Composable
fun Identity(name: String) = Box(Modifier.fillMaxSize().background(Night).padding(Safe), Alignment.Center) {
    Text(
        name,
        color = MaterialTheme.colorScheme.primary,
        textAlign = TextAlign.Center,
        maxLines = 3,
        overflow = TextOverflow.Ellipsis,
        style = MaterialTheme.typography.displayLarge.run { copy(fontSize = fontSize * 1.6f, lineHeight = lineHeight * 1.6f) },
    )
}
