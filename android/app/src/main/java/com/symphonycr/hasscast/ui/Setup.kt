package com.symphonycr.hasscast.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusDirection
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.tv.material3.ListItem
import androidx.tv.material3.MaterialTheme
import androidx.tv.material3.Text
import com.symphonycr.hasscast.Model
import com.symphonycr.hasscast.R
import com.symphonycr.hasscast.Readiness
import com.symphonycr.hasscast.Target
import com.symphonycr.hasscast.Ui
import com.symphonycr.hasscast.address

@Composable
fun Setup(model: Model, ui: Ui) {
    val go = model::go
    var choosing by rememberSaveable { mutableStateOf(false) }
    if (choosing) {
        Backdrop { Languages(model) { choosing = false } }
        return
    }
    var typing by rememberSaveable { mutableStateOf(false) }
    if (typing) {
        Address({ typing = false }) { go(Target.Pairing(it)) }
        return
    }
    val first = remember { FocusRequester() }
    LaunchedEffect(Unit) { first.requestFocus() }
    Backdrop {
        Row(Modifier.fillMaxHeight(), Arrangement.spacedBy(56.dp), Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Mark()
                Spacer(Modifier.height(24.dp))
                Text(stringResource(R.string.setup_title), style = MaterialTheme.typography.displaySmall)
                Spacer(Modifier.height(12.dp))
                Muted(stringResource(R.string.setup_body))
                Spacer(Modifier.height(20.dp))
                Text(
                    stringResource(R.string.unaffiliated),
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            Column(Modifier.weight(1f), Arrangement.spacedBy(14.dp)) {
                if (ui.servers.isEmpty()) {
                    Muted(stringResource(if (ui.searched) R.string.not_found else R.string.searching))
                } else {
                    LazyColumn(Modifier.weight(1f, false), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        items(ui.servers, { it.base }) { server ->
                            val note = when (server.readiness) {
                                Readiness.Ready -> server.base.removePrefix("http://")
                                Readiness.Outdated -> stringResource(R.string.server_outdated)
                                Readiness.Missing -> stringResource(R.string.server_missing)
                            }
                            ListItem(
                                selected = false,
                                onClick = { go(Target.Pairing(server.base)) },
                                headlineContent = { Text(server.name) },
                                supportingContent = { Text(note) },
                            )
                        }
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Action(
                        stringResource(R.string.enter_address),
                        { typing = true },
                        Modifier.focusRequester(first),
                    )
                    Action(stringResource(R.string.try_demo), { go(Target.Demo) }, icon = R.drawable.play)
                }
                Action(stringResource(R.string.language), { choosing = true })
            }
        }
    }
}

@Composable
private fun Address(back: () -> Unit, connect: (String) -> Unit) {
    BackHandler(onBack = back)
    var text by rememberSaveable { mutableStateOf("") }
    var wrong by rememberSaveable { mutableStateOf(false) }
    var focused by remember { mutableStateOf(false) }
    val field = remember { FocusRequester() }
    val focus = LocalFocusManager.current
    LaunchedEffect(Unit) { field.requestFocus() }
    val submit = {
        val base = address(text)
        wrong = base == null
        if (base != null) connect(base)
    }
    Backdrop {
        Column(Modifier.widthIn(max = 620.dp), Arrangement.spacedBy(16.dp)) {
            val title = stringResource(R.string.address_title)
            Text(title, style = MaterialTheme.typography.displaySmall)
            Muted(stringResource(R.string.address_body))
            BasicTextField(
                text,
                {
                    text = it.take(80)
                    wrong = false
                },
                Modifier
                    .fillMaxWidth()
                    .semantics { contentDescription = title }
                    .focusRequester(field)
                    .onFocusChanged { focused = it.isFocused }
                    // A text field keeps the arrows for itself. Let the remote leave it.
                    .onPreviewKeyEvent {
                        val down = it.key == Key.DirectionDown
                        if (down && it.type == KeyEventType.KeyDown) focus.moveFocus(FocusDirection.Down)
                        down
                    },
                singleLine = true,
                textStyle = MaterialTheme.typography.titleLarge.copy(MaterialTheme.colorScheme.onSurface),
                cursorBrush = SolidColor(MaterialTheme.colorScheme.primary),
                keyboardOptions = KeyboardOptions(
                    autoCorrectEnabled = false,
                    keyboardType = KeyboardType.Uri,
                    imeAction = ImeAction.Go,
                ),
                keyboardActions = KeyboardActions(onGo = { submit() }),
                decorationBox = { inner ->
                    val colors = MaterialTheme.colorScheme
                    Box(
                        Modifier
                            .background(colors.surfaceVariant, RoundedCornerShape(12.dp))
                            .border(
                                2.dp,
                                if (focused) colors.primary else colors.border,
                                RoundedCornerShape(12.dp),
                            )
                            .padding(18.dp),
                    ) {
                        if (text.isEmpty()) Muted(stringResource(R.string.address_hint))
                        inner()
                    }
                },
            )
            if (wrong) Text(stringResource(R.string.address_invalid), color = MaterialTheme.colorScheme.error)
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Action(stringResource(R.string.connect), submit)
                Action(stringResource(R.string.back), back)
            }
        }
    }
}

@Composable
fun Code(ui: Ui, base: String, cancel: () -> Unit) {
    BackHandler(onBack = cancel)
    val button = remember { FocusRequester() }
    LaunchedEffect(Unit) { button.requestFocus() }
    Backdrop {
        Column(Modifier.align(Alignment.CenterStart).widthIn(max = 720.dp), Arrangement.spacedBy(18.dp)) {
            Text(stringResource(R.string.code_title), style = MaterialTheme.typography.displaySmall)
            val code = ui.code
            if (code != null) {
                Text(
                    "${code.take(3)} ${code.drop(3)}",
                    fontFamily = FontFamily.Monospace,
                    fontSize = 76.sp,
                    lineHeight = 84.sp,
                    fontWeight = FontWeight.Bold,
                    color = MaterialTheme.colorScheme.primary,
                )
                Muted(stringResource(R.string.code_body))
            } else if (ui.trouble == null) {
                Muted(stringResource(R.string.code_loading))
            }
            ui.trouble?.let { Muted(stringResource(it, base.removePrefix("http://"))) }
            Action(stringResource(R.string.cancel), cancel, Modifier.focusRequester(button))
        }
    }
}

@Composable
fun Muted(text: String, modifier: Modifier = Modifier) = Text(
    text,
    modifier,
    color = MaterialTheme.colorScheme.onSurfaceVariant,
    style = MaterialTheme.typography.bodyLarge,
)
