package dev.timetrack.app.engine

import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import org.json.JSONException
import org.json.JSONObject

/** The relay refused the token (401): the mailbox was deleted or the pairing is wrong. */
class RelayAuthException(message: String) : IOException(message)

/** The relay API the engine uses (protocol/README.md). */
interface Relay {
    /** PUT up/{seq}; 200 (already there) and 201 both count as stored. */
    fun putUp(seq: Int, blob: ByteArray)

    /** (blob, etag); (null, etag) when unchanged (304); (null, null) when never written (404). */
    fun getDown(name: String, etag: String?): Pair<ByteArray?, String?>

    /** Every seq still waiting in up/ (the laptop has not consumed it yet). */
    fun listUpSeqs(): List<Int>

    /** Asks a connected laptop to sync now. */
    fun refresh()

    /** PUT cmd/{seq}; returns how many laptops were listening (0 = offline). */
    fun putCmd(seq: Long, blob: ByteArray): Int
}

/** HttpURLConnection client for one mailbox. 5xx, 429 and network failures are IOExceptions. */
class RelayApi(private val p: PairingInfo) : Relay {
    private val base = p.relayUrl.trimEnd('/') + "/v1/m/" + p.mailboxId

    private fun open(method: String, path: String): HttpURLConnection {
        val c = URL(base + path).openConnection() as HttpURLConnection
        c.requestMethod = method
        c.connectTimeout = 15_000
        c.readTimeout = 30_000
        c.useCaches = false
        c.instanceFollowRedirects = false
        c.setRequestProperty("Authorization", "Bearer " + p.token)
        return c
    }

    private fun fail(c: HttpURLConnection, what: String): Nothing {
        val code = c.responseCode
        c.errorStream?.close()
        when (code) {
            401 -> throw RelayAuthException("the relay refused this pairing (401); pair again")
            429 -> throw IOException("relay busy (429), will retry")
            else -> throw IOException("relay answered $code to $what")
        }
    }

    override fun putUp(seq: Int, blob: ByteArray) {
        val c = open("PUT", "/up/$seq")
        try {
            c.doOutput = true
            c.setRequestProperty("Content-Type", "application/octet-stream")
            c.setFixedLengthStreamingMode(blob.size)
            c.outputStream.use { it.write(blob) }
            if (c.responseCode !in listOf(200, 201)) fail(c, "PUT up/$seq")
        } finally {
            c.disconnect()
        }
    }

    override fun getDown(name: String, etag: String?): Pair<ByteArray?, String?> {
        val c = open("GET", "/down/$name")
        try {
            if (etag != null) c.setRequestProperty("If-None-Match", etag)
            return when (c.responseCode) {
                200 -> c.inputStream.use { it.readBytes() } to c.getHeaderField("ETag")
                304 -> null to etag
                404 -> null to null
                else -> fail(c, "GET down/$name")
            }
        } finally {
            c.disconnect()
        }
    }

    override fun listUpSeqs(): List<Int> {
        val seqs = ArrayList<Int>()
        var after = 0
        while (true) {
            val c = open("GET", "/up?after=$after&limit=50")
            val body = try {
                if (c.responseCode != 200) fail(c, "GET up")
                c.inputStream.use { String(it.readBytes(), Charsets.UTF_8) }
            } finally {
                c.disconnect()
            }
            try {
                val json = JSONObject(body)
                val items = json.getJSONArray("items")
                for (i in 0 until items.length()) seqs += items.getJSONObject(i).getInt("seq")
                if (items.length() == 0 || !json.optBoolean("more", false)) return seqs
                after = seqs.last()
            } catch (e: JSONException) {
                throw IOException("relay sent a bad up listing", e)
            }
        }
    }

    override fun refresh() {
        val c = open("POST", "/refresh")
        try {
            c.doOutput = true
            c.setFixedLengthStreamingMode(0)
            c.outputStream.close()
            if (c.responseCode !in 200..299) fail(c, "POST refresh")
        } finally {
            c.disconnect()
        }
    }

    override fun putCmd(seq: Long, blob: ByteArray): Int {
        val c = open("PUT", "/cmd/$seq")
        try {
            c.doOutput = true
            c.setRequestProperty("Content-Type", "application/octet-stream")
            c.setFixedLengthStreamingMode(blob.size)
            c.outputStream.use { it.write(blob) }
            return when (c.responseCode) {
                201 -> try {
                    JSONObject(c.inputStream.use { String(it.readBytes(), Charsets.UTF_8) }).optInt("listeners", 0)
                } catch (e: JSONException) {
                    0
                }
                200 -> 0
                else -> fail(c, "PUT cmd/$seq")
            }
        } finally {
            c.disconnect()
        }
    }
}
