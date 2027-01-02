package com.symphonycr.hasscast

import android.content.Context
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.symphonycr.hasscast.ui.HassCast
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    private val model: Model by viewModels()

    override fun attachBaseContext(base: Context) {
        super.attachBaseContext(base)
        (base.applicationContext as App).store.locale()?.let(::applyOverrideConfiguration)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        WindowInsetsControllerCompat(window, window.decorView).run {
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            hide(WindowInsetsCompat.Type.systemBars())
        }
        lifecycleScope.launch { repeatOnLifecycle(Lifecycle.State.STARTED) { model.run() } }
        setContent { HassCast(model) }
    }

    override fun onStart() {
        super.onStart()
        (application as App).visible = true
    }

    override fun onStop() {
        (application as App).visible = false
        super.onStop()
    }
}
