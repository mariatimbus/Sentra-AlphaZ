package app.sentra.mobile.ui.map

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.Incident
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.data.model.Zone
import app.sentra.mobile.ui.incidents.IncidentsViewModel
import app.sentra.mobile.ui.theme.color
import kotlin.math.cos
import kotlin.math.hypot

/** Proiecție locală echirectangulară: la scara unui festival (~1 km) eroarea e neglijabilă. */
private class Projection(zones: List<Zone>, private val size: Size, paddingPx: Float) {
    private val lat0 = zones.map { it.latitude }.average()
    private val k = cos(Math.toRadians(lat0))
    private val minX = zones.minOf { (it.longitude * k) - meters(it.radiusM) }
    private val maxX = zones.maxOf { (it.longitude * k) + meters(it.radiusM) }
    private val minY = zones.minOf { it.latitude - meters(it.radiusM) }
    private val maxY = zones.maxOf { it.latitude + meters(it.radiusM) }
    val scale = minOf((size.width - 2 * paddingPx) / (maxX - minX), (size.height - 2 * paddingPx) / (maxY - minY)).toFloat()
    private val ox = (size.width - (maxX - minX) * scale) / 2
    private val oy = (size.height - (maxY - minY) * scale) / 2

    fun point(lat: Double, lon: Double) = Offset(
        (ox + (lon * k - minX) * scale).toFloat(),
        (oy + (maxY - lat) * scale).toFloat(),
    )

    fun radiusPx(m: Double) = (meters(m) * scale).toFloat()

    private fun meters(m: Double) = m / 111_320.0
}

private fun Incident.position(): Pair<Double, Double>? {
    if (latitude != null && longitude != null) return latitude to longitude
    val z = zoneId?.let { DemoData.zoneById[it] } ?: return null
    return z.latitude to z.longitude
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MapScreen(viewModel: IncidentsViewModel, focusIncidentId: String?, onBack: () -> Unit, onOpenIncidents: () -> Unit) {
    val incidents by viewModel.incidents.collectAsStateWithLifecycle()
    val open = incidents.filter { it.stillAssigned && it.status.isOpen }
    var selected by remember { mutableStateOf(focusIncidentId) }
    var zoom by remember { mutableFloatStateOf(1f) }
    var pan by remember { mutableStateOf(Offset.Zero) }
    val text = rememberTextMeasurer()
    val zoneFill = MaterialTheme.colorScheme.primary.copy(alpha = 0.12f)
    val zoneLine = MaterialTheme.colorScheme.primary.copy(alpha = 0.6f)
    val label = MaterialTheme.colorScheme.onSurface
    val pin = Priority.CRITICAL.color()

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Hartă · ${open.size} incident(e) deschise") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Înapoi") } },
            )
        },
    ) { padding ->
        Box(Modifier.padding(padding).fillMaxSize().background(MaterialTheme.colorScheme.surface)) {
            Canvas(
                Modifier
                    .fillMaxSize()
                    .pointerInput(Unit) {
                        detectTransformGestures { centroid, delta, gestureZoom, _ ->
                            val newZoom = (zoom * gestureZoom).coerceIn(1f, 8f)
                            pan = (pan + centroid / zoom - centroid / newZoom) + delta / newZoom
                            zoom = newZoom
                        }
                    }
                    .pointerInput(open) {
                        detectTapGestures { tap ->
                            val proj = Projection(DemoData.zones, Size(size.width.toFloat(), size.height.toFloat()), 48f)
                            val world = tap / zoom - pan
                            selected = open.minByOrNull { inc ->
                                inc.position()?.let { (la, lo) -> val p = proj.point(la, lo); hypot(p.x - world.x, p.y - world.y) } ?: Float.MAX_VALUE
                            }?.takeIf { inc ->
                                inc.position()?.let { (la, lo) -> val p = proj.point(la, lo); hypot(p.x - world.x, p.y - world.y) < 60f / zoom } == true
                            }?.id
                        }
                    },
            ) {
                val proj = Projection(DemoData.zones, size, 48f)
                fun screen(p: Offset) = (p + pan) * zoom
                for (z in DemoData.zones) {
                    val c = screen(proj.point(z.latitude, z.longitude))
                    val r = proj.radiusPx(z.radiusM) * zoom
                    drawCircle(zoneFill, r, c)
                    drawCircle(zoneLine, r, c, style = Stroke(width = 2f))
                    val t = text.measure(z.short, TextStyle(fontSize = 11.sp, color = label, fontWeight = FontWeight.Medium))
                    drawText(t, topLeft = c - Offset(t.size.width / 2f, t.size.height / 2f))
                }
                for (inc in open) {
                    val (la, lo) = inc.position() ?: continue
                    val c = screen(proj.point(la, lo))
                    val isSel = inc.id == selected
                    drawCircle(Color.White, if (isSel) 20f else 15f, c)
                    drawCircle(pin, if (isSel) 16f else 11f, c)
                }
            }
            val sel = open.firstOrNull { it.id == selected }
            Card(Modifier.align(Alignment.BottomCenter).fillMaxWidth().padding(12.dp)) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    if (sel != null) {
                        val zone = sel.zoneId?.let { DemoData.zoneById[it] }
                        Text("${sel.category?.label ?: "Incident"} · ${zone?.name ?: "zonă necunoscută"}", fontWeight = FontWeight.Bold)
                        Text(sel.description)
                        Text(sel.status.label, style = MaterialTheme.typography.labelMedium)
                        TextButton(onClick = onOpenIncidents) {
                            Text(if (sel.status == app.sentra.mobile.data.model.IncidentStatus.ASSIGNED) "Accept / Refuz" else "Vezi incidentul")
                        }
                    } else {
                        Text(
                            if (open.isEmpty()) "Niciun incident deschis asignat ție. Harta e locală: merge fără internet."
                            else "Atinge un punct roșu ca să vezi incidentul. Două degete: zoom și deplasare.",
                        )
                    }
                }
            }
        }
    }
}
