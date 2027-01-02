package com.symphonycr.hasscast.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.symphonycr.hasscast.Model
import com.symphonycr.hasscast.Notice
import com.symphonycr.hasscast.Target
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.collectLatest

@Composable
fun HassCast(model: Model) = Theme {
    val ui by model.ui.collectAsStateWithLifecycle()
    var notice by remember { mutableStateOf<Notice?>(null) }
    LaunchedEffect(model) {
        model.notices.collectLatest {
            notice = it
            delay(4000)
            notice = null
        }
    }
    Box(Modifier.fillMaxSize().background(Night)) {
        when (val target = ui.target) {
            Target.Setup -> Setup(model, ui)
            is Target.Pairing -> Code(ui, target.base) { model.go(Target.Setup) }
            else -> Player(model, ui)
        }
        notice?.let { Pill(it.text ?: stringResource(it.id), Modifier.align(Alignment.TopCenter).padding(Safe)) }
    }
}
