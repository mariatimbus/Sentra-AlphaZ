@file:OptIn(androidx.compose.ui.text.ExperimentalTextApi::class)

package app.sentra.mobile.ui.theme

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import app.sentra.mobile.R
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.IncidentStatus
import app.sentra.mobile.data.model.Priority

/**
 * „The Festival After Dark” — același sistem ca centrul de comandă web (DESIGN.md, apps/web/src/theme.ts).
 * Doar noapte. Fiecare culoare de semnal are un singur sens: verde = live/confirmat, magenta = AI/simulare/mesh,
 * auriu = avertisment/în așteptare, roșu = critic/eroare. Necunoscutul are griul lui, niciodată verde.
 */
object Sentra {
    val Night = Color(0xFF050505)
    val Surface = Color(0xFF0C0D0C)
    val Surface2 = Color(0xFF161816)
    val Surface3 = Color(0xFF232523)
    val Edge = Color(0x17FFFFFF)
    val Edge2 = Color(0x24FFFFFF)
    val Label = Color(0xFFFFFFFF)
    val Label2 = Color(0xA8FFFFFF)
    val Label3 = Color(0x7AFFFFFF)
    val Green = Color(0xFF00FF00)
    val GreenHover = Color(0xFF56FF50)
    val Magenta = Color(0xFFE24CF8)
    val Gold = Color(0xFFFFC94D)
    val Red = Color(0xFFFF453A)
    val Unknown = Color(0xFF8B908B)
    val PriorityNormal = Color(0xFFE8ECE8)
    val PriorityLow = Color(0xFF8A8F8A)
}

/** Anton: înlocuitorul fontului de afiș al festivalului. Doar majuscule, doar nume, titluri și cifre. */
val Anton = FontFamily(Font(R.font.anton_regular, FontWeight.Normal))

/** Montserrat (variabil): tot textul de interfață. */
val Montserrat = FontFamily(
    listOf(400, 500, 600, 700).map { w ->
        Font(R.font.montserrat, FontWeight(w), variationSettings = FontVariation.Settings(FontVariation.weight(w)))
    },
)

/** JetBrains Mono: ore, coordonate, versiuni, seq — date, cu cifre tabulare. */
val JetBrainsMono = FontFamily(
    Font(R.font.jetbrains_mono, FontWeight.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(400))),
)

/** Scara tipografică din DESIGN.md, în sp, puțin mărită pentru telefonul ținut în mână. */
object SentraType {
    val Display = TextStyle(fontFamily = Anton, fontSize = 32.sp, lineHeight = 34.sp, letterSpacing = 0.01.em)
    val Headline = TextStyle(fontFamily = Anton, fontSize = 24.sp, lineHeight = 26.sp)
    val Title = TextStyle(fontFamily = Anton, fontSize = 16.sp, lineHeight = 18.sp, letterSpacing = 0.04.em)
    val Body = TextStyle(fontFamily = Montserrat, fontWeight = FontWeight.Medium, fontSize = 14.sp, lineHeight = 20.sp)
    val BodySm = TextStyle(fontFamily = Montserrat, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, lineHeight = 18.sp)
    val Label = TextStyle(fontFamily = Montserrat, fontWeight = FontWeight.Bold, fontSize = 11.sp, lineHeight = 13.sp, letterSpacing = 0.08.em)
    val Mono = TextStyle(fontFamily = JetBrainsMono, fontSize = 12.sp, lineHeight = 16.sp, fontFeatureSettings = "tnum")
}

private val Scheme = darkColorScheme(
    primary = Sentra.Green,
    onPrimary = Sentra.Night,
    primaryContainer = Sentra.Surface3,
    onPrimaryContainer = Sentra.Label,
    secondary = Sentra.Magenta,
    onSecondary = Sentra.Night,
    tertiary = Sentra.Gold,
    onTertiary = Sentra.Night,
    error = Sentra.Red,
    onError = Sentra.Night,
    background = Sentra.Night,
    onBackground = Sentra.Label,
    surface = Sentra.Night,
    onSurface = Sentra.Label,
    surfaceVariant = Sentra.Surface2,
    onSurfaceVariant = Sentra.Label2,
    surfaceContainerLowest = Sentra.Night,
    surfaceContainerLow = Sentra.Surface,
    surfaceContainer = Sentra.Surface,
    surfaceContainerHigh = Sentra.Surface2,
    surfaceContainerHighest = Sentra.Surface3,
    outline = Sentra.Edge2,
    outlineVariant = Sentra.Edge,
    inverseSurface = Sentra.Label,
    inverseOnSurface = Sentra.Night,
    scrim = Color(0xCC000000),
)

private val Type = Typography(
    displayLarge = SentraType.Display,
    displayMedium = SentraType.Display,
    displaySmall = SentraType.Headline,
    headlineLarge = SentraType.Headline,
    headlineMedium = SentraType.Headline,
    headlineSmall = SentraType.Title.copy(fontSize = 20.sp, lineHeight = 22.sp),
    titleLarge = SentraType.Title.copy(fontSize = 20.sp, lineHeight = 22.sp),
    titleMedium = SentraType.Title,
    titleSmall = SentraType.Title.copy(fontSize = 14.sp),
    bodyLarge = SentraType.Body,
    bodyMedium = SentraType.Body,
    bodySmall = SentraType.BodySm.copy(fontWeight = FontWeight.Medium, fontSize = 12.sp),
    labelLarge = SentraType.BodySm,
    labelMedium = SentraType.BodySm.copy(fontSize = 12.sp),
    labelSmall = SentraType.Label,
)

private val ShapeSet = Shapes(
    extraSmall = RoundedCornerShape(4.dp),
    small = RoundedCornerShape(8.dp),
    medium = RoundedCornerShape(12.dp),
    large = RoundedCornerShape(14.dp),
    extraLarge = RoundedCornerShape(14.dp),
)

/** Lumea e doar de noapte (DESIGN.md: „Don't introduce a blue or a light theme”). */
@Composable
fun SentraTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = Scheme, typography = Type, shapes = ShapeSet, content = content)
}

/** Aceleași culori de prioritate ca pe web (PRIORITY_COLOR). Pe fond plin, textul e negru. */
fun Priority.color(): Color = when (this) {
    Priority.CRITICAL -> Sentra.Red
    Priority.URGENT -> Sentra.Gold
    Priority.NORMAL -> Sentra.PriorityNormal
    Priority.LOW -> Sentra.PriorityLow
}

/** Starea incidentului, ca pe web: auriu = raportat/verificat, verde = asignat/acceptat/în lucru, roșu = escaladat, închis = gri. */
fun IncidentStatus.color(): Color = when (this) {
    IncidentStatus.REPORTED, IncidentStatus.REVIEWED -> Sentra.Gold
    IncidentStatus.ASSIGNED, IncidentStatus.ACKNOWLEDGED, IncidentStatus.IN_PROGRESS -> Sentra.Green
    IncidentStatus.ESCALATED -> Sentra.Red
    IncidentStatus.RESOLVED, IncidentStatus.CANCELLED -> Sentra.Label3
}

/** Livrare: auriu = încă pe telefon, alb = pe drum, verde = confirmat, roșu = eșuat/expirat. */
fun DeliveryState.color(hubPersisted: Boolean = false): Color = when (this) {
    DeliveryState.QUEUED -> Sentra.Gold
    DeliveryState.RELAYED -> if (hubPersisted) Sentra.Green else Sentra.Label2
    DeliveryState.DELIVERED, DeliveryState.READ -> Sentra.Green
    DeliveryState.FAILED, DeliveryState.EXPIRED -> Sentra.Red
}
