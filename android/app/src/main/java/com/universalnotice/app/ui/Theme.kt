package com.universalnotice.app.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

/** 品牌橙（与 brand/app-icon.svg 一致）。 */
val BrandOrange = Color(0xFFFF6900)

private val LightColors = lightColorScheme(
    primary = Color(0xFFFF6900),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFFFE8D6),
    onPrimaryContainer = Color(0xFF7A2E00),
    secondary = Color(0xFF5B534E),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFE8E0DA),
    onSecondaryContainer = Color(0xFF1E1A17),
    background = Color(0xFFF8FAFC),
    onBackground = Color(0xFF0F172A),
    surface = Color(0xFFFFFFFF),
    onSurface = Color(0xFF0F172A),
    surfaceVariant = Color(0xFFEEF2F7),
    onSurfaceVariant = Color(0xFF475569),
    outline = Color(0xFF94A3B8),
    error = Color(0xFFDC2626),
    onError = Color(0xFFFFFFFF)
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFFFF8A47),
    onPrimary = Color(0xFF2A1200),
    primaryContainer = Color(0xFF5A2A05),
    onPrimaryContainer = Color(0xFFFFDBC5),
    secondary = Color(0xFFB8AAA1),
    onSecondary = Color(0xFF1E1A17),
    secondaryContainer = Color(0xFF2E2621),
    onSecondaryContainer = Color(0xFFE8E0DA),
    background = Color(0xFF0F1419),
    onBackground = Color(0xFFE6EDF3),
    surface = Color(0xFF161B22),
    onSurface = Color(0xFFE6EDF3),
    surfaceVariant = Color(0xFF21262D),
    onSurfaceVariant = Color(0xFF9BA7B4),
    outline = Color(0xFF3D444D),
    error = Color(0xFFF87171),
    onError = Color(0xFF3B0A0A)
)

@Composable
fun UniversalNoticeTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    content: @Composable () -> Unit
) {
    MaterialTheme(
        colorScheme = if (darkTheme) DarkColors else LightColors,
        content = content
    )
}

/** 把 "#RRGGBB" 解析为 Compose Color；非法值返回 fallback（默认品牌橙）。 */
fun parseColorSafe(hex: String?, fallback: Color = BrandOrange): Color {
    if (hex.isNullOrBlank()) return fallback
    return try {
        Color(android.graphics.Color.parseColor(hex.trim()))
    } catch (_: Exception) {
        fallback
    }
}
