package io.github.krithikmohan.ventura

import com.intellij.ide.AppLifecycleListener
import com.intellij.ide.plugins.PluginManagerCore
import com.intellij.openapi.Disposable
import com.intellij.openapi.application.ApplicationManager
import com.intellij.openapi.components.Service
import com.intellij.openapi.diagnostic.Logger
import com.intellij.openapi.extensions.PluginId
import com.intellij.openapi.project.Project
import com.intellij.openapi.startup.ProjectActivity
import com.intellij.openapi.wm.WindowManager
import com.intellij.openapi.wm.ex.WindowManagerListener
import java.awt.*
import java.awt.event.*
import java.awt.geom.Ellipse2D
import java.awt.geom.Line2D
import java.beans.PropertyChangeListener
import java.util.WeakHashMap
import javax.swing.*
import javax.swing.border.Border
import javax.swing.border.EmptyBorder
import kotlin.math.floor
import kotlin.math.max

/**
 * Early application-level hook so the AWT container/window monitor starts as
 * soon as the IDE creates its application frame, well before ProjectActivity
 * and before project frames receive their first visible paint.
 */
class VenturaAppLifecycleListener : AppLifecycleListener {
    override fun appFrameCreated(commandLineArgs: List<String>) {
        VenturaWindowMonitor.getInstance()?.onTrigger("AppLifecycleListener.appFrameCreated")
    }

    override fun appStarted() {
        VenturaWindowMonitor.getInstance()?.onTrigger("AppLifecycleListener.appStarted")
    }
}

/**
 * Handles initial startup, additional project windows, and reopened windows
 * on Platform 262/263.
 */
class VenturaWindowManagerListener : WindowManagerListener {
    override fun onFramesChanged() {
        VenturaWindowMonitor.getInstance()?.onTrigger("WindowManagerListener.onFramesChanged")
    }
}

/**
 * Fallback post-startup entry point for dynamic plugin loads or IDEs where
 * frames already existed before application listeners fired.
 */
class VenturaTitleBarActivity : ProjectActivity {
    override suspend fun execute(project: Project) {
        val monitor = VenturaWindowMonitor.getInstance() ?: return
        monitor.ensureStarted("ProjectActivity.execute")
        SwingUtilities.invokeLater {
            val frame = WindowManager.getInstance().getFrame(project) ?: return@invokeLater
            monitor.inspectFrame(frame, "ProjectActivity.execute")
        }
    }
}

/**
 * Application-scoped monitor that listens for `TitleButtonsPanel` and header
 * components being added to any `JFrame` via AWT `CONTAINER_EVENT_MASK` and
 * `WINDOW_EVENT_MASK`. Runs synchronously on the EDT with O(1) class filtering
 * so existing controls are styled before their first visible paint whenever
 * possible, with zero polling, zero blocking, and zero window hiding.
 */
@Service(Service.Level.APP)
class VenturaWindowMonitor : Disposable {
    private val log = Logger.getInstance(VenturaWindowMonitor::class.java)
    private val toolkit = System.getProperty("awt.toolkit.name") ?: "unknown"
    private val pluginVersion = PluginManagerCore.getPlugin(PluginId.getId(PLUGIN_ID))?.version ?: FALLBACK_VERSION

    @Volatile
    private var started = false
    private val tracked = WeakHashMap<JFrame, InstallHandle>()
    private val firstSeenNs = WeakHashMap<JFrame, Long>()

    private val awtListener = AWTEventListener { event ->
        when (event) {
            is ContainerEvent -> if (event.id == ContainerEvent.COMPONENT_ADDED) {
                onComponentAdded(event)
            }
            is WindowEvent -> when (event.id) {
                WindowEvent.WINDOW_OPENED -> {
                    val frame = event.window as? JFrame ?: return@AWTEventListener
                    recordFirstSeen(frame)
                    inspectFrame(frame, "WindowEvent.WINDOW_OPENED")
                }
                WindowEvent.WINDOW_CLOSED -> {
                    val frame = event.window as? JFrame ?: return@AWTEventListener
                    releaseFrame(frame)
                }
            }
        }
    }

    fun onTrigger(source: String) {
        ensureStarted(source)
        if (SwingUtilities.isEventDispatchThread()) {
            scanOpenFrames(source)
        } else {
            SwingUtilities.invokeLater { scanOpenFrames(source) }
        }
    }

    fun ensureStarted(source: String) {
        if (started) return
        synchronized(this) {
            if (started) return
            started = true
        }
        val mask = AWTEvent.WINDOW_EVENT_MASK or AWTEvent.CONTAINER_EVENT_MASK
        Toolkit.getDefaultToolkit().addAWTEventListener(awtListener, mask)
        log.info(
            "Ventura Tokyo Night v$pluginVersion: early window monitor started via $source " +
                "(toolkit=$toolkit, idea=${System.getProperty("idea.version")}, " +
                "java=${System.getProperty("java.runtime.version")}, " +
                "onEdt=${SwingUtilities.isEventDispatchThread()}). " +
                "No JBR WindowDecorations API required; proceeding on $toolkit."
        )
    }

