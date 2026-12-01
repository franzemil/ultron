package ai.derbie.panel

import android.content.Context
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.TextUtils
import android.util.Log
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Single-screen panel, same layout/palette as apps/mobile/mockup.html:
 * header (brand, status, dot, APAGAR, CONECTAR, LOG), red banner, three rows
 * of command cards, and the LOG panel that replaces the grid.
 */
class PanelView(
    context: Context,
    private val onCommand: (PanelCommand) -> Unit,
    private val onApagar: () -> Unit,
    private val onConectar: () -> Unit,
) : LinearLayout(context) {

    private lateinit var statusView: TextView
    private lateinit var dotView: TextView
    private lateinit var bannerView: TextView
    private lateinit var apagarButton: TextView
    private lateinit var connectButton: TextView
    private lateinit var logButton: TextView
    private lateinit var rowsView: LinearLayout
    private lateinit var logPanel: LinearLayout
    private lateinit var logBody: TextView
    private var simButton: TextView? = null

    private val commandButtons = LinkedHashMap<String, TextView>()
    private var logContent = ""
    private var logOpen = false
    private val logFile: File? = File(context.filesDir, "derbie.log")

    init {
        orientation = VERTICAL
        setBackgroundColor(Palette.BG)
        setPadding(dp(14), dp(12), dp(14), dp(12))

        addView(buildHeader())

        bannerView = TextView(context).apply {
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 10f)
            setTextColor(Palette.ERR)
            visibility = View.GONE
            setPadding(0, dp(4), 0, 0)
        }
        addView(bannerView, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))

        rowsView = buildRows()
        addView(rowsView, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f).apply { topMargin = dp(8) })

        logPanel = buildLogPanel()
        logPanel.visibility = View.GONE
        addView(logPanel, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f).apply { topMargin = dp(8) })

        setConnected(false)
    }

    // ---------------------------------------------------------------- header

    private fun buildHeader(): LinearLayout {
        val header = LinearLayout(context).apply {
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            minimumHeight = dp(46)
        }

        val brand = TextView(context).apply {
            text = "Derbie"
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 18f)
            setTextColor(Palette.TEXT)
            typeface = Typeface.DEFAULT_BOLD
        }
        header.addView(brand, LinearLayout.LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT))

        statusView = TextView(context).apply {
            text = "Conectando…"
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
            setTextColor(Palette.MUTED)
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
        }
        header.addView(statusView, LinearLayout.LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply {
            marginStart = dp(10)
        })

        dotView = TextView(context).apply {
            text = "●"
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 16f)
            setTextColor(Palette.DOT_OFF)
        }
        header.addView(dotView, LinearLayout.LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply {
            marginStart = dp(6)
        })

        apagarButton = textButton("APAGAR", 12f, Palette.SURFACE, Palette.MUTED, 9).apply {
            setOnClickListener { if (isEnabled) onApagar() }
        }
        header.addView(apagarButton, headerButtonParams(32))

        connectButton = textButton("CONECTAR", 12f, Palette.TEXT, Palette.INK, 9).apply {
            setOnClickListener { onConectar() }
        }
        header.addView(connectButton, headerButtonParams(32))

        logButton = textButton("LOG", 10f, Palette.SURFACE, Palette.MUTED, 9).apply {
            setOnClickListener { toggleLog() }
        }
        header.addView(logButton, headerButtonParams(28))

        return header
    }

    private fun headerButtonParams(heightDp: Int) =
        LinearLayout.LayoutParams(LayoutParams.WRAP_CONTENT, dp(heightDp)).apply { marginStart = dp(6) }

    // ------------------------------------------------------------------ rows

    private fun buildRows(): LinearLayout {
        val container = LinearLayout(context).apply { orientation = VERTICAL }
        ROW_SECTIONS.forEachIndexed { index, section ->
            val row = LinearLayout(context).apply {
                orientation = HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            val label = TextView(context).apply {
                text = section
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 10f)
                setTextColor(Palette.MUTED)
                typeface = Typeface.DEFAULT_BOLD
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(2), 0, dp(6), 0)
            }
            row.addView(label, LinearLayout.LayoutParams(dp(84), LayoutParams.MATCH_PARENT))

            val textSize = if (index == 0) 18f else 13f
            ROW_RANGES[index].forEach { i ->
                val command = COMMANDS[i]
                val card = textButton(command.label, textSize, Palette.SURFACE, Palette.TEXT, 13).apply {
                    setOnClickListener { if (isEnabled) onCommand(command) }
                }
                commandButtons[command.id] = card
                row.addView(card, LinearLayout.LayoutParams(0, LayoutParams.MATCH_PARENT, 1f).apply {
                    marginStart = dp(4)
                    marginEnd = dp(4)
                })
            }

            container.addView(row, LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f).apply {
                topMargin = dp(4)
                bottomMargin = dp(4)
            })
        }
        return container
    }

    // ------------------------------------------------------------------- log

    private fun buildLogPanel(): LinearLayout {
        val panel = LinearLayout(context).apply { orientation = VERTICAL }

        val head = LinearLayout(context).apply {
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val title = TextView(context).apply {
            text = "REGISTRO"
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 10f)
            setTextColor(Palette.MUTED)
            typeface = Typeface.DEFAULT_BOLD
        }
        head.addView(title, LinearLayout.LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))

        val clear = textButton("LIMPIAR", 10f, Palette.SURFACE, Palette.MUTED, 9).apply {
            setOnClickListener { clearLog() }
        }
        head.addView(clear, LinearLayout.LayoutParams(LayoutParams.WRAP_CONTENT, dp(28)).apply { marginStart = dp(6) })

        val close = textButton("CERRAR", 10f, Palette.SURFACE, Palette.MUTED, 9).apply {
            setOnClickListener { closeLog() }
        }
        head.addView(close, LinearLayout.LayoutParams(LayoutParams.WRAP_CONTENT, dp(28)).apply { marginStart = dp(6) })

        panel.addView(head, LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, dp(30)))

        logBody = TextView(context).apply {
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 10f)
            setTextColor(Palette.TEXT)
            typeface = Typeface.MONOSPACE
            setPadding(dp(10), dp(8), dp(10), dp(8))
            setTextIsSelectable(true)
        }
        val scroll = ScrollView(context).apply {
            setBackground(logBackground())
            addView(logBody, ViewGroup.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
            isFillViewport = true
        }
        panel.addView(scroll, LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f).apply { topMargin = dp(6) })

        return panel
    }

    fun appendLog(line: String) {
        val stamp = SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(Date())
        Log.d("Derbie", "$stamp  $line")
        // Mirrored to disk so `adb` can read it even with the phone locked.
        try {
            logFile?.appendText("$stamp  $line\n")
        } catch (_: Exception) {
        }
        logContent = "$stamp  $line\n$logContent"
        if (logContent.length > LOG_MAX) {
            logContent = logContent.substring(0, LOG_MAX)
        }
        logBody.text = logContent
    }

    fun clearLog() {
        logContent = ""
        logBody.text = ""
    }

    fun toggleLog() = if (logOpen) closeLog() else openLog()

    fun openLog() {
        logOpen = true
        rowsView.visibility = View.GONE
        logPanel.visibility = View.VISIBLE
        logButton.text = "CERRAR"
    }

    fun closeLog() {
        logOpen = false
        logPanel.visibility = View.GONE
        rowsView.visibility = View.VISIBLE
        logButton.text = "LOG"
    }

    // ----------------------------------------------------------------- state

    fun setStatus(text: String) {
        statusView.text = text
    }

    fun setConnected(connected: Boolean) {
        dotView.setTextColor(if (connected) Palette.OK else Palette.DOT_OFF)
        setCommandsEnabled(connected)
        apagarButton.isEnabled = connected
        apagarButton.isClickable = connected
        apagarButton.alpha = if (connected) 1f else 0.35f
        connectButton.visibility = if (connected) View.GONE else View.VISIBLE
    }

    fun setCommandsEnabled(enabled: Boolean) {
        commandButtons.values.forEach { button ->
            button.isEnabled = enabled
            button.isClickable = enabled
            button.alpha = if (enabled) 1f else 0.32f
        }
    }

    fun showBanner(text: String) {
        bannerView.text = text
        bannerView.visibility = View.VISIBLE
    }

    fun hideBanner() {
        bannerView.visibility = View.GONE
    }

    fun setConnectLabel(text: String) {
        connectButton.text = text
    }

    fun showConnect(show: Boolean) {
        connectButton.visibility = if (show) View.VISIBLE else View.GONE
    }

    fun addSimButton(onClick: () -> Unit) {
        val sim = textButton("SIM", 10f, Palette.SURFACE, Palette.OK, 9).apply {
            setOnClickListener { onClick() }
        }
        (getChildAt(0) as LinearLayout).addView(sim, headerButtonParams(28))
        simButton = sim
    }

    fun setSimLabel(text: String) {
        simButton?.text = text
    }

    // --------------------------------------------------------------- drawing

    private fun textButton(text: String, sizeSp: Float, bg: Int, fg: Int, radiusDp: Int): TextView =
        TextView(context).apply {
            this.text = text
            setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp)
            setTextColor(fg)
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            background = rounded(bg, radiusDp)
            setPadding(dp(12), 0, dp(12), 0)
            isClickable = true
            isFocusable = true
        }

    private fun rounded(color: Int, radiusDp: Int = 12): GradientDrawable =
        GradientDrawable().apply {
            setColor(color)
            cornerRadius = dp(radiusDp).toFloat()
        }

    private fun logBackground(): GradientDrawable =
        rounded(Palette.DARK, 10).apply {
            setStroke(1, Palette.SURFACE)
        }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private companion object {
        const val LOG_MAX = 1400
    }
}
