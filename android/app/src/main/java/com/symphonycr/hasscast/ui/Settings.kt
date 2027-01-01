package com.symphonycr.hasscast.ui

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.provider.Settings
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.net.toUri
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.tv.material3.ListItem
import androidx.tv.material3.MaterialTheme
import androidx.tv.material3.Switch
import androidx.tv.material3.Text
import com.symphonycr.hasscast.BuildConfig
import com.symphonycr.hasscast.Model
import com.symphonycr.hasscast.R
import com.symphonycr.hasscast.Target
import com.symphonycr.hasscast.Ui

private enum class Topic { Main, Language, Privacy, Disconnect }

@Composable
fun Settings(model: Model, ui: Ui, back: () -> Unit) {
    var topic by rememberSaveable { mutableStateOf(Topic.Main) }
    Box(Modifier.fillMaxSize().background(Night)) {
        Backdrop {
            when (topic) {
                Topic.Main -> Main(model, ui, { topic = it }, back)
                Topic.Language -> Languages(model) { topic = Topic.Main }
                Topic.Privacy -> Message(R.string.privacy, R.string.privacy_body, null) { topic = Topic.Main }
                Topic.Disconnect ->
                    Message(R.string.disconnect, R.string.disconnect_body, model::disconnect) { topic = Topic.Main }
            }
        }
    }
}

@Composable
private fun Main(model: Model, ui: Ui, open: (Topic) -> Unit, back: () -> Unit) {
    val context = LocalContext.current
    val first = remember { FocusRequester() }
    LaunchedEffect(Unit) { first.requestFocus() }
    val demo = ui.target == Target.Demo
    var wanted by remember { mutableStateOf(model.autostart) }
    var granted by remember { mutableStateOf(Settings.canDrawOverlays(context)) }
    var unavailable by remember { mutableStateOf(false) }
    LifecycleResumeEffect(Unit) {
        granted = Settings.canDrawOverlays(context)
        onPauseOrDispose { }
    }
    Column(Modifier.widthIn(max = 680.dp), Arrangement.spacedBy(10.dp)) {
        Text(
            stringResource(R.string.settings),
            Modifier.padding(start = 16.dp, bottom = 12.dp),
            style = MaterialTheme.typography.displaySmall,
        )
        if (!demo) {
            ListItem(
                selected = false,
                onClick = {
                    wanted = !(wanted && granted)
                    model.autostart = wanted
                    if (wanted && !granted) unavailable = !askPermission(context)
                },
                modifier = Modifier.focusRequester(first),
                headlineContent = { Text(stringResource(R.string.autostart)) },
                supportingContent = {
                    Text(
                        stringResource(
                            when {
                                granted -> R.string.autostart_on
                                unavailable -> R.string.autostart_unavailable
                                else -> R.string.autostart_off
                            },
                        ),
                    )
                },
                trailingContent = { Switch(wanted && granted, null) },
            )
        }
        ListItem(
            selected = false,
            onClick = { open(Topic.Language) },
            modifier = if (demo) Modifier.focusRequester(first) else Modifier,
            headlineContent = { Text(stringResource(R.string.language)) },
            supportingContent = { Text(languageName(model.language)) },
        )
        ListItem(
            selected = false,
            onClick = { open(Topic.Privacy) },
            headlineContent = { Text(stringResource(R.string.privacy)) },
        )
        if (!demo) {
            ListItem(
                selected = false,
                onClick = { open(Topic.Disconnect) },
                headlineContent = { Text(stringResource(R.string.disconnect)) },
                supportingContent = { Text(ui.base.removePrefix("http://")) },
            )
        }
        ListItem(
            selected = false,
            onClick = back,
            headlineContent = { Text(stringResource(R.string.back)) },
        )
        Muted(
            "${stringResource(R.string.app_name)} ${BuildConfig.VERSION_NAME}",
            Modifier.padding(start = 16.dp, top = 8.dp),
        )
    }
}

/** Each language appears under its own name. */
private val languages = mapOf("en" to "English", "es" to "Español")

@Composable
private fun languageName(tag: String?) = languages[tag] ?: stringResource(R.string.language_system)

@Composable
fun Languages(model: Model, back: () -> Unit) {
    androidx.activity.compose.BackHandler(onBack = back)
    val activity = LocalActivity.current
    val first = remember { FocusRequester() }
    LaunchedEffect(Unit) { first.requestFocus() }
    Column(Modifier.widthIn(max = 680.dp), Arrangement.spacedBy(10.dp)) {
        Text(
            stringResource(R.string.language),
            Modifier.padding(start = 16.dp, bottom = 12.dp),
            style = MaterialTheme.typography.displaySmall,
        )
        for (tag in listOf(null) + languages.keys) {
            val current = tag == model.language
            ListItem(
                selected = current,
                onClick = {
                    if (!current) {
                        model.language = tag
                        // The texts of the new language arrive with a new activity.
                        activity?.recreate()
                    }
                    back()
                },
                modifier = if (current) Modifier.focusRequester(first) else Modifier,
                headlineContent = { Text(languageName(tag)) },
            )
        }
    }
}

/** Some televisions do not include this screen. */
private fun askPermission(context: Context): Boolean {
    val intent = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, "package:${context.packageName}".toUri())
    return try {
        context.startActivity(intent)
        true
    } catch (_: ActivityNotFoundException) {
        false
    } catch (_: SecurityException) {
        false
    }
}

@Composable
private fun Message(title: Int, body: Int, confirm: (() -> Unit)?, back: () -> Unit) {
    androidx.activity.compose.BackHandler(onBack = back)
    val first = remember { FocusRequester() }
    LaunchedEffect(Unit) { first.requestFocus() }
    Column(Modifier.widthIn(max = 760.dp), Arrangement.spacedBy(20.dp)) {
        Text(stringResource(title), style = MaterialTheme.typography.displaySmall)
        Muted(stringResource(body))
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Action(stringResource(R.string.back), back, Modifier.focusRequester(first))
            if (confirm != null) Action(stringResource(title), confirm)
        }
    }
}