    private fun recordFirstSeen(frame: JFrame) {
        firstSeenNs.putIfAbsent(frame, System.nanoTime())
    }

    private fun scanOpenFrames(source: String) {
        for (window in Window.getWindows()) {
            val frame = window as? JFrame ?: continue
            if (frame.isDisplayable) {
                recordFirstSeen(frame)
                inspectFrame(frame, source)
            }
        }
    }

    private fun onComponentAdded(event: ContainerEvent) {
        val container = event.container ?: return
        val child = event.child ?: return
        val containerName = container.javaClass.name
        val childName = child.javaClass.name

        val relevant = containerName.contains("TitleButtonsPanel") ||
            VenturaInPlaceStyler.headerPriority(childName) > 0
        if (!relevant) return

        val window = SwingUtilities.getWindowAncestor(child)
            ?: SwingUtilities.getWindowAncestor(container)
        val frame = window as? JFrame ?: return
        recordFirstSeen(frame)

        // If already installed on this frame, let the parent's own ContainerListener
        // pick up newly added sibling buttons without re-scanning the entire window.
        val existing = tracked[frame]
        if (existing != null) {
            if (child is AbstractButton) {
                existing.tryAdoptButton(child)
            }
            return
        }

        val root: Container = if (containerName.contains("TitleButtonsPanel")) container else frame.rootPane
        inspectFrame(frame, "ContainerEvent.COMPONENT_ADDED(${child.javaClass.simpleName})", preferredRoot = root)
    }

    fun inspectFrame(frame: JFrame, source: String, preferredRoot: Container? = null) {
        if (!SwingUtilities.isEventDispatchThread()) {
            SwingUtilities.invokeLater { inspectFrame(frame, source, preferredRoot) }
            return
        }
        if (tracked.containsKey(frame) || frame.rootPane.getClientProperty(MARKER_KEY) == true) {
            return
        }

        val discoveryStartNs = System.nanoTime()
        val seenNs = firstSeenNs.getOrPut(frame) { discoveryStartNs }

        val headers = if (preferredRoot != null && VenturaInPlaceStyler.headerPriority(preferredRoot.javaClass.name) > 0) {
            listOf(preferredRoot as JComponent)
        } else {
            VenturaInPlaceStyler.collectHeaderComponents(frame.rootPane)
        }
        if (headers.isEmpty()) {
            if (source == "ProjectActivity.execute") {
                val rootSnapshot = VenturaInPlaceStyler.collectComponentSnapshot(frame.rootPane, maxDepth = 4, limit = 32)
                log.info(
                    "Ventura Tokyo Night v$pluginVersion: no integrated header component found " +
                        "(source=$source, toolkit=$toolkit, rootPane=${frame.rootPane.javaClass.name}, " +
                        "rootShowing=${frame.rootPane.isShowing}, rootComponents=$rootSnapshot). " +
                        "Leaving toolbar unchanged."
                )
            }
            return
        }

        var selectedHeader: JComponent? = null
        var selectedResult: ButtonScanResult? = null
        val scanDiagnostics = mutableListOf<String>()

        for (header in headers) {
            val scan = VenturaInPlaceStyler.scanWindowButtons(header)
            scanDiagnostics += "${header.javaClass.simpleName}(matched=${scan.matched.keys}, " +
                "candidates=${scan.candidates.size}, showing=${header.isShowing})"
            if (scan.hasRequiredButtons()) {
                selectedHeader = header
                selectedResult = scan
                break
            }
            if (selectedResult == null || scan.matched.size > selectedResult.matched.size) {
                selectedHeader = header
                selectedResult = scan
            }
        }

        val header = selectedHeader ?: return
        val scan = selectedResult ?: return
        if (!scan.hasRequiredButtons()) {
            if (source == "ProjectActivity.execute") {
                val candidateDump = scan.candidates.take(MAX_DIAGNOSTIC_BUTTONS).map { it.describe() }
                log.info(
                    "Ventura Tokyo Night v$pluginVersion: could not identify native window control buttons " +
                        "(source=$source, toolkit=$toolkit, headers=$scanDiagnostics, " +
                        "selectedHeader=${VenturaInPlaceStyler.describeHeader(header)}, " +
                        "matched=${scan.matched.mapValues { it.value.describeMatch() }}, " +
                        "totalCandidates=${scan.candidates.size}, candidates=$candidateDump). " +
                        "Leaving toolbar unchanged."
                )
            }
            return
        }

        val buttons = scan.matched.mapValues { it.value.button }
        val timing = FrameTiming(frameCreatedNs = seenNs, discoveryNs = discoveryStartNs)
        val handle = VenturaInPlaceStyler.install(
            frame = frame,
            buttons = buttons,
            timing = timing,
            onFirstPaint = { t ->
                val styledBeforePaint = t.styledNs <= t.firstPaintNs
                log.info(
                    "Ventura Tokyo Night v$pluginVersion: first paint observed " +
                        "(source=$source, styledBeforeFirstPaint=$styledBeforePaint, " +
                        "frameToDiscoveryMs=${fmtMs(t.discoveryNs - t.frameCreatedNs)}, " +
                        "discoveryToStyleMs=${fmtMs(t.styledNs - t.discoveryNs)}, " +
                        "styleToFirstPaintMs=${fmtMs(t.firstPaintNs - t.styledNs)}, " +
                        "frameToFirstPaintMs=${fmtMs(t.firstPaintNs - t.frameCreatedNs)})."
                )
            },
            onCleanup = {
                tracked.remove(frame)
                firstSeenNs.remove(frame)
                frame.rootPane.putClientProperty(MARKER_KEY, null)
            },
        )
        tracked[frame] = handle
        frame.rootPane.putClientProperty(MARKER_KEY, true)
        log.info(
            "Ventura Tokyo Night v$pluginVersion: customized ${buttons.keys} in-place " +
                "(source=$source, toolkit=$toolkit, onEdt=true, frameShowing=${frame.isShowing}, " +
                "discoveryToStyleMs=${fmtMs(timing.styledNs - timing.discoveryNs)}, " +
                "selectedHeader=${VenturaInPlaceStyler.describeHeader(header)}, " +
                "matches=${scan.matched.mapValues { it.value.describeMatch() }}, " +
                "duplicateMatches=${scan.duplicates.mapValues { e -> e.value.map { it.describeMatch() } }}, " +
                "${handle.alignInfo})."
        )
    }

