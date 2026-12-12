package app.sentra.mobile.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.ImageShader
import androidx.compose.ui.graphics.ShaderBrush
import androidx.compose.ui.graphics.TileMode
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.sentra.mobile.data.downlink.LinkHealth
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.ui.label
import app.sentra.mobile.ui.theme.Sentra
import app.sentra.mobile.ui.theme.SentraType
import app.sentra.mobile.ui.theme.color
import kotlin.random.Random

val Pill = RoundedCornerShape(999.dp)
val FieldShape = RoundedCornerShape(8.dp)
val RowShape = RoundedCornerShape(10.dp)
val CardShape = RoundedCornerShape(12.dp)

/** Granulația de film de pe site-ul festivalului: zgomot fin, 14%, blend overlay, peste toată interfața. */
fun Modifier.filmGrain(): Modifier = drawWithCache {
    val noise = grainTile()
    val brush = ShaderBrush(ImageShader(noise, TileMode.Repeated, TileMode.Repeated))
    onDrawWithContent {
        drawContent()
        drawRect(brush, alpha = 0.14f, blendMode = BlendMode.Overlay)
    }
}

private var grainCache: ImageBitmap? = null
private fun grainTile(): ImageBitmap = grainCache ?: run {
    val size = 160
    val rnd = Random(7)
    val px = IntArray(size * size) { val v = rnd.nextInt(256); (0xFF shl 24) or (v shl 16) or (v shl 8) or v }
    android.graphics.Bitmap.createBitmap(px, size, size, android.graphics.Bitmap.Config.ARGB_8888).asImageBitmap()
}.also { grainCache = it }

/**
 * Bara de sus, ca pe web: fond noapte, titlul în Anton majuscule, acțiunile ca butoane rotunde.
 * [brand] = marca SENTRA în verde acid (doar pe ecranul principal).
 */
