package com.symphonycr.hasscast

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import okhttp3.OkHttpClient
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import java.net.InetAddress
import kotlin.time.Duration.Companion.seconds

/** Announces a Home Assistant from this device and finds it again. */
@RunWith(AndroidJUnit4::class)
class DiscoveryTest {
    @Test
    fun findsHassCastNextToHomeAssistant() = runBlocking {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val manager = context.getSystemService(Context.NSD_SERVICE) as NsdManager
        val listener = object : NsdManager.RegistrationListener {
            override fun onRegistrationFailed(info: NsdServiceInfo, code: Int) = Unit
            override fun onUnregistrationFailed(info: NsdServiceInfo, code: Int) = Unit
            override fun onServiceRegistered(info: NsdServiceInfo) = Unit
            override fun onServiceUnregistered(info: NsdServiceInfo) = Unit
        }
        val service = NsdServiceInfo().apply {
            serviceName = "HassCast test"
            serviceType = "_home-assistant._tcp"
            port = 8123
            setAttribute("location_name", "Mi casa")
        }
        MockWebServer().use { web ->
            web.dispatcher = object : Dispatcher() {
                override fun dispatch(request: RecordedRequest) =
                    MockResponse(body = """{"app":"hasscast","api":{"min":1,"max":1}}""")
            }
            web.start(InetAddress.getByName("0.0.0.0"), 0)
            manager.registerService(service, NsdManager.PROTOCOL_DNS_SD, listener)
            try {
                val found = withTimeout(20.seconds) {
                    Discovery(context, House(OkHttpClient()), web.port).servers().first { list ->
                        list.any { it.name == "Mi casa" }
                    }
                }
                assertEquals(Readiness.Ready, found.first { it.name == "Mi casa" }.readiness)
            } finally {
                manager.unregisterService(listener)
            }
        }
    }
}
