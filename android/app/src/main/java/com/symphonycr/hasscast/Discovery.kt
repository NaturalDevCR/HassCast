package com.symphonycr.hasscast

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Build
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import java.net.Inet4Address
import java.net.InetAddress
import kotlin.coroutines.resume
import kotlin.time.Duration.Companion.seconds

data class Server(val name: String, val base: String, val readiness: Readiness)

private const val SERVICE = "_home-assistant._tcp"

/** Home Assistant announces itself on the local network. HassCast lives at the same address. */
class Discovery(context: Context, private val house: House, private val port: Int = PORT) {
    private val manager = context.applicationContext.getSystemService(Context.NSD_SERVICE) as NsdManager

    fun servers(): Flow<List<Server>> = callbackFlow {
        // Each service, and whether it is still there.
        val pending = Channel<Pair<NsdServiceInfo, Boolean>>(Channel.UNLIMITED)
        val found = linkedMapOf<String, Server>()
        val listener = object : NsdManager.DiscoveryListener {
            override fun onServiceFound(info: NsdServiceInfo) {
                pending.trySend(info to true)
            }

            override fun onServiceLost(info: NsdServiceInfo) {
                pending.trySend(info to false)
            }

            override fun onDiscoveryStarted(type: String) = Unit
            override fun onDiscoveryStopped(type: String) = Unit
            override fun onStopDiscoveryFailed(type: String, code: Int) = Unit

            override fun onStartDiscoveryFailed(type: String, code: Int) {
                channel.close()
            }
        }
        manager.discoverServices(SERVICE, NsdManager.PROTOCOL_DNS_SD, listener)
        launch {
            // Older Android versions resolve one service at a time.
            for ((info, present) in pending) {
                if (!present) {
                    if (found.remove(info.serviceName) != null) send(list(found.values))
                    continue
                }
                // Android may never answer. The other services must not wait for it.
                val service = withTimeoutOrNull(5.seconds) { resolve(info) } ?: continue
                val name = service.attributes["location_name"]?.decodeToString() ?: service.serviceName
                val options = addresses(service).filterIsInstance<Inet4Address>().map {
                    val base = "http://${it.hostAddress}:$port"
                    Server(name, base, house.hello(base))
                }
                val best = options.minByOrNull { it.readiness } ?: continue
                found[info.serviceName] = best
                send(list(found.values))
            }
        }
        awaitClose {
            try {
                manager.stopServiceDiscovery(listener)
            } catch (_: IllegalArgumentException) {
                // It never started.
            }
        }
    }

    private fun list(servers: Collection<Server>) = servers.distinctBy { it.base }.sortedBy { it.readiness }

    private suspend fun resolve(info: NsdServiceInfo): NsdServiceInfo? {
        while (true) {
            val (service, code) = ask(info)
            // An earlier service without an answer still occupies Android.
            if (code != NsdManager.FAILURE_ALREADY_ACTIVE) return service
            delay(1.seconds)
        }
    }

    /** The service, or the code of the failure. */
    @Suppress("DEPRECATION")
    private suspend fun ask(info: NsdServiceInfo) = suspendCancellableCoroutine<Pair<NsdServiceInfo?, Int?>> { next ->
        val listener = object : NsdManager.ResolveListener {
            override fun onServiceResolved(result: NsdServiceInfo) {
                if (next.isActive) next.resume(result to null)
            }

            override fun onResolveFailed(result: NsdServiceInfo, code: Int) {
                if (next.isActive) next.resume(null to code)
            }
        }
        manager.resolveService(info, listener)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            next.invokeOnCancellation {
                try {
                    manager.stopServiceResolution(listener)
                } catch (_: IllegalArgumentException) {
                    // It ended at the same time.
                }
            }
        }
    }

    @Suppress("DEPRECATION")
    private fun addresses(info: NsdServiceInfo): List<InetAddress> =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            info.hostAddresses
        } else {
            listOfNotNull(info.host)
        }
}