@Composable
fun SentraTopBar(
    title: String,
    modifier: Modifier = Modifier,
    brand: Boolean = false,
    subtitle: String? = null,
    navigation: (@Composable () -> Unit)? = null,
    actions: @Composable RowScope.() -> Unit = {},
) {
    Surface(color = Sentra.Night, modifier = modifier.fillMaxWidth()) {
        Row(
            Modifier.windowInsetsPadding(WindowInsets.statusBars).height(60.dp).padding(horizontal = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (navigation != null) navigation() else Spacer(Modifier.width(8.dp))
            Column(Modifier.weight(1f).padding(horizontal = 6.dp)) {
                Text(
                    title.uppercase(),
                    style = if (brand) SentraType.Headline else SentraType.Title.copy(fontSize = 20.sp),
                    color = if (brand) Sentra.Green else Sentra.Label,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                if (subtitle != null) Text(subtitle, style = SentraType.BodySm.copy(fontSize = 11.sp), color = Sentra.Label2, maxLines = 1)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically, content = actions)
        }
    }
}

/** Buton rotund de 40dp (icon-button de pe web): fond surface, contur fin. */
@Composable
fun RoundIconButton(icon: ImageVector, description: String, onClick: () -> Unit, tint: Color = Sentra.Label, badge: Int = 0) {
    Box {
        IconButton(
            onClick = onClick,
            modifier = Modifier.size(40.dp).background(Sentra.Surface, CircleShape).border(1.dp, Sentra.Edge2, CircleShape),
        ) { Icon(icon, contentDescription = description, tint = tint, modifier = Modifier.size(20.dp)) }
        if (badge > 0) {
            Box(
                Modifier.align(Alignment.TopEnd).size(18.dp).background(Sentra.Red, CircleShape),
                contentAlignment = Alignment.Center,
            ) { Text("$badge", style = SentraType.Label.copy(letterSpacing = TextUnit.Unspecified), color = Sentra.Night) }
        }
    }
}

/**
 * Banda de stare de sub bara de sus — ticker-ul de pe web adaptat: verde când hub-ul e live, auriu când caută,
 * roșu când legătura e pierdută, gri când aplicația nu e configurată. Text negru pe fond plin (Black On Signal).
 */
@Composable
fun LinkBand(health: LinkHealth, text: String) {
    val bg = when (health) {
        LinkHealth.LIVE -> Sentra.Green
        LinkHealth.SEARCHING -> Sentra.Gold
        LinkHealth.LOST -> Sentra.Red
        LinkHealth.UNCONFIGURED -> Sentra.Unknown
    }
    val word = when (health) {
        LinkHealth.LIVE -> "LIVE"
        LinkHealth.SEARCHING -> "CAUT"
        LinkHealth.LOST -> "FĂRĂ LEGĂTURĂ"
        LinkHealth.UNCONFIGURED -> "NECONFIGURAT"
    }
    Row(
        Modifier.fillMaxWidth().background(bg).height(30.dp).padding(horizontal = 14.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text(word, style = SentraType.Label, color = Sentra.Night)
        Text(text.removePrefix("Downlink: ").uppercase(), style = SentraType.Label, color = Sentra.Night, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** Titlu de secțiune: Anton majuscule, 15sp, label-2. */
@Composable
fun SectionTitle(text: String, modifier: Modifier = Modifier, trailing: String? = null) {
    Row(modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(text.uppercase(), style = SentraType.Title, color = Sentra.Label2, modifier = Modifier.weight(1f))
        if (trailing != null) Text(trailing, style = SentraType.Mono, color = Sentra.Label3)
    }
}

/** Buton principal: verde acid, text negru, pilulă. */
@Composable
fun PrimaryButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true, icon: ImageVector? = null) {
    Button(
        onClick = onClick, enabled = enabled, modifier = modifier.height(44.dp), shape = Pill,
        colors = ButtonDefaults.buttonColors(
            containerColor = Sentra.Green, contentColor = Sentra.Night,
            disabledContainerColor = Sentra.Green.copy(alpha = 0.4f), disabledContentColor = Sentra.Night.copy(alpha = 0.7f),
        ),
        contentPadding = PaddingValues(horizontal = 18.dp),
    ) { ButtonContent(text, icon) }
}

/** Butonul de confirmare (Acknowledge pe web): alb, text negru. */
@Composable
fun AckButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true) {
    Button(
        onClick = onClick, enabled = enabled, modifier = modifier.height(44.dp), shape = Pill,
        colors = ButtonDefaults.buttonColors(containerColor = Sentra.Label, contentColor = Sentra.Night),
        contentPadding = PaddingValues(horizontal = 18.dp),
    ) { ButtonContent(text, null) }
}

/** Buton secundar: surface-2, contur edge-2. [tone] colorează textul și conturul (auriu pentru avertisment). */
@Composable
fun SecondaryButton(
    text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true,
    icon: ImageVector? = null, tone: Color? = null,
) {
    OutlinedButton(
        onClick = onClick, enabled = enabled, modifier = modifier.height(44.dp), shape = Pill,
        border = BorderStroke(1.dp, tone?.copy(alpha = 0.4f) ?: Sentra.Edge2),
        colors = ButtonDefaults.outlinedButtonColors(
            containerColor = if (tone == null) Sentra.Surface2 else Color.Transparent,
            contentColor = tone ?: Sentra.Label,
        ),
        contentPadding = PaddingValues(horizontal = 16.dp),
    ) { ButtonContent(text, icon) }
}

/** Butonul critic (SOS): roșu plin, text negru, Anton. */
@Composable
fun CriticalButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, icon: ImageVector? = null) {
    Button(
        onClick = onClick, modifier = modifier.height(52.dp), shape = Pill,
        colors = ButtonDefaults.buttonColors(containerColor = Sentra.Red, contentColor = Sentra.Night),
        contentPadding = PaddingValues(horizontal = 22.dp),
    ) {
        if (icon != null) { Icon(icon, null, Modifier.size(20.dp)); Spacer(Modifier.width(8.dp)) }
        Text(text.uppercase(), style = SentraType.Title.copy(fontSize = 20.sp))
    }
}

@Composable
private fun RowScope.ButtonContent(text: String, icon: ImageVector?) {
    if (icon != null) { Icon(icon, null, Modifier.size(18.dp)); Spacer(Modifier.width(8.dp)) }
    Text(text, style = SentraType.BodySm)
}

/** Chip (filtru): pilulă cu contur; selectat = alb plin, text negru. [dot] = punct de severitate în față. */
@Composable
fun SentraChip(text: String, selected: Boolean, onClick: () -> Unit, dot: Color? = null) {
    Surface(
        onClick = onClick,
        shape = Pill,
        color = if (selected) Sentra.Label else Color.Transparent,
        border = if (selected) null else BorderStroke(1.dp, Sentra.Edge2),
        modifier = Modifier.height(34.dp),
    ) {
        Row(Modifier.padding(horizontal = 13.dp), verticalAlignment = Alignment.CenterVertically) {
            if (dot != null) { Dot(dot); Spacer(Modifier.width(7.dp)) }
            Text(text, style = SentraType.BodySm, color = if (selected) Sentra.Night else Sentra.Label2)
        }
    }
}

@Composable
fun Dot(color: Color, size: Int = 8) {
    Box(Modifier.size(size.dp).background(color, CircleShape))
}

/** Pilula de severitate: fond plin în culoarea priorității, text negru Anton. */
@Composable
fun SeverityPill(priority: Priority) {
    Box(Modifier.background(priority.color(), Pill).padding(horizontal = 10.dp, vertical = 3.dp)) {
        Text(priority.label().uppercase(), style = SentraType.Title.copy(fontSize = 12.sp), color = Sentra.Night)
    }
}

/** Pilula de stare: conturată în culoarea semnalului la 40%; [solid] = fond plin cu text negru (escaladat). */
@Composable
fun StatusPill(text: String, color: Color, solid: Boolean = false) {
    Box(
        Modifier
            .then(if (solid) Modifier.background(color, Pill) else Modifier.border(1.dp, color.copy(alpha = 0.4f), Pill))
            .padding(horizontal = 9.dp, vertical = 3.dp),
    ) { Text(text.uppercase(), style = SentraType.Label, color = if (solid) Sentra.Night else color) }
}

/** Container plat (Flat Shell Rule): surface-2, contur fin; [accent] = tentă 6% și contur în culoarea semnalului. */
@Composable
fun SentraCard(modifier: Modifier = Modifier, accent: Color? = null, onClick: (() -> Unit)? = null, content: @Composable ColumnScope.() -> Unit) {
    val colors = CardDefaults.cardColors(containerColor = accent?.copy(alpha = 0.06f)?.compositeOver(Sentra.Surface2) ?: Sentra.Surface2)
    val border = BorderStroke(1.dp, accent ?: Sentra.Edge)
    val elevation = CardDefaults.cardElevation(0.dp, 0.dp, 0.dp, 0.dp, 0.dp, 0.dp)
    if (onClick != null) {
        Card(onClick = onClick, modifier = modifier, shape = CardShape, colors = colors, border = border, elevation = elevation) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp), content = content)
        }
    } else {
        Card(modifier = modifier, shape = CardShape, colors = colors, border = border, elevation = elevation) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp), content = content)
        }
    }
}

