package app.sentra.mobile.data.gateway

import java.security.KeyFactory
import java.security.MessageDigest
import java.security.PublicKey
import java.security.Signature
import java.security.spec.X509EncodedKeySpec
import java.util.Base64

/**
 * Cheia publică a hub-ului (ECDSA P-256 / SHA-256, semnătură DER base64url) — gateway.md, „Downlink”.
 * Telefonul doar verifică: nu poate semna în numele hub-ului, iar un gateway nu poate falsifica o asignare.
 */
class HubKey private constructor(val pem: String, private val key: PublicKey) {

    /** Amprentă scurtă, ca omul să poată compara cheia de pe telefon cu cea de pe hub. */
    val fingerprint: String = MessageDigest.getInstance("SHA-256").digest(key.encoded)
        .take(8).joinToString(":") { "%02X".format(it) }

    fun verifies(envelope: Envelope): Boolean = runCatching {
        if (envelope.keyId != KEY_ID) return false
        val sig = Base64.getUrlDecoder().decode(envelope.authenticationTag)
        Signature.getInstance("SHA256withECDSA").run {
            initVerify(key)
            update(envelope.canonical().toByteArray(Charsets.UTF_8))
            verify(sig)
        }
    }.getOrDefault(false)

    companion object {
        const val KEY_ID = "hub"

        fun parse(pem: String): HubKey {
            val body = pem.lineSequence().filterNot { it.startsWith("-----") }.joinToString("").trim()
            val key = KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(Base64.getMimeDecoder().decode(body)))
            return HubKey(pem.trim(), key)
        }
    }
}