    private fun releaseFrame(frame: JFrame) {
        val handle = tracked.remove(frame)
        firstSeenNs.remove(frame)
        handle?.dispose()
    }

    override fun dispose() {
        if (started) {
            Toolkit.getDefaultToolkit().removeAWTEventListener(awtListener)
            started = false
        }
        val handles = tracked.values.toList()
        tracked.clear()
        firstSeenNs.clear()
        handles.forEach { it.dispose() }
    }

    companion object {
        private const val PLUGIN_ID = "io.github.krithikmohan.ventura-tokyo-night"
        private const val FALLBACK_VERSION = "0.2.3-experimental"
        private const val MARKER_KEY = "ventura-tokyo-night-in-place"
        private const val MAX_DIAGNOSTIC_BUTTONS = 24

        fun getInstance(): VenturaWindowMonitor? {
            val app = ApplicationManager.getApplication() ?: return null
            if (app.isDisposed) return null
            return app.getService(VenturaWindowMonitor::class.java)
        }

        private fun fmtMs(nanos: Long): String = "%.2f".format(nanos / 1_000_000.0)
    }
}

internal enum class ControlRole(val slot: Int) {
    CLOSE(slot = 0),
    MINIMIZE(slot = 1),
    MAXIMIZE(slot = 2),
    RESTORE(slot = 2),
}

internal data class ButtonMatch(
    val button: AbstractButton,
    val role: ControlRole,
    val signal: String,
) {
    fun describeMatch(): String =
        "${button.javaClass.name}(parent=${button.parent?.javaClass?.simpleName}, visible=${button.isVisible}, signal=$signal)"
}

internal data class ButtonCandidate(
    val button: AbstractButton,
    val match: ButtonMatch?,
) {
    fun describe(): String =
        "${button.javaClass.name}(" +
            "parent=${button.parent?.javaClass?.simpleName}, " +
            "visible=${button.isVisible}, " +
            "size=${button.width}x${button.height}, " +
            "name=${button.name}, " +
            "a11y=${button.accessibleContext?.accessibleName}, " +
            "tip=${button.toolTipText}, " +
            "cmd=${button.actionCommand}, " +
            "icon=${button.icon}, " +
            "match=${match?.let { "${it.role}[${it.signal}]" } ?: "none"})"
}

internal class ButtonScanResult(
    val candidates: List<ButtonCandidate>,
    val matched: Map<ControlRole, ButtonMatch>,
    val duplicates: Map<ControlRole, List<ButtonMatch>>,
) {
    fun distinctSlotCount(): Int = matched.keys.map { it.slot }.toSet().size

    fun hasRequiredButtons(): Boolean =
        matched.containsKey(ControlRole.CLOSE) && distinctSlotCount() >= 2
}

internal class FrameTiming(
    val frameCreatedNs: Long = System.nanoTime(),
    val discoveryNs: Long = frameCreatedNs,
    var styledNs: Long = 0L,
    var firstPaintNs: Long = 0L,
)

internal class InstallHandle(
    @Volatile var alignInfo: String,
    val state: GroupState,
    val specs: Map<AbstractButton, ButtonStyleSpec>,
    private val adoptButton: (AbstractButton) -> Boolean,
    private val onDispose: () -> Unit,
) {
    private var disposed = false

    fun tryAdoptButton(button: AbstractButton): Boolean =
        if (disposed) false else adoptButton(button)

    fun dispose() {
        if (disposed) return
        disposed = true
        onDispose()
    }
}

