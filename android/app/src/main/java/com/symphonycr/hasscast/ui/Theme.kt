package com.symphonycr.hasscast.ui

import androidx.annotation.DrawableRes
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.tv.material3.Button
import androidx.tv.material3.Icon
import androidx.tv.material3.LocalContentColor
import androidx.tv.material3.MaterialTheme
import androidx.tv.material3.Text
import androidx.tv.material3.darkColorScheme
import com.symphonycr.hasscast.R

val Night = Color(0xFF071624)
private val Deep = Color(0xFF0B3452)

/** Keeps text away from the edges that some televisions cut off. */
val Safe = PaddingValues(horizontal = 58.dp, vertical = 36.dp)

@Composable
fun Theme(content: @Composable () -> Unit) = MaterialTheme(
    colorScheme = darkColorScheme(
        primary = Color(0xFF70C6FF),
        onPrimary = Color(0xFF00304D),
        surface = Night,
        onSurface = Color(0xFFEBF4FF),
        surfaceVariant = Color(0xFF17324A),
        onSurfaceVariant = Color(0xFFB4C8DB),
        background = Night,
        onBackground = Color(0xFFEBF4FF),
        border = Color(0xFF3D5C78),
        inverseSurface = Color(0xFFEBF4FF),
        inverseOnSurface = Night,
    ),
    content = { CompositionLocalProvider(LocalContentColor provides Color(0xFFEBF4FF), content) },
)

@Composable
fun Backdrop(content: @Composable BoxScope.() -> Unit) = Box(
    Modifier
        .fillMaxSize()
        .background(Brush.linearGradient(listOf(Deep, Night, Night)))
        .padding(Safe),
    content = content,
)

@Composable
fun Mark(modifier: Modifier = Modifier) = Box(
    modifier
        .size(76.dp)
        .clip(RoundedCornerShape(20.dp))
        .background(Color(0xFF0B5E96)),
    Alignment.Center,
) {
    Image(painterResource(R.drawable.mark), null, Modifier.size(114.dp))
}

@Composable
fun Action(
    label: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    @DrawableRes icon: Int? = null,
) = Button(onClick, modifier) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        if (icon != null) {
            Icon(painterResource(icon), null, Modifier.size(18.dp))
            Spacer(Modifier.width(8.dp))
        }
        Text(label, maxLines = 1)
    }
}

@Composable
fun Pill(text: String, modifier: Modifier = Modifier) = Text(
    text,
    modifier
        .clip(RoundedCornerShape(50))
        .background(Color(0xD9071624))
        .padding(horizontal = 20.dp, vertical = 10.dp),
    color = Color.White,
    style = MaterialTheme.typography.bodyLarge,
)
