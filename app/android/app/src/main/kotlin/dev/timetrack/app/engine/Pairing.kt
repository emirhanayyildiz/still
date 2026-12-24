package dev.timetrack.app.engine

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.security.GeneralSecurityException
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import org.json.JSONException
import org.json.JSONObject

/** What a `tt1:` QR code carries: where the relay is, which mailbox, its token and the blob key. */
class PairingInfo(val relayUrl: String, val mailboxId: String, val token: String, val key: ByteArray) {
    override fun equals(other: Any?): Boolean =
        other is PairingInfo && relayUrl == other.relayUrl && mailboxId == other.mailboxId &&
            token == other.token && key.contentEquals(other.key)

    override fun hashCode(): Int = mailboxId.hashCode()

    /** Never prints the token or key. */
    override fun toString(): String = "PairingInfo($relayUrl, $mailboxId)"

    fun toJson(): String = JSONObject()
        .put("relay_url", relayUrl)
        .put("mailbox_id", mailboxId)
        .put("token", token)
        .put("key", Crypto.b64u(key))
        .toString()
}

/** Parses pairing URIs with the same checks as timetrack.relay.pairing on the laptop. */
object Pairing {
    private const val PREFIX = "tt1:"
    private val B64U = Regex("[A-Za-z0-9_-]+")
    private val B64U_32 = Regex("[A-Za-z0-9_-]{43}")
    private val MAILBOX = Regex("[0-9a-f]{32}")
    private val LOCAL_HTTP = Regex("""http://(localhost|127\.0\.0\.1)(:\d+)?(/\S*)?""")
    private val HTTPS = Regex("""https://[^/\s:]+(:\d+)?(/\S*)?""")

    fun parse(uri: String): PairingInfo {
        require(uri.startsWith(PREFIX)) { "not a tt1: pairing URI" }
        val body = uri.removePrefix(PREFIX)
        require(B64U.matches(body)) { "not a tt1: pairing URI" }
        val json = try {
            JSONObject(String(Crypto.unb64u(body), Charsets.UTF_8))
        } catch (e: IllegalArgumentException) {
            throw IllegalArgumentException("pairing URI does not hold base64url JSON")
        } catch (e: JSONException) {
            throw IllegalArgumentException("pairing URI does not hold base64url JSON")
        }
        return fromJson(json)
    }

    fun fromJson(json: JSONObject): PairingInfo {
        fun field(name: String): String {
            val v = json.opt(name)
            require(v is String && v.isNotEmpty()) { "missing or invalid $name" }
            return v
        }
        val relayUrl = field("relay_url")
        require(LOCAL_HTTP.matches(relayUrl) || HTTPS.matches(relayUrl)) {
            "relay_url must start with https:// (http:// only for localhost or 127.0.0.1)"
        }
        val mailboxId = field("mailbox_id")
        require(MAILBOX.matches(mailboxId)) { "mailbox_id must be 32 lowercase hex characters" }
        val token = field("token")
        require(B64U_32.matches(token)) { "token must be 43 characters of base64url" }
        val keyText = field("key")
        require(B64U_32.matches(keyText)) { "key must be 32 bytes of unpadded base64url" }
        val key = Crypto.unb64u(keyText)
        require(key.size == 32) { "key must be 32 bytes of unpadded base64url" }
        return PairingInfo(relayUrl, mailboxId, token, key)
    }

    fun toUri(p: PairingInfo): String = PREFIX + Crypto.b64u(p.toJson().toByteArray(Charsets.UTF_8))
}

interface PairingStore {
    fun load(): PairingInfo?
    fun save(p: PairingInfo)
    fun clear()
}

class MemoryPairingStore : PairingStore {
    private var p: PairingInfo? = null
    override fun load() = p
    override fun save(p: PairingInfo) {
        this.p = p
    }
    override fun clear() {
        p = null
    }
}

/** The pairing JSON in SharedPreferences, sealed with an AES-256-GCM key that never leaves AndroidKeyStore. */
class KeystorePairingStore(ctx: Context) : PairingStore {
    private val prefs = ctx.getSharedPreferences("pairing", Context.MODE_PRIVATE)

    private fun keyStore(): KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    private fun secretKey(): SecretKey {
        (keyStore().getKey(ALIAS, null) as SecretKey?)?.let { return it }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gen.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build(),
        )
        return gen.generateKey()
    }

    override fun load(): PairingInfo? {
        val iv = prefs.getString("iv", null) ?: return null
        val ct = prefs.getString("ct", null) ?: return null
        return try {
            val c = Cipher.getInstance("AES/GCM/NoPadding")
            c.init(Cipher.DECRYPT_MODE, secretKey(), GCMParameterSpec(128, Crypto.unb64u(iv)))
            Pairing.fromJson(JSONObject(String(c.doFinal(Crypto.unb64u(ct)), Charsets.UTF_8)))
        } catch (e: GeneralSecurityException) {
            null // the keystore key is gone (e.g. restored device): pair again
        } catch (e: IllegalArgumentException) {
            null
        } catch (e: JSONException) {
            null
        }
    }

    override fun save(p: PairingInfo) {
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.ENCRYPT_MODE, secretKey())
        val ct = c.doFinal(p.toJson().toByteArray(Charsets.UTF_8))
        prefs.edit().putString("iv", Crypto.b64u(c.iv)).putString("ct", Crypto.b64u(ct)).commit()
    }

    override fun clear() {
        prefs.edit().clear().commit()
        try {
            keyStore().deleteEntry(ALIAS)
        } catch (e: GeneralSecurityException) {
            // nothing stored
        }
    }

    private companion object {
        const val ALIAS = "timetrack-pairing"
    }
}
