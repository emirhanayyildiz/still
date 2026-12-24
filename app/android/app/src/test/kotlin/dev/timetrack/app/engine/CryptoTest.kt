package dev.timetrack.app.engine

import java.io.File
import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

class CryptoTest {
    private fun hex(s: String): ByteArray =
        ByteArray(s.length / 2) { s.substring(it * 2, it * 2 + 2).toInt(16).toByte() }

    private fun toHex(b: ByteArray): String = b.joinToString("") { "%02x".format(it) }

    private fun vectors(): List<JSONObject> {
        // Gradle runs unit tests with app/android/app as the working directory.
        val f = File("../../../protocol/vectors.json")
        if (!f.exists()) fail("protocol/vectors.json not found at ${f.absolutePath}")
        val cases = JSONObject(f.readText()).getJSONArray("cases")
        return (0 until cases.length()).map { cases.getJSONObject(it) }
    }

    private fun aadOf(c: JSONObject): ByteArray =
        if (c.has("aad")) c.getString("aad").toByteArray(Charsets.UTF_8) else hex(c.getString("aad_hex"))

    private val key = ByteArray(32) { it.toByte() }

    @Test
    fun vectorsMatch() {
        val cases = vectors()
        assertTrue("no vectors", cases.isNotEmpty())
        for (c in cases) {
            val key = Crypto.unb64u(c.getString("key_b64u"))
            val aad = aadOf(c)
            val pt = hex(c.getString("plaintext_hex"))
            val blob = Crypto.seal(key, aad, pt, hex(c.getString("nonce_hex")))
            assertEquals(c.getString("name"), c.getString("blob_hex"), toHex(blob))
            assertArrayEquals(c.getString("name"), pt, Crypto.open(key, aad, hex(c.getString("blob_hex"))))
        }
    }

    /** The phone gets "ChaCha20/Poly1305/NoPadding" from Conscrypt; the JDK only knows "ChaCha20-Poly1305". */
    @Test
    fun conscryptCipherNameMatchesVectors() {
        val conscrypt = org.conscrypt.Conscrypt.newProvider()
        for (c in vectors()) {
            val key = Crypto.unb64u(c.getString("key_b64u"))
            val cipher = javax.crypto.Cipher.getInstance("ChaCha20/Poly1305/NoPadding", conscrypt)
            cipher.init(javax.crypto.Cipher.ENCRYPT_MODE, javax.crypto.spec.SecretKeySpec(key, "ChaCha20"),
                javax.crypto.spec.IvParameterSpec(hex(c.getString("nonce_hex"))))
            cipher.updateAAD(aadOf(c))
            val blob = byteArrayOf(1) + hex(c.getString("nonce_hex")) + cipher.doFinal(hex(c.getString("plaintext_hex")))
            assertEquals(c.getString("name"), c.getString("blob_hex"), toHex(blob))
        }
    }

    @Test
    fun aadFormat() {
        assertEquals("abc|up|7", String(Crypto.aad("abc", "up", "7"), Charsets.UTF_8))
    }

    @Test
    fun wrongAadRejected() {
        val blob = Crypto.seal(key, Crypto.aad("m", "up", "1"), "hello".toByteArray())
        try {
            Crypto.open(key, Crypto.aad("m", "up", "2"), blob)
            fail("opened with the wrong aad")
        } catch (e: CryptoException) {
        }
    }

    @Test
    fun tamperedRejected() {
        val aad = Crypto.aad("m", "up", "1")
        val blob = Crypto.seal(key, aad, "hello".toByteArray())
        for (i in listOf(0, 5, blob.size - 1)) {
            val bad = blob.copyOf()
            bad[i] = (bad[i].toInt() xor 1).toByte()
            try {
                Crypto.open(key, aad, bad)
                fail("opened a blob tampered at byte $i")
            } catch (e: CryptoException) {
            }
        }
        try {
            Crypto.open(key, aad, ByteArray(10))
            fail("opened a short blob")
        } catch (e: CryptoException) {
        }
    }

    @Test
    fun gzRoundtrip() {
        val aad = Crypto.aad("m", "down", "snapshot")
        val data = "line\n".repeat(1000).toByteArray()
        val blob = Crypto.sealGz(key, aad, data)
        assertTrue(blob.size < data.size)
        assertArrayEquals(data, Crypto.openGz(key, aad, blob))
    }

    @Test
    fun b64uRoundtrip() {
        val b = ByteArray(32) { (it * 7).toByte() }
        val s = Crypto.b64u(b)
        assertTrue(!s.contains('=') && !s.contains('+') && !s.contains('/'))
        assertArrayEquals(b, Crypto.unb64u(s))
    }
}
