package com.symphonycr.hasscast

import android.app.Activity
import android.app.Application
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.os.Process
import android.os.StatFs
import android.provider.Settings
import android.util.Log
import androidx.core.content.edit
import coil3.ImageLoader
import coil3.SingletonImageLoader
import coil3.disk.DiskCache
import coil3.disk.directory
import coil3.network.okhttp.OkHttpNetworkFetcherFactory
import okhttp3.OkHttpClient
import java.io.File
import java.io.IOException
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

    /** Only an app on screen may open itself again. */
    @Volatile
    var visible = false

    override fun onCreate() {
        super.onCreate()
        val system = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, error ->
            // A sign has nobody in front to open it again. Repeated errors do end the app.
            val again = runCatching {
                visible && store.mayRestart(System.currentTimeMillis()) && RestartActivity.open(this)
            }.getOrDefault(false)
            if (again) {
                Log.e("HassCast", "Opening again after an error", error)
                Process.killProcess(Process.myPid())
            } else {
                system?.uncaughtException(thread, error)
            }
        }
    }

    /** What the panel shows in Monitoring. */
    fun health(): ClientMessage.Health {
        val disk = StatFs(filesDir.path)
        val heat = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            getSystemService(PowerManager::class.java)?.currentThermalStatus
        } else {
            null
        }
        return ClientMessage.Health(disk.availableBytes, disk.totalBytes, heat)
    }

    override fun newImageLoader(context: Context) = ImageLoader.Builder(context)
        .components { add(OkHttpNetworkFetcherFactory(callFactory = { http })) }
        // Room for a whole playlist, which the television repeats without the server.
        .diskCache {
            DiskCache.Builder()
                .directory(cacheDir.resolve("image_cache"))
                .maxSizePercent(0.1)
                .maximumMaxSizeBytes(1L shl 30)
                .build()
        }
        .build()
}

/** The times of the latest errors, or null when there are too many in an hour. */
fun restarts(before: List<Long>, now: Long): List<Long>? =
    before.filter { it in now - 3_600_000..now }.takeIf { it.size < 3 }?.plus(now)

/** Private preferences, excluded from backups. */
class Store(context: Context) {
    private val saved = File(context.filesDir, "playlist.json")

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

    /** Those of the last connection, for a television that starts first. */
    var rotation: Int
        get() = preferences.getInt("rotation", 0)
        set(value) = preferences.edit { putInt("rotation", value) }
    var volume: Int
        get() = preferences.getInt("volume", 100)
        set(value) = preferences.edit { putInt("volume", value) }

    /** The last playlist, to repeat it without the server. */
    var playlist: ServerMessage.Saved?
        get() = try {
            decode(saved.readText()) as? ServerMessage.Saved
        } catch (_: IOException) {
            null
        }
        set(value) {
            try {
                if (value == null) saved.delete() else saved.writeText(wire.encodeToString<ServerMessage>(value))
            } catch (_: IOException) {
                // Without space, the television waits for the server.
            }
        }

    fun mayRestart(now: Long): Boolean {
        val before = preferences.getString("restarts", null).orEmpty().split(",").mapNotNull(String::toLongOrNull)
        val times = restarts(before, now) ?: return false
        // The process ends at once, so this cannot wait.
        preferences.edit(commit = true) { putString("restarts", times.joinToString(",")) }
        return true
    }

    /** What the chosen language changes in the configuration of the television. */
    fun locale() = language?.let { Configuration().apply { setLocale(Locale.forLanguageTag(it)) } }
}

class RestartActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // The old process may still be ending.
        Process.killProcess(intent.getIntExtra("process", 0))
        startActivity(
            Intent(this, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK),
        )
        finish()
    }

    companion object {
        fun open(context: Context): Boolean {
            context.startActivity(
                Intent(context, RestartActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
                    .putExtra("process", Process.myPid()),
            )
            return true
        }
    }
}

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val store = (context.applicationContext as App).store
        if (intent.action != Intent.ACTION_BOOT_COMPLETED && intent.action != Intent.ACTION_MY_PACKAGE_REPLACED) return
        if (!store.autostart || store.credential == null) return
        // Android only lets an app open itself when the user granted this permission.
        if (!Settings.canDrawOverlays(context)) return
        context.startActivity(
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        )
    }
}
