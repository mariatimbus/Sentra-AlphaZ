package app.sentra.mobile.data.gateway

import android.content.Context
import app.sentra.mobile.BuildConfig
import android.security.keystore.KeyProperties
import android.security.keystore.KeyProtection
import java.security.KeyStore
import java.util.Base64
import javax.crypto.SecretKey
import javax.crypto.spec.SecretKeySpec

enum class TransportMode { BLE, WIFI }

data class GatewayConfig(
    val mode: TransportMode,
    val hubUrl: String,
    val keyId: String,
    val staffId: String?,
    val hasKey: Boolean,
) {
    /** BLE are nevoie doar de cheie (adresa hub-ului o știe gateway-ul); Wi-Fi are nevoie și de adresă. */
    val isComplete get() = keyId.isNotBlank() && hasKey && (mode == TransportMode.BLE || hubUrl.isNotBlank())
}

/**
 * Setările de conectare. URL-ul, key_id și identitatea stau în SharedPreferences;
 * cheia HMAC se importă în Android Keystore și nu mai poate fi citită înapoi (gateway.md: „On Android, store the key in the Keystore”).
 */
class GatewaySettings(context: Context) {
    private val prefs = context.getSharedPreferences("gateway", Context.MODE_PRIVATE)

    init {
        // Debug builds can ship a demo key (local.properties: sentra.gatewayKey) so testers don't type it.
        if (BuildConfig.DEFAULT_GATEWAY_KEY.isNotBlank() && !keyStore().containsAlias(ALIAS)) {
            runCatching { importKey(BuildConfig.DEFAULT_GATEWAY_KEY) }
        }
    }

    fun load() = GatewayConfig(
        mode = runCatching { TransportMode.valueOf(prefs.getString(MODE, null) ?: "") }.getOrDefault(TransportMode.BLE),
        hubUrl = prefs.getString(HUB_URL, "").orEmpty(),
        keyId = prefs.getString(KEY_ID, "pi1").orEmpty(),
        staffId = prefs.getString(STAFF_ID, null),
        hasKey = keyStore().containsAlias(ALIAS),
    )

    /** keyBase64 gol = păstrează cheia existentă. */
    fun save(mode: TransportMode, hubUrl: String, keyId: String, staffId: String, keyBase64: String) {
        if (keyBase64.isNotBlank()) importKey(keyBase64.trim())
        prefs.edit()
            .putString(MODE, mode.name)
            .putString(HUB_URL, hubUrl.trim().trimEnd('/'))
            .putString(KEY_ID, keyId.trim())
            .putString(STAFF_ID, staffId)
            .apply()
    }

    fun signer(): EnvelopeSigner? = (keyStore().getKey(ALIAS, null) as? SecretKey)?.let(::HmacSigner)

    private fun importKey(keyBase64: String) {
        val bytes = try {
            Base64.getDecoder().decode(keyBase64)
        } catch (e: IllegalArgumentException) {
            throw IllegalArgumentException("Cheia nu este base64 valid.")
        }
        require(bytes.size >= 32) { "Cheia trebuie să aibă cel puțin 32 de bytes (gateway.md)." }
        keyStore().setEntry(
            ALIAS,
            KeyStore.SecretKeyEntry(SecretKeySpec(bytes, KeyProperties.KEY_ALGORITHM_HMAC_SHA256)),
            KeyProtection.Builder(KeyProperties.PURPOSE_SIGN).build(),
        )
        bytes.fill(0)
    }

    private fun keyStore(): KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    private companion object {
        const val ALIAS = "sentra_gateway_hmac"
        const val MODE = "transport_mode"
        const val HUB_URL = "hub_url"
        const val KEY_ID = "key_id"
        const val STAFF_ID = "staff_id"
    }
}
