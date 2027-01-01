package com.symphonycr.hasscast

import android.app.Application
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.provider.Settings
import androidx.core.content.edit
import coil3.ImageLoader
import coil3.SingletonImageLoader
import coil3.network.okhttp.OkHttpNetworkFetcherFactory
import okhttp3.OkHttpClient
import java.util.Locale
import java.util.concurrent.TimeUnit

class App : Application(), SingletonImageLoader.Factory {
    /** Shared by the connection and the pictures. The ping notices a lost network. */
    val http by lazy {
        OkHttpClient.Builder()
            .connectTimeout(5, TimeUnit.SECONDS)
            .pingInterval(10, TimeUnit.SECONDS)
            .followRedirects(false)
            .build()
    }

    val store by lazy { Store(this) }

    val decoders by lazy { decoders(this) }

    override fun newImageLoader(context: Context) = ImageLoader.Builder(context)
        .components { add(OkHttpNetworkFetcherFactory(callFactory = { http })) }
        .build()
}

/** Private preferences, excluded from backups. */
class Store(context: Context) {
    private val preferences = context.getSharedPreferences("hasscast", Context.MODE_PRIVATE)

    var credential: Credential?
        get() = preferences.getString("credential", null)?.let {
            runCatching { wire.decodeFromString<Credential>(it) }.getOrNull()
        }
        set(value) = preferences.edit { putString("credential", value?.let { wire.encodeToString(it) }) }

    var autostart: Boolean
        get() = preferences.getBoolean("autostart", false)
        set(value) = preferences.edit { putBoolean("autostart", value) }

    /** Tag of the chosen language, or null to follow the television. */
    var language: String?
        get() = preferences.getString("language", null)
        set(value) = preferences.edit { putString("language", value) }

    /** What the chosen language changes in the configuration of the television. */
    fun locale() = language?.let { Configuration().apply { setLocale(Locale.forLanguageTag(it)) } }
}

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val store = (context.applicationContext as App).store
        if (intent.action != Intent.ACTION_BOOT_COMPLETED || !store.autostart || store.credential == null) return
        // Android only lets an app open itself when the user granted this permission.
        if (!Settings.canDrawOverlays(context)) return
        context.startActivity(
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        )
    }
}
