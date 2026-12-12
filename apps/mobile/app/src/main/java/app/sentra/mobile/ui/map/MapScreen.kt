package app.sentra.mobile.ui.map

import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.Incident
import app.sentra.mobile.data.model.IncidentStatus
import app.sentra.mobile.data.model.Zone
import app.sentra.mobile.ui.components.PrimaryButton
import app.sentra.mobile.ui.components.RoundIconButton
import app.sentra.mobile.ui.components.SentraCard
import app.sentra.mobile.ui.components.SentraTopBar
import app.sentra.mobile.ui.components.StatusPill
import app.sentra.mobile.ui.incidents.IncidentsViewModel
import app.sentra.mobile.ui.theme.Anton
import app.sentra.mobile.ui.theme.Sentra
import app.sentra.mobile.ui.theme.SentraType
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

@Composable
fun MapScreen(viewModel: IncidentsViewModel, focusIncidentId: String?, onBack: () -> Unit, onOpenIncidents: () -> Unit) {
    val incidents by viewModel.incidents.collectAsStateWithLifecycle()
    val open = incidents.filter { it.stillAssigned && it.status.isOpen }
    var selected by remember { mutableStateOf(focusIncidentId) }
    var zoom by remember { mutableFloatStateOf(1f) }
    var pan by remember { mutableStateOf(Offset.Zero) }
    val text = rememberTextMeasurer()
    // Singura mișcare de pe ecran: pulsul farurilor de incident, ca pe harta 3D de pe web.
    val pulse by rememberInfiniteTransition(label = "beacon").animateFloat(
        initialValue = 0f, targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(1600, easing = FastOutSlowInEasing), RepeatMode.Restart), label = "pulse",
    )

    Column(Modifier.fillMaxSize().background(Sentra.Night)) {
        SentraTopBar(
            title = "Hartă",
            subtitle = if (open.isEmpty()) "Niciun incident deschis" else "${open.size} incident(e) deschise",
            navigation = { RoundIconButton(Icons.AutoMirrored.Filled.ArrowBack, "Înapoi", onBack) },
        )
        Box(Modifier.weight(1f).fillMaxWidth()) {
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
                    val stage = z.kind == "stage"
                    // Fără date de aglomerație pe telefon: zonele rămân neutre (nu verzi). Scenele, conturate în verde acid.
                    drawCircle(if (stage) Sentra.Green.copy(alpha = 0.08f) else Sentra.Surface2, r, c)
                    drawCircle(if (stage) Sentra.Green else Sentra.Edge2, r, c, style = Stroke(width = if (stage) 3f else 2f))
                    val t = text.measure(
                        z.short,
                        TextStyle(fontFamily = Anton, fontSize = 13.sp, color = if (stage) Sentra.Green else Sentra.Label2, letterSpacing = 0.04.em),
                    )
                    drawText(t, topLeft = c - Offset(t.size.width / 2f, t.size.height / 2f))
                }
                for (inc in open) {
                    val (la, lo) = inc.position() ?: continue
                    val c = screen(proj.point(la, lo))
                    val isSel = inc.id == selected
                    val core = if (isSel) 15f else 11f
                    drawCircle(Sentra.Red.copy(alpha = 0.45f * (1f - pulse)), core + 34f * pulse, c)
                    drawCircle(Sentra.Night, core + 4f, c)
                    drawCircle(Sentra.Red, core, c)
                    val tag = text.measure((inc.category?.label ?: "Incident").uppercase(), TextStyle(fontFamily = Anton, fontSize = 12.sp, color = Sentra.Night))
                    val tl = c + Offset(-tag.size.width / 2f - 8f, -core - tag.size.height - 14f)
                    drawRoundRect(Sentra.Red, tl, Size(tag.size.width + 16f, tag.size.height + 6f), CornerRadius(99f, 99f))
                    drawText(tag, topLeft = tl + Offset(8f, 3f))
                }
            }
            val sel = open.firstOrNull { it.id == selected }
            SentraCard(Modifier.align(Alignment.BottomCenter).fillMaxWidth().padding(12.dp), accent = if (sel != null) Sentra.Red else null) {
                if (sel != null) {
                    val zone = sel.zoneId?.let { DemoData.zoneById[it] }
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text((sel.category?.label ?: "Incident").uppercase(), style = SentraType.Title, color = Sentra.Label, modifier = Modifier.weight(1f))
                        StatusPill(sel.status.label, sel.status.color())
                    }
                    Text(zone?.name ?: "Zonă necunoscută", style = SentraType.BodySm, color = Sentra.Label2)
                    Text(sel.description, style = SentraType.Body, color = Sentra.Label)
                    PrimaryButton(
                        if (sel.status == IncidentStatus.ASSIGNED) "Accept / Refuz" else "Vezi incidentul",
                        onOpenIncidents, Modifier.fillMaxWidth().padding(top = 4.dp),
                    )
                } else {
                    Text(
                        if (open.isEmpty()) "Niciun incident deschis asignat ție. Harta e locală: merge fără internet."
                        else "Atinge un far roșu ca să vezi incidentul. Două degete: zoom și deplasare.",
                        style = SentraType.Body, color = Sentra.Label2,
                    )
                }
            }
        }
    }
}
