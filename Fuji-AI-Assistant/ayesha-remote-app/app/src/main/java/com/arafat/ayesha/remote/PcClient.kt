package com.arafat.ayesha.remote

import android.content.Context
import org.json.JSONObject
import java.io.OutputStreamWriter
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.URL

/**
 * কম্পিউটারের আয়েশার সাথে কথা বলে (remote/server.py API)।
 * PIN পেয়ারিং -> টোকেন -> /api/command, /api/quick, /api/status, /api/memory
 */
object PcClient {

    @Volatile var lastGoodHost: String = ""

    private fun bases(ctx: Context): List<String> {
        val hosts = listOf(Prefs.pcHost(ctx), Prefs.tailscaleHost(ctx))
            .map { it.trim() }.filter { it.isNotBlank() }.distinct()
        val ordered = if (lastGoodHost in hosts)
            listOf(lastGoodHost) + hosts.filter { it != lastGoodHost } else hosts
        return ordered.map { baseOf(ctx, it) }
    }

    private fun baseOf(ctx: Context, rawHost: String): String {
        var host = rawHost.trim()
        if (host.startsWith("http://")) host = host.removePrefix("http://")
        if (host.startsWith("https://")) host = host.removePrefix("https://")
        host = host.trimEnd('/')
        return "http://$host:${Prefs.pcPort(ctx)}"
    }

    fun configured(ctx: Context) = Prefs.pcHost(ctx).isNotBlank()
    fun paired(ctx: Context) = configured(ctx) && Prefs.token(ctx).isNotBlank()

    private fun request(
        ctx: Context, method: String, path: String, body: JSONObject?
    ): JSONObject {
        var lastError: Exception? = null
        for (base in bases(ctx)) {
            try {
                val result = requestOnce(ctx, base, method, path, body)
                lastGoodHost = base.substringAfter("http://")
                    .substringBefore(":")
                return result
            } catch (e: Exception) { lastError = e }
        }
        throw lastError ?: RuntimeException("no host")
    }

    private fun requestOnce(
        ctx: Context, base: String, method: String, path: String,
        body: JSONObject?
    ): JSONObject {
        val conn = URL(base + path).openConnection() as HttpURLConnection
        conn.requestMethod = method
        conn.connectTimeout = 5000
        conn.readTimeout = 90000
        conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        val tok = Prefs.token(ctx)
        if (tok.isNotBlank()) {
            conn.setRequestProperty("X-Ayesha-Token", tok)
            conn.setRequestProperty("Authorization", "Bearer $tok")
        }
        if (body != null) {
            conn.doOutput = true
            OutputStreamWriter(conn.outputStream, "UTF-8").use { it.write(body.toString()) }
        }
        val code = conn.responseCode
        val stream = if (code in 200..299) conn.inputStream else conn.errorStream
        val text = stream?.bufferedReader(Charsets.UTF_8)?.readText() ?: "{}"
        conn.disconnect()
        val json = try { JSONObject(text) } catch (e: Exception) { JSONObject() }
        json.put("_http", code)
        return json
    }

    /** PIN দিয়ে পেয়ার। সফল হলে টোকেন সেভ করে। */
    fun pair(ctx: Context, pin: String): String {
        val res = request(ctx, "POST", "/api/pair",
            JSONObject().put("pin", pin.trim()))
        val token = res.optString("token")
        if (token.isNotBlank()) {
            Prefs.setToken(ctx, token)
            // MAC জেনে রাখি, পরে ফোন থেকে PC জাগাতে লাগবে
            try {
                val st = status(ctx)
                val mac = st.optString("mac")
                if (mac.isNotBlank()) Prefs.setPcMac(ctx, mac)
            } catch (e: Exception) { /* পরে আবার চেষ্টা হবে */ }
            return "হয়ে গেছে! কম্পিউটারের আয়েশার সাথে জুড়ে গেছি।"
        }
        return res.optString("message", "PIN মিললো না। কম্পিউটারের স্ক্রিনে দেখানো ৬ সংখ্যার PIN টা আবার দাও।")
    }

    fun status(ctx: Context): JSONObject = request(ctx, "GET", "/api/status", null)

    fun command(ctx: Context, text: String): JSONObject =
        request(ctx, "POST", "/api/command", JSONObject().put("text", text))

    fun quick(ctx: Context, action: String, confirm: Boolean = false,
              app: String? = null): JSONObject {
        val body = JSONObject().put("action", action).put("confirm", confirm)
        if (app != null) body.put("app", app)
        return request(ctx, "POST", "/api/quick", body)
    }

    fun remember(ctx: Context, text: String): JSONObject =
        request(ctx, "POST", "/api/memory", JSONObject().put("text", text))

    fun recall(ctx: Context, query: String): JSONObject =
        request(ctx, "GET", "/api/memory?q=" +
            java.net.URLEncoder.encode(query, "UTF-8"), null)

    /** Wake-on-LAN: ফোন থেকে ম্যাজিক প্যাকেট পাঠিয়ে ঘুমন্ত PC জাগানো। */
    fun wakePc(ctx: Context): String {
        val mac = Prefs.pcMac(ctx)
        if (mac.isBlank()) return "কম্পিউটারের MAC address জানা নেই। আগে একবার PIN দিয়ে পেয়ার করো, তাহলে আমি মনে রাখবো।"
        return try {
            val bytes = mac.split(":", "-").map { it.toInt(16).toByte() }
            if (bytes.size != 6) return "MAC address টা ঠিক মনে হচ্ছে না।"
            val packet = ByteArray(102)
            for (i in 0 until 6) packet[i] = 0xFF.toByte()
            for (r in 0 until 16) for (i in 0 until 6) packet[6 + r * 6 + i] = bytes[i]
            DatagramSocket().use { sock ->
                sock.broadcast = true
                for (addr in listOf("255.255.255.255")) {
                    sock.send(DatagramPacket(packet, packet.size,
                        InetAddress.getByName(addr), 9))
                    sock.send(DatagramPacket(packet, packet.size,
                        InetAddress.getByName(addr), 7))
                }
            }
            "কম্পিউটারকে জাগানোর ডাক পাঠিয়ে দিলাম। একটু অপেক্ষা করো, সে উঠে আসবে।"
        } catch (e: Exception) {
            "জাগাতে পারলাম না: ${e.message}"
        }
    }

    /** অফলাইন কিউতে জমা নির্দেশগুলো PC পেলে পাঠিয়ে দেয়। */
    fun flushQueue(ctx: Context): Int {
        if (!paired(ctx)) return 0
        val q = Prefs.queue(ctx)
        if (q.isEmpty()) return 0
        var sent = 0
        for (cmd in q) {
            try { command(ctx, cmd); sent++ } catch (e: Exception) { break }
        }
        if (sent == q.size) Prefs.clearQueue(ctx)
        return sent
    }
}