internal data class ButtonStyleSpec(
    val role: ControlRole,
    val icon: VenturaControlIcon,
    val border: Border,
    val dimension: Dimension,
    val leftPad: Int,
    val rightPad: Int,
)

internal object VenturaInPlaceStyler {
    private val GUARDED_PROPERTIES = setOf(
        AbstractButton.ICON_CHANGED_PROPERTY,
        AbstractButton.ROLLOVER_ICON_CHANGED_PROPERTY,
        AbstractButton.PRESSED_ICON_CHANGED_PROPERTY,
        AbstractButton.DISABLED_ICON_CHANGED_PROPERTY,
        AbstractButton.CONTENT_AREA_FILLED_CHANGED_PROPERTY,
        AbstractButton.BORDER_PAINTED_CHANGED_PROPERTY,
        AbstractButton.FOCUS_PAINTED_CHANGED_PROPERTY,
        "border",
        "opaque",
        "preferredSize",
        "minimumSize",
        "maximumSize",
        "UI",
    )

    fun headerPriority(clsName: String): Int = when {
        clsName.contains("TitleButtonsPanel") -> 1
        clsName.contains("ToolbarFrameHeader") -> 2
        clsName.contains("CustomHeader") -> 3
        clsName.contains("FrameHeader") && !clsName.contains("ToolWindow") -> 4
        clsName.contains("MainToolbar") && !clsName.contains("Action") && !clsName.contains("ComboBox") -> 5
        else -> 0
    }

    fun collectHeaderComponents(root: Container): List<JComponent> {
        val found = mutableListOf<Pair<Int, JComponent>>()
        fun walk(c: Container) {
            if (c is JComponent) {
                val prio = headerPriority(c.javaClass.name)
                if (prio > 0) {
                    found += prio to c
                }
            }
            for (child in c.components) {
                if (child is Container) {
                    walk(child)
                }
            }
        }
        walk(root)
        return found.sortedBy { it.first }.map { it.second }
    }

    fun describeHeader(c: JComponent): String =
        "${c.javaClass.name}(visible=${c.isVisible}, displayable=${c.isDisplayable}, " +
            "showing=${c.isShowing}, size=${c.width}x${c.height}, children=${c.componentCount})"

    fun collectComponentSnapshot(root: Container, maxDepth: Int, limit: Int): List<String> {
        val out = mutableListOf<String>()
        fun walk(c: Container, depth: Int) {
            if (out.size >= limit) return
            out += "${"  ".repeat(depth)}${c.javaClass.name}(children=${c.componentCount}, size=${c.width}x${c.height})"
            if (depth >= maxDepth) return
            for (child in c.components) {
                if (out.size >= limit) return
                if (child is Container) {
                    walk(child, depth + 1)
                }
            }
        }
        walk(root, 0)
        return out
    }

    fun classifyButton(button: AbstractButton): ButtonMatch? {
        val parts = linkedMapOf(
            "a11y" to button.accessibleContext?.accessibleName,
            "name" to button.name,
            "tip" to button.toolTipText,
            "cmd" to button.actionCommand,
            "icon" to button.icon?.toString(),
        ).filterValues { !it.isNullOrBlank() }

        for ((source, rawValue) in parts) {
            val value = rawValue!!.lowercase()
            // Check restore/unmaximize before maximize because "unmaximize" contains "maximize".
            val role = when {
                "close" in value -> ControlRole.CLOSE
                "minimize" in value || "iconify" in value -> ControlRole.MINIMIZE
                "restore" in value || "unmaximize" in value -> ControlRole.RESTORE
                "maximize" in value -> ControlRole.MAXIMIZE
                else -> null
            }
            if (role != null) {
                return ButtonMatch(button, role, "$source='$rawValue'")
            }
        }
        return null
    }

    fun scanWindowButtons(root: Container): ButtonScanResult {
        val candidates = mutableListOf<ButtonCandidate>()
        val matched = linkedMapOf<ControlRole, ButtonMatch>()
        val duplicates = linkedMapOf<ControlRole, MutableList<ButtonMatch>>()

        fun walk(c: Container) {
            for (child in c.components) {
                if (child is AbstractButton) {
                    val match = classifyButton(child)
                    candidates += ButtonCandidate(child, match)
                    if (match != null) {
                        if (!matched.containsKey(match.role)) {
                            matched[match.role] = match
                        } else {
                            duplicates.getOrPut(match.role) { mutableListOf() }.add(match)
                        }
                    }
                } else if (child is Container) {
                    walk(child)
                }
            }
        }
        walk(root)
        return ButtonScanResult(candidates, matched, duplicates)
    }

