package dev.timetrack.app.engine

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.fail
import org.junit.Test

class PairingTest {
    // Made by plan 1A's Python timetrack.relay.pairing.pairing_uri with
    // relay_url=https://relay.example.workers.dev, mailbox 0123…cdef, token "A"*42+"Q", key bytes(range(32)).
    private val uri = "tt1:eyJyZWxheV91cmwiOiJodHRwczovL3JlbGF5LmV4YW1wbGUud29ya2Vycy5kZXYiLCJtYWlsYm94X2lkIjoiMDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWYiLCJ0b2tlbiI6IkFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQVEiLCJrZXkiOiJBQUVDQXdRRkJnY0lDUW9MREEwT0R4QVJFaE1VRlJZWEdCa2FHeHdkSGg4In0"

    @Test
    fun parsesPairingUri() {
        val p = Pairing.parse(uri)
        assertEquals("https://relay.example.workers.dev", p.relayUrl)
        assertEquals("0123456789abcdef0123456789abcdef", p.mailboxId)
        assertEquals("A".repeat(42) + "Q", p.token)
        assertArrayEquals(ByteArray(32) { it.toByte() }, p.key)
        assertEquals(p, Pairing.parse(Pairing.toUri(p)))
    }

    private fun uriOf(json: String) = "tt1:" + Crypto.b64u(json.toByteArray())

    private fun good(relay: String = "https://r.example", mailbox: String = "0".repeat(32),
                     token: String = "A".repeat(43), key: String = Crypto.b64u(ByteArray(32))) =
        """{"relay_url":"$relay","mailbox_id":"$mailbox","token":"$token","key":"$key"}"""

    @Test
    fun rejectsBadUri() {
        Pairing.parse(uriOf(good()))
        Pairing.parse(uriOf(good(relay = "http://127.0.0.1:8787")))
        val bad = listOf(
            "", "tt1:", "tt2:" + uri.removePrefix("tt1:"), uri.removePrefix("tt1:"), "tt1:!!!",
            "tt1:" + Crypto.b64u("[]".toByteArray()), "tt1:" + Crypto.b64u("not json".toByteArray()),
            uriOf(good(relay = "http://relay.example")), uriOf(good(relay = "ftp://x")),
            uriOf(good(mailbox = "0".repeat(31))), uriOf(good(mailbox = "A".repeat(32))),
            uriOf(good(token = "A".repeat(42))), uriOf(good(key = Crypto.b64u(ByteArray(31)))),
            uriOf(good(key = "+".repeat(43))), uriOf("""{"relay_url":"https://r.example"}"""),
        )
        for (b in bad) {
            try {
                Pairing.parse(b)
                fail("accepted $b")
            } catch (e: IllegalArgumentException) {
            }
        }
    }

    @Test
    fun memoryStoreRoundtrip() {
        val s = MemoryPairingStore()
        assertNull(s.load())
        val p = Pairing.parse(uri)
        s.save(p)
        assertEquals(p, s.load())
        s.clear()
        assertNull(s.load())
    }
}
