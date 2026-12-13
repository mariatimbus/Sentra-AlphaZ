package app.sentra.mobile.ui.web

import android.annotation.SuppressLint
import android.content.Context
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import app.sentra.mobile.BuildConfig
import app.sentra.mobile.SentraApp
import app.sentra.mobile.data.gateway.BleGatewayTransport

/** Adresa de pe care WebView-ul încarcă interfața (servită din assets/webui, nimic nu iese pe rețea). */
private const val HOST = "appassets.androidplatform.net"
private const val ENTRY = "https://$HOST/assets/webui/index.html"

/**
 * Interfața aplicației: aceleași componente ca site-ul (harta 3D, chatul, incidentele), construite din apps/mobile/webui.
 * Datele și radioul rămân native; WebView-ul le citește prin window.SentraNative și cere acțiuni tot prin el.
 */
@SuppressLint("SetJavaScriptEnabled")
@Composable
fun WebScreen(app: SentraApp, state: WebUiState, onSettings: () -> Unit) {
    val context = LocalContext.current
    val permissions = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {}
    LaunchedEffect(Unit) {
        val missing = BleGatewayTransport.requestedPermissions.filter { context.checkSelfPermission(it) != android.content.pm.PackageManager.PERMISSION_GRANTED }
        if (missing.isNotEmpty()) permissions.launch(missing.toTypedArray())
    }

    val webView = remember {
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG)
        WebView(context).apply {
            // Fără MATCH_PARENT, WebView-ul e „wrap content”: viewport-ul CSS ia înălțimea conținutului (0) și pagina nu se vede.
            layoutParams = android.view.ViewGroup.LayoutParams(android.view.ViewGroup.LayoutParams.MATCH_PARENT, android.view.ViewGroup.LayoutParams.MATCH_PARENT)
            setBackgroundColor(android.graphics.Color.parseColor("#050505"))
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            webViewClient = AssetClient(context)
            webChromeClient = object : android.webkit.WebChromeClient() {
                override fun onConsoleMessage(m: android.webkit.ConsoleMessage): Boolean {
                    android.util.Log.i("SentraWeb", "${m.messageLevel()} ${m.message()} @${m.sourceId()}:${m.lineNumber()}")
                    return true
                }
            }
            addJavascriptInterface(
                WebBridge(state, app.appScope, app.chatRepository, app.incidentRepository, app.reportRepository, onSettings),
                "SentraNative",
            )
            loadUrl(ENTRY)
        }
    }
    DisposableEffect(webView) {
        state.onChange = { webView.post { webView.evaluateJavascript("window.__sentraRefresh&&window.__sentraRefresh()", null) } }
        onDispose { state.onChange = null }
    }
    // edge-to-edge: Android nu mai micșorează fereastra pentru tastatură (adjustResize nu ajunge), deci lăsăm noi loc
    // pentru ea; altfel tastatura acoperă caseta de text din chat
    AndroidView(factory = { webView }, modifier = Modifier.fillMaxSize().systemBarsPadding().imePadding())
}

/** Servește /assets/webui/… din assets-urile APK-ului; orice altă cerere e refuzată (interfața merge complet offline). */
private class AssetClient(private val context: Context) : WebViewClient() {
    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
        val url = request.url
        if (url.host != HOST) return WebResourceResponse("text/plain", "utf-8", 403, "Forbidden", emptyMap(), null)
        val path = url.path.orEmpty().removePrefix("/assets/")
        return try {
            WebResourceResponse(mime(path), if (mime(path).startsWith("text") || path.endsWith(".js")) "utf-8" else null, context.assets.open(path))
        } catch (e: Exception) {
            WebResourceResponse("text/plain", "utf-8", 404, "Not Found", emptyMap(), null)
        }
    }

    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = request.url.host != HOST

    private fun mime(path: String) = when (path.substringAfterLast('.').lowercase()) {
        "html" -> "text/html"
        "js", "mjs" -> "text/javascript"
        "css" -> "text/css"
        "json" -> "application/json"
        "svg" -> "image/svg+xml"
        "png" -> "image/png"
        "jpg", "jpeg" -> "image/jpeg"
        "webp" -> "image/webp"
        "woff2" -> "font/woff2"
        "woff" -> "font/woff"
        "ttf" -> "font/ttf"
        "glb" -> "model/gltf-binary"
        "ico" -> "image/x-icon"
        else -> "application/octet-stream"
    }
}