    /**
     * Installs Ventura icons, spacing, hover/focus listeners, visibility sync,
     * late-sibling adoption, and event-driven style protection on all matched
     * window control buttons, keeping MAXIMIZE and RESTORE as distinct
     * components in the same logical slot.
     */
    fun install(
        frame: JFrame,
        buttons: Map<ControlRole, AbstractButton>,
        allowUnshownAlignment: Boolean = false,
        timing: FrameTiming = FrameTiming(),
        onFirstPaint: (FrameTiming) -> Unit = {},
        onCleanup: () -> Unit = {},
    ): InstallHandle {
        val state = GroupState(
            frame = frame,
            hasDedicatedRestoreButton = buttons.containsKey(ControlRole.RESTORE),
            timing = timing,
            onFirstPaint = onFirstPaint,
        )
        val savedButtons = mutableListOf<SavedButton>()
        val specs = linkedMapOf<AbstractButton, ButtonStyleSpec>()
        val roleButtons = buttons.toMutableMap()

        val parent = buttons[ControlRole.CLOSE]?.parent as? JComponent
        val savedParentBorder: Border? = parent?.border
        var targetParentBorder: Border? = savedParentBorder

        val gap = VenturaConfig.CENTER_SPACING - VenturaConfig.HITBOX_WIDTH
        val halfGapLeft = gap / 2
        val halfGapRight = gap - halfGapLeft

        var disposed = false
        val applyingButtons = mutableSetOf<AbstractButton>()
        var applyingParent = false
        var alignInfo = "parent=null"

        fun allButtons(): List<AbstractButton> = specs.keys.toList()

        fun applyStyleSpec(btn: AbstractButton, spec: ButtonStyleSpec) {
            if (btn.icon !== spec.icon) btn.icon = spec.icon
            if (btn.rolloverIcon !== spec.icon) btn.rolloverIcon = spec.icon
            if (btn.pressedIcon !== spec.icon) btn.pressedIcon = spec.icon
            if (btn.disabledIcon !== spec.icon) btn.disabledIcon = spec.icon
            if (btn.isContentAreaFilled) btn.isContentAreaFilled = false
            if (btn.isBorderPainted) btn.isBorderPainted = false
            if (btn.isFocusPainted) btn.isFocusPainted = false
            if (btn.isOpaque) btn.isOpaque = false
            if (btn.border !== spec.border) btn.border = spec.border
            if (btn.preferredSize != spec.dimension) btn.preferredSize = spec.dimension
            if (btn.minimumSize != spec.dimension) btn.minimumSize = spec.dimension
            if (btn.maximumSize != spec.dimension) btn.maximumSize = spec.dimension
        }

        fun enforceStyle(btn: AbstractButton, spec: ButtonStyleSpec) {
            if (disposed || !applyingButtons.add(btn)) return
            try {
                applyStyleSpec(btn, spec)
            } finally {
                applyingButtons.remove(btn)
            }
        }

        fun enforceParentBorder() {
            if (disposed || parent == null || applyingParent) return
            val desired = targetParentBorder
            if (parent.border === desired) return
            applyingParent = true
            try {
                parent.border = desired
            } finally {
                applyingParent = false
            }
        }

        fun buildSpec(role: ControlRole, btn: AbstractButton): ButtonStyleSpec {
            val leftPad = if (role.slot == 0) 0 else halfGapLeft
            val rightPad = if (role.slot == 2) 0 else halfGapRight
            val buttonHeight = max(VenturaConfig.HITBOX_HEIGHT, btn.preferredSize?.height ?: 0)
            val dim = Dimension(VenturaConfig.HITBOX_WIDTH + leftPad + rightPad, buttonHeight)
            val border = EmptyBorder(0, leftPad, 0, rightPad)
            val icon = VenturaControlIcon(role, btn, state)
            return ButtonStyleSpec(role, icon, border, dim, leftPad, rightPad)
        }

        fun updateParentAlignment(force: Boolean) {
            if (disposed || parent == null) return
            val canMeasure = (parent.isShowing && frame.rootPane.isShowing) || allowUnshownAlignment
            val targetLeft = VenturaConfig.FIRST_BUTTON_CENTER - VenturaConfig.HITBOX_WIDTH / 2.0
            if (canMeasure) {
                try {
                    val pInFrame = SwingUtilities.convertPoint(parent, Point(0, 0), frame.rootPane)
                    val needed = targetLeft - pInFrame.x
                    val adjustLeft = if (needed >= 0.0) max(0, floor(needed).toInt()) else 0
                    val subPixelOffsetX = if (needed >= 0.0) needed - adjustLeft else 0.0
                    state.subPixelOffsetX = subPixelOffsetX
                    val base = savedParentBorder?.getBorderInsets(parent) ?: Insets(0, 0, 0, 0)
                    targetParentBorder = if (adjustLeft > 0) {
                        EmptyBorder(base.top, adjustLeft, base.bottom, base.right)
                    } else {
                        savedParentBorder
                    }
                    enforceParentBorder()
                    parent.doLayout()
                    val visibleCenters = listOf(ControlRole.CLOSE, ControlRole.MINIMIZE, ControlRole.MAXIMIZE, ControlRole.RESTORE)
                        .mapNotNull { role -> roleButtons[role]?.let { role to it } }
                        .filter { it.second.isVisible && it.second in specs }
                        .map { (role, btn) ->
                            val spec = specs[btn]!!
                            val btnInFrame = SwingUtilities.convertPoint(btn, Point(0, 0), frame.rootPane)
                            val cx = btnInFrame.x + spec.leftPad + VenturaConfig.HITBOX_WIDTH / 2.0 + state.subPixelOffsetX
                            "$role(x=${btnInFrame.x},y=${btnInFrame.y},w=${btn.width},h=${btn.height},cx=$cx)"
                        }
                    alignInfo = "parent=${parent.javaClass.name}(x=${pInFrame.x}, size=${parent.width}x${parent.height}, " +
                        "pref=${parent.preferredSize.width}x${parent.preferredSize.height}, " +
                        "adjustLeft=$adjustLeft, subPixelOffsetX=$subPixelOffsetX, visibleCenters=$visibleCenters)"
                } catch (t: Throwable) {
                    alignInfo = "parent=${parent.javaClass.name}(alignError=${t.message})"
                }
            } else if (force) {
                // Pre-paint default for left-docked TitleButtonsPanel so frame 0 already
                // lands on canonical centers; refined automatically on SHOWING_CHANGED.
                val adjustLeft = max(0, floor(targetLeft).toInt())
                state.subPixelOffsetX = targetLeft - adjustLeft
                val base = savedParentBorder?.getBorderInsets(parent) ?: Insets(0, 0, 0, 0)
                targetParentBorder = EmptyBorder(base.top, adjustLeft, base.bottom, base.right)
                enforceParentBorder()
                alignInfo = "parent=${parent.javaClass.name}(prePaint=true, adjustLeft=$adjustLeft, subPixelOffsetX=${state.subPixelOffsetX})"
            }
            parent.revalidate()
            parent.parent?.revalidate()
            parent.repaint()
        }

        val propertyListener = PropertyChangeListener { evt ->
            if (disposed) return@PropertyChangeListener
            val prop = evt.propertyName ?: return@PropertyChangeListener
            if (prop !in GUARDED_PROPERTIES) return@PropertyChangeListener
            val btn = evt.source as? AbstractButton ?: return@PropertyChangeListener
            val spec = specs[btn] ?: return@PropertyChangeListener
            if (btn in applyingButtons) return@PropertyChangeListener
            if (SwingUtilities.isEventDispatchThread()) {
                enforceStyle(btn, spec)
            } else {
                SwingUtilities.invokeLater { enforceStyle(btn, spec) }
            }
        }

        val parentUiListener = PropertyChangeListener { evt ->
            if (disposed || evt.propertyName != "UI") return@PropertyChangeListener
            if (SwingUtilities.isEventDispatchThread()) {
                enforceParentBorder()
            } else {
                SwingUtilities.invokeLater { enforceParentBorder() }
            }
        }

        val hoverAdapter = object : MouseAdapter() {
            override fun mouseEntered(e: MouseEvent) {
                state.hovered = true
                allButtons().forEach(Component::repaint)
            }

            override fun mouseExited(e: MouseEvent) {
                val target = e.source as? Component ?: return
                val pt = SwingUtilities.convertPoint(target, e.point, frame.rootPane)
                val stillInside = allButtons().any { btn ->
                    btn.isVisible && btn.contains(SwingUtilities.convertPoint(frame.rootPane, pt, btn))
                } || (parent != null && parent.isVisible && parent.contains(SwingUtilities.convertPoint(frame.rootPane, pt, parent)))
                if (!stillInside) {
                    state.hovered = false
                    allButtons().forEach(Component::repaint)
                }
            }

            override fun mousePressed(e: MouseEvent) {
                val btn = e.source as? AbstractButton ?: return
                if (SwingUtilities.isLeftMouseButton(e)) {
                    state.pressedButton = btn
                    btn.repaint()
                }
            }

            override fun mouseReleased(e: MouseEvent) {
                val prev = state.pressedButton
                state.pressedButton = null
                prev?.repaint()
            }
        }

        val visibilityListener = object : ComponentAdapter() {
            override fun componentHidden(e: ComponentEvent) {
                if (disposed) return
                val btn = e.component as? AbstractButton
                if (btn != null && state.pressedButton === btn) {
                    state.pressedButton = null
                }
                parent?.revalidate()
                parent?.repaint()
                allButtons().forEach(Component::repaint)
            }

            override fun componentShown(e: ComponentEvent) {
                if (disposed) return
                val btn = e.component as? AbstractButton
                if (btn != null) {
                    specs[btn]?.let { enforceStyle(btn, it) }
                }
                parent?.revalidate()
                parent?.repaint()
                allButtons().forEach(Component::repaint)
            }
        }

        fun styleButton(role: ControlRole, btn: AbstractButton): Boolean {
            if (disposed || btn in specs) return false
            roleButtons[role] = btn
            if (role == ControlRole.RESTORE) {
                state.hasDedicatedRestoreButton = true
            }
            savedButtons += SavedButton(
                button = btn,
                icon = btn.icon,
                rolloverIcon = btn.rolloverIcon,
                pressedIcon = btn.pressedIcon,
                disabledIcon = btn.disabledIcon,
                border = btn.border,
                preferredSize = btn.preferredSize,
                minimumSize = btn.minimumSize,
                maximumSize = btn.maximumSize,
                contentAreaFilled = btn.isContentAreaFilled,
                borderPainted = btn.isBorderPainted,
                focusPainted = btn.isFocusPainted,
                opaque = btn.isOpaque,
            )
            val spec = buildSpec(role, btn)
            specs[btn] = spec
            enforceStyle(btn, spec)
            btn.addPropertyChangeListener(propertyListener)
            btn.addMouseListener(hoverAdapter)
            btn.addComponentListener(visibilityListener)
            return true
        }

        val ordered = listOf(ControlRole.CLOSE, ControlRole.MINIMIZE, ControlRole.MAXIMIZE, ControlRole.RESTORE)
            .mapNotNull { role -> buttons[role]?.let { role to it } }
        for ((role, btn) in ordered) {
            styleButton(role, btn)
        }

        var parentContainerListener: ContainerListener? = null
        var parentHierarchyListener: HierarchyListener? = null

        val adoptButton: (AbstractButton) -> Boolean = adopt@{ btn ->
            if (disposed || btn in specs) return@adopt false
            val match = classifyButton(btn) ?: return@adopt false
            if (match.role in roleButtons && roleButtons[match.role] !== btn) return@adopt false
            val added = styleButton(match.role, btn)
            if (added) {
                updateParentAlignment(force = false)
            }
            added
        }

        if (parent != null) {
            parent.addMouseListener(hoverAdapter)
            parent.addPropertyChangeListener(parentUiListener)

            val cl = object : ContainerAdapter() {
                override fun componentAdded(e: ContainerEvent) {
                    val child = e.child as? AbstractButton ?: return
                    adoptButton(child)
                }
            }
            parentContainerListener = cl
            parent.addContainerListener(cl)

            val hl = HierarchyListener { e ->
                if (!disposed && (e.changeFlags and HierarchyEvent.SHOWING_CHANGED.toLong()) != 0L && parent.isShowing) {
                    updateParentAlignment(force = false)
                }
            }
            parentHierarchyListener = hl
            parent.addHierarchyListener(hl)

            updateParentAlignment(force = true)
        }

        timing.styledNs = System.nanoTime()

        val focusListener = object : WindowFocusListener {
            override fun windowGainedFocus(e: WindowEvent) {
                state.active = true
                allButtons().forEach(Component::repaint)
            }

            override fun windowLostFocus(e: WindowEvent) {
                state.active = false
                allButtons().forEach(Component::repaint)
            }
        }
        val stateListener = WindowStateListener {
            allButtons().forEach(Component::repaint)
        }
        frame.addWindowFocusListener(focusListener)
        frame.addWindowStateListener(stateListener)

        return InstallHandle(
            alignInfo = alignInfo,
            state = state,
            specs = specs,
            adoptButton = adoptButton,
        ) {
            disposed = true
            frame.removeWindowFocusListener(focusListener)
            frame.removeWindowStateListener(stateListener)
            if (parent != null) {
                parent.removeMouseListener(hoverAdapter)
                parent.removePropertyChangeListener(parentUiListener)
                parentContainerListener?.let { parent.removeContainerListener(it) }
                parentHierarchyListener?.let { parent.removeHierarchyListener(it) }
                parent.border = savedParentBorder
                parent.revalidate()
                parent.parent?.revalidate()
                parent.repaint()
            }
            for (s in savedButtons) {
                s.button.removePropertyChangeListener(propertyListener)
                s.button.removeMouseListener(hoverAdapter)
                s.button.removeComponentListener(visibilityListener)
                s.button.icon = s.icon
                s.button.rolloverIcon = s.rolloverIcon
                s.button.pressedIcon = s.pressedIcon
                s.button.disabledIcon = s.disabledIcon
                s.button.border = s.border
                s.button.preferredSize = s.preferredSize
                s.button.minimumSize = s.minimumSize
                s.button.maximumSize = s.maximumSize
                s.button.isContentAreaFilled = s.contentAreaFilled
                s.button.isBorderPainted = s.borderPainted
                s.button.isFocusPainted = s.focusPainted
                s.button.isOpaque = s.opaque
                s.button.repaint()
            }
            onCleanup()
        }
    }
}

