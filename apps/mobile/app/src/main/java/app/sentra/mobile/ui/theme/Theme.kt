package app.sentra.mobile.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import app.sentra.mobile.data.model.Priority

private val Light = lightColorScheme(
    primary = Color(0xFF1F4E79),
    secondary = Color(0xFF4A6572),
    error = Color(0xFFB3261E),
)
private val Dark = darkColorScheme(
    primary = Color(0xFF9CC3E8),
    secondary = Color(0xFFB0C4CE),
    error = Color(0xFFF2B8B5),
)

@Composable
fun SentraTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = if (isSystemInDarkTheme()) Dark else Light, content = content)
}

/** Culorile priorităților: critical/urgent trebuie să iasă vizual în evidență (spec 3.3). */
fun Priority.color(): Color = when (this) {
    Priority.CRITICAL -> Color(0xFFC62828)
    Priority.URGENT -> Color(0xFFEF6C00)
    Priority.NORMAL -> Color(0xFF607D8B)
    Priority.LOW -> Color(0xFF9E9E9E)
}
