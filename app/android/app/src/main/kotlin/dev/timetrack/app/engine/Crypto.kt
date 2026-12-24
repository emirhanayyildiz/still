package dev.timetrack.app.engine

import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.security.GeneralSecurityException
import java.security.SecureRandom
import java.util.Base64
import java.util.zip.GZIPInputStream
import java.util.zip.GZIPOutputStream
import javax.crypto.Cipher
import javax.crypto.spec.IvParameterSpec
import javax.crypto.spec.SecretKeySpec

/** A blob could not be opened. */
class CryptoException(message: String, cause: Throwable? = null) : Exception(message, cause)

/**
 * Blob encryption for the relay: 0x01 || nonce(12) || ChaCha20-Poly1305 ciphertext+tag.
 * Mirrors timetrack.relay.crypto on the laptop; see protocol/README.md.
 */
object Crypto {
    private const val VERSION: Byte = 0x01
    const val NONCE_LEN = 12
    const val TAG_LEN = 16
    private val random = SecureRandom()

    /** Associated data that binds a blob to its slot on the relay. */
    fun aad(mailboxId: String, channel: String, name: String): ByteArray =
        "$mailboxId|$channel|$name".toByteArray(Charsets.UTF_8)

    // The JDK names the cipher "ChaCha20-Poly1305"; Android (Conscrypt, API 28+) names it
    // "ChaCha20/Poly1305/NoPadding". Try both so the same code runs in JVM tests and on the phone.
    private fun cipher(): Cipher {
        for (name in listOf("ChaCha20/Poly1305/NoPadding", "ChaCha20-Poly1305")) {
            try {
                return Cipher.getInstance(name)
            } catch (e: GeneralSecurityException) {
                // try the next name
            }
        }
        throw IllegalStateException("ChaCha20-Poly1305 is not available on this platform")
    }

    private fun init(mode: Int, key: ByteArray, nonce: ByteArray, aad: ByteArray): Cipher {
        require(key.size == 32) { "key must be 32 bytes" }
        val c = cipher()
        c.init(mode, SecretKeySpec(key, "ChaCha20"), IvParameterSpec(nonce))
        c.updateAAD(aad)
        return c
    }

    /** Encrypt into a framed blob. Pass a nonce only for test vectors. */
    fun seal(key: ByteArray, aad: ByteArray, plaintext: ByteArray, nonce: ByteArray? = null): ByteArray {
        val n = nonce ?: ByteArray(NONCE_LEN).also { random.nextBytes(it) }
        require(n.size == NONCE_LEN) { "nonce must be $NONCE_LEN bytes" }
        val sealed = init(Cipher.ENCRYPT_MODE, key, n, aad).doFinal(plaintext)
        return byteArrayOf(VERSION) + n + sealed
    }

    /** Verify and decrypt a framed blob. */
    fun open(key: ByteArray, aad: ByteArray, blob: ByteArray): ByteArray {
        if (blob.size < 1 + NONCE_LEN + TAG_LEN) throw CryptoException("blob too short (${blob.size} bytes)")
        if (blob[0] != VERSION) throw CryptoException("unknown blob version ${blob[0]}")
        val nonce = blob.copyOfRange(1, 1 + NONCE_LEN)
        try {
            return init(Cipher.DECRYPT_MODE, key, nonce, aad).doFinal(blob, 1 + NONCE_LEN, blob.size - 1 - NONCE_LEN)
        } catch (e: GeneralSecurityException) {
            throw CryptoException("authentication failed (wrong key, wrong slot or tampered)", e)
        }
    }

    /** Gzip, then seal. */
    fun sealGz(key: ByteArray, aad: ByteArray, data: ByteArray): ByteArray = seal(key, aad, gzip(data))

    /** Open, then gunzip. */
    fun openGz(key: ByteArray, aad: ByteArray, blob: ByteArray): ByteArray {
        val compressed = open(key, aad, blob)
        try {
            return GZIPInputStream(ByteArrayInputStream(compressed)).use { it.readBytes() }
        } catch (e: IOException) {
            throw CryptoException("bad gzip payload: ${e.message}", e)
        }
    }

    fun gzip(data: ByteArray): ByteArray {
        val out = ByteArrayOutputStream()
        GZIPOutputStream(out).use { it.write(data) }
        return out.toByteArray()
    }

    /** base64url without padding. */
    fun b64u(b: ByteArray): String = Base64.getUrlEncoder().withoutPadding().encodeToString(b)

    /** Decode base64url with or without padding. */
    fun unb64u(s: String): ByteArray = Base64.getUrlDecoder().decode(s)
}