private fun Color.compositeOver(bg: Color): Color {
    val a = alpha
    return Color(red * a + bg.red * (1 - a), green * a + bg.green * (1 - a), blue * a + bg.blue * (1 - a), 1f)
}

/** Câmp de text: fond noapte, contur edge-2, colțuri 8dp, focus verde. */
@Composable
fun SentraTextField(
    value: String,
    onValueChange: (String) -> Unit,
    modifier: Modifier = Modifier,
    label: String? = null,
    placeholder: String? = null,
    singleLine: Boolean = false,
    minLines: Int = 1,
    maxLines: Int = if (singleLine) 1 else Int.MAX_VALUE,
    isError: Boolean = false,
    supporting: String? = null,
    visualTransformation: androidx.compose.ui.text.input.VisualTransformation = androidx.compose.ui.text.input.VisualTransformation.None,
    keyboardOptions: androidx.compose.foundation.text.KeyboardOptions = androidx.compose.foundation.text.KeyboardOptions.Default,
) {
    OutlinedTextField(
        value = value, onValueChange = onValueChange, modifier = modifier,
        label = label?.let { { Text(it, style = SentraType.BodySm) } },
        placeholder = placeholder?.let { { Text(it, style = SentraType.Body, color = Sentra.Label3) } },
        singleLine = singleLine, minLines = minLines, maxLines = maxLines, isError = isError,
        supportingText = supporting?.let { { Text(it, style = SentraType.BodySm) } },
        visualTransformation = visualTransformation, keyboardOptions = keyboardOptions,
        textStyle = SentraType.Body, shape = FieldShape,
        colors = OutlinedTextFieldDefaults.colors(
            focusedContainerColor = Sentra.Night, unfocusedContainerColor = Sentra.Night,
            focusedBorderColor = Sentra.Green, unfocusedBorderColor = Sentra.Edge2,
            focusedLabelColor = Sentra.Green, unfocusedLabelColor = Sentra.Label2,
            cursorColor = Sentra.Green, errorBorderColor = Sentra.Red, errorLabelColor = Sentra.Red,
        ),
    )
}

/** O oră sau o valoare de date, în mono cu cifre tabulare (Data Is Mono Rule). */
@Composable
fun MonoText(text: String, color: Color = Sentra.Label3, style: TextStyle = SentraType.Mono) {
    Text(text, style = style, color = color, maxLines = 1)
}

/** Marcajul de simulare: magenta, doar pentru date sintetice. */
@Composable
fun SimBadge() {
    Box(Modifier.border(1.dp, Sentra.Magenta.copy(alpha = 0.5f), Pill).padding(horizontal = 7.dp, vertical = 2.dp)) {
        Text("SIM", style = SentraType.Label, color = Sentra.Magenta)
    }
}
