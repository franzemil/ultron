package ai.derbie.panel

/** One registry command, mirroring apps/mobile/build_aia.py. */
data class PanelCommand(val id: String, val label: String, val name: String)

val COMMANDS = listOf(
    PanelCommand("la", "LUZ ALTA", "Luz alta"),
    PanelCommand("lb", "LUZ BAJA", "Luz baja"),
    PanelCommand("lm", "LUZ MEDIA", "Luz media"),
    PanelCommand("gi", "GUIÑADOR IZQ", "Guiñador izquierdo"),
    PanelCommand("gd", "GUIÑADOR DER", "Guiñador derecho"),
    PanelCommand("p", "PARQUEO", "Parqueo"),
    PanelCommand("cp", "CANCELAR", "Cancelado"),
    PanelCommand("lpb", "LIMPIA BAJA", "Limpia parabrisas bajo"),
    PanelCommand("lpa", "LIMPIA ALTA", "Limpia parabrisas alto"),
    PanelCommand("a", "ARRANQUE", "Arranque"),
    PanelCommand("cc", "CIERRE", "Cierre centralizado"),
)

val ROW_SECTIONS = listOf("LUCES", "GUIÑADORES", "MOTOR Y OTROS")
val ROW_RANGES = listOf(0 until 3, 3 until 7, 7 until 11)

fun nameOf(id: String): String = when (id) {
    "off" -> "Todo apagado"
    else -> COMMANDS.firstOrNull { it.id == id }?.name ?: "desconocido"
}