internal class GroupState(
    val frame: JFrame,
    var hasDedicatedRestoreButton: Boolean = false,
    val timing: FrameTiming = FrameTiming(),
    private val onFirstPaint: (FrameTiming) -> Unit = {},
) {
    var active: Boolean = frame.isActive
    var hovered: Boolean = false
    var pressedButton: AbstractButton? = null
    var subPixelOffsetX: Double = 0.0
    private var firstPaintRecorded = false

    fun markPainted() {
        if (!firstPaintRecorded) {
            firstPaintRecorded = true
            timing.firstPaintNs = System.nanoTime()
            onFirstPaint(timing)
        }
    }
}

private data class SavedButton(
    val button: AbstractButton,
    val icon: Icon?,
    val rolloverIcon: Icon?,
    val pressedIcon: Icon?,
    val disabledIcon: Icon?,
    val border: Border?,
    val preferredSize: Dimension?,
    val minimumSize: Dimension?,
    val maximumSize: Dimension?,
    val contentAreaFilled: Boolean,
    val borderPainted: Boolean,
    val focusPainted: Boolean,
    val opaque: Boolean,
)

internal class VenturaControlIcon(
    private val role: ControlRole,
    private val button: AbstractButton,
    private val state: GroupState,
) : Icon {
    override fun getIconWidth(): Int = VenturaConfig.HITBOX_WIDTH
    override fun getIconHeight(): Int = VenturaConfig.HITBOX_HEIGHT

    override fun paintIcon(c: Component, g: Graphics, x: Int, y: Int) {
        state.markPainted()
        val g2 = g.create() as Graphics2D
        try {
            g2.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON)
            g2.setRenderingHint(RenderingHints.KEY_STROKE_CONTROL, RenderingHints.VALUE_STROKE_PURE)

            val cx = x + iconWidth / 2.0 + state.subPixelOffsetX
            val cy = y + iconHeight / 2.0
            val r = VenturaConfig.DIAMETER / 2.0

            val activeColor = when (role) {
                ControlRole.CLOSE -> VenturaConfig.COLOR_CLOSE
                ControlRole.MINIMIZE -> VenturaConfig.COLOR_MINIMIZE
                ControlRole.MAXIMIZE, ControlRole.RESTORE -> VenturaConfig.COLOR_MAXIMIZE
            }
            val fill = if (!state.active && VenturaConfig.INACTIVE_MUTED) {
                VenturaConfig.COLOR_INACTIVE
            } else {
                activeColor
            }
            val alpha = if (state.pressedButton === button || button.model.isPressed) {
                VenturaConfig.PRESSED_OPACITY
            } else {
                1.0f
            }
            g2.composite = AlphaComposite.getInstance(AlphaComposite.SRC_OVER, alpha)
            g2.color = fill
            g2.fill(Ellipse2D.Double(cx - r, cy - r, r * 2.0, r * 2.0))

            if (!VenturaConfig.SYMBOLS_ON_HOVER || state.hovered) {
                val maximized = (state.frame.extendedState and Frame.MAXIMIZED_BOTH) != 0
                drawSymbol(g2, cx, cy, maximized)
            }
        } finally {
            g2.dispose()
        }
    }

    private fun drawSymbol(g2: Graphics2D, cx: Double, cy: Double, maximized: Boolean) {
        val s = VenturaConfig.SYMBOL_SIZE.toDouble()
        val ox = cx - s / 2.0
        val oy = cy - s / 2.0
        val scale = s / 8.0
        g2.color = VenturaConfig.COLOR_SYMBOL
        g2.stroke = BasicStroke((1.3 * scale).toFloat(), BasicStroke.CAP_ROUND, BasicStroke.JOIN_ROUND)

        fun seg(x1: Double, y1: Double, x2: Double, y2: Double) {
            g2.draw(Line2D.Double(ox + x1 * scale, oy + y1 * scale, ox + x2 * scale, oy + y2 * scale))
        }

        fun drawRestore() {
            seg(1.0, 3.0, 3.0, 3.0); seg(3.0, 3.0, 3.0, 1.0)
            seg(5.0, 7.0, 5.0, 5.0); seg(5.0, 5.0, 7.0, 5.0)
        }

        fun drawMaximize() {
            seg(1.0, 4.0, 1.0, 1.0); seg(1.0, 1.0, 4.0, 1.0)
            seg(4.0, 7.0, 7.0, 7.0); seg(7.0, 7.0, 7.0, 4.0)
        }

        when (role) {
            ControlRole.CLOSE -> {
                seg(1.0, 1.0, 7.0, 7.0)
                seg(1.0, 7.0, 7.0, 1.0)
            }
            ControlRole.MINIMIZE -> seg(1.0, 4.0, 7.0, 4.0)
            ControlRole.RESTORE -> drawRestore()
            ControlRole.MAXIMIZE -> if (!state.hasDedicatedRestoreButton && maximized) {
                drawRestore()
            } else {
                drawMaximize()
            }
        }
    }
}
