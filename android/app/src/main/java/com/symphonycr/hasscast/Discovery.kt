package com.symphonycr.hasscast

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Build
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import java.net.Inet4Address
import java.net.InetAddress
import kotlin.coroutines.resume

data class Server(val name: String, val base: String, val readiness: Readiness)

private const val SERVICE = "_home-assistant._tcp"

/** Home Assistant announces itself on the local network. HassCast lives at the same address. */
class Discovery(context: Context, private val house: House, private val port: Int = PORT) {
    private val manager = context.applicationContext.getSystemService(Context.NSD_SERVICE) as NsdManager

    fun servers(): Flow<List<Server>> = callbackFlow {
        val pending = Channel<NsdServiceInfo>(Channel.UNLIMITED)
        val found = linkedMapOf<String, Server>()
        val listener = object : NsdManager.DiscoveryListener {
            override fun onServiceFound(info: NsdServiceInfo) {
                pending.trySend(info)
            }

            override fun onServiceLost(info: NsdServiceInfo) = Unit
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
            for (info in pending) {
                val service = resolve(info) ?: continue
                val name = service.attributes["location_name"]?.decodeToString() ?: service.serviceName
                val options = addresses(service).filterIsInstance<Inet4Address>().map {
                    val base = "http://${it.hostAddress}:$port"
                    Server(name, base, house.hello(base))
                }
                val best = options.minByOrNull { it.readiness } ?: continue
                found[best.base] = best
                send(found.values.sortedBy { it.readiness })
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

    @Suppress("DEPRECATION")
    private suspend fun resolve(info: NsdServiceInfo) = suspendCancellableCoroutine { next ->
        manager.resolveService(
            info,
            object : NsdManager.ResolveListener {
                override fun onServiceResolved(result: NsdServiceInfo) {
                    if (next.isActive) next.resume(result)
                }

                override fun onResolveFailed(result: NsdServiceInfo, code: Int) {
                    if (next.isActive) next.resume(null)
                }
            },
        )
    }

    @Suppress("DEPRECATION")
    private fun addresses(info: NsdServiceInfo): List<InetAddress> =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            info.hostAddresses
        } else {
            listOfNotNull(info.host)
        }
}
