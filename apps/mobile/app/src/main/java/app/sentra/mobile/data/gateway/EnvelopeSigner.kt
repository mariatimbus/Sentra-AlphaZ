package app.sentra.mobile.data.gateway

import java.util.Base64
import javax.crypto.Mac
import javax.crypto.SecretKey

fun interface EnvelopeSigner {
    /** authentication_tag: base64url fără padding al HMAC-SHA256(cheie, canonical). */
    fun sign(canonical: String): String
}

class HmacSigner(private val key: SecretKey) : EnvelopeSigner {
    override fun sign(canonical: String): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(key)
        return Base64.getUrlEncoder().withoutPadding().encodeToString(mac.doFinal(canonical.toByteArray(Charsets.UTF_8)))
    }
}
