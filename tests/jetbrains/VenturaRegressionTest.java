import io.github.krithikmohan.ventura.ButtonScanResult;
import io.github.krithikmohan.ventura.ControlRole;
import io.github.krithikmohan.ventura.FrameTiming;
import io.github.krithikmohan.ventura.InstallHandle;
import io.github.krithikmohan.ventura.VenturaConfig;
import io.github.krithikmohan.ventura.VenturaInPlaceStyler;

import javax.swing.AbstractButton;
import javax.swing.BorderFactory;
import javax.swing.Icon;
import javax.swing.JButton;
import javax.swing.JFrame;
import javax.swing.JPanel;
import javax.swing.SwingUtilities;
import javax.swing.border.Border;
import javax.swing.plaf.basic.BasicButtonUI;
import java.awt.BorderLayout;
import java.awt.Color;
import java.awt.Component;
import java.awt.Dimension;
import java.awt.FlowLayout;
import java.awt.Graphics;
import java.awt.Graphics2D;
import java.awt.GraphicsEnvironment;
import java.awt.Point;
import java.awt.event.ComponentEvent;
import java.awt.event.MouseAdapter;
import java.awt.event.MouseEvent;
import java.awt.image.BufferedImage;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/**
 * Permanent Swing regression suite for the Ventura Tokyo Night JetBrains plugin.
 *
 * Run against compiled plugin classes using the local IDE's bundled JBR:
 *   JBR=/path/to/pycharm/jbr
 *   CP=generated/jetbrains-plugin/build/classes/kotlin/main:/path/to/kotlin-stdlib.jar:tests/jetbrains
 *   "$JBR/bin/javac" -cp "$CP" -d /tmp/ventura-jb-tests tests/jetbrains/VenturaRegressionTest.java
 *   "$JBR/bin/java" -cp "$CP:/tmp/ventura-jb-tests" VenturaRegressionTest
 */
public class VenturaRegressionTest {
    private static int passed = 0;

    @FunctionalInterface
    private interface ThrowingRunnable { void run() throws Exception; }

    private static final class DummyIcon implements Icon {
        private final String id;
        DummyIcon(String id) { this.id = id; }
        @Override public void paintIcon(Component c, Graphics g, int x, int y) {}
        @Override public int getIconWidth() { return 16; }
        @Override public int getIconHeight() { return 16; }
        @Override public String toString() { return "DummyIcon(" + id + ")"; }
    }

    /** Simulates PyCharm's LinuxFrameButton: extends JButton and calls setIcon on hover/press/updateUI. */
    private static final class FakeLinuxFrameButton extends JButton {
        final Icon defaultIcon;
        final Icon hoverIcon;
        final Icon pressedIcon;
        final AtomicInteger nativeMouseEvents = new AtomicInteger();
        final AtomicInteger iconChangeNotifications = new AtomicInteger();
        boolean hovered = false;
        boolean pressed = false;

        FakeLinuxFrameButton(String a11y, Icon def, Icon hover, Icon press) {
            super(def);
            this.defaultIcon = def;
            this.hoverIcon = hover;
            this.pressedIcon = press;
            getAccessibleContext().setAccessibleName(a11y);
            setToolTipText(a11y);
            setOpaque(false);
            setBorder(BorderFactory.createEmptyBorder(1, 1, 1, 1));
            setPreferredSize(new Dimension(40, 40));
            setMinimumSize(new Dimension(40, 40));
            setMaximumSize(new Dimension(40, 40));
            addMouseListener(new MouseAdapter() {
                @Override public void mouseEntered(MouseEvent e) {
                    nativeMouseEvents.incrementAndGet();
                    hovered = true;
                    updateStyle();
                }
                @Override public void mouseExited(MouseEvent e) {
                    nativeMouseEvents.incrementAndGet();
                    hovered = false;
                    updateStyle();
                }
                @Override public void mousePressed(MouseEvent e) {
                    nativeMouseEvents.incrementAndGet();
                    pressed = true;
                    updateStyle();
                }
                @Override public void mouseReleased(MouseEvent e) {
                    nativeMouseEvents.incrementAndGet();
                    pressed = false;
                    updateStyle();
                }
            });
            addPropertyChangeListener(ICON_CHANGED_PROPERTY, evt -> iconChangeNotifications.incrementAndGet());
        }

        void updateStyle() {
            setIcon(defaultIcon);
            setIcon(pressed ? pressedIcon : (hovered ? hoverIcon : defaultIcon));
        }

        @Override public void updateUI() {
            setUI(new BasicButtonUI());
            setBorder(null);
            if (defaultIcon != null) {
                updateStyle();
            }
        }
    }

    private static final class Fixture {
        final JFrame frame;
        final JPanel header;
        final JPanel titleButtons;
        final JPanel adjacentToolbar;
        final FakeLinuxFrameButton closeBtn;
        final FakeLinuxFrameButton minBtn;
        final FakeLinuxFrameButton maxBtn;
        final FakeLinuxFrameButton restoreBtn;
        final Border initialParentBorder;

        Fixture(boolean includeRestoreInitially) {
            frame = new JFrame("Test");
            header = new JPanel(new BorderLayout());
            titleButtons = new JPanel(new FlowLayout(FlowLayout.LEADING, 0, 0));
            initialParentBorder = BorderFactory.createEmptyBorder(0, 0, 0, 0);
            titleButtons.setBorder(initialParentBorder);

            closeBtn = new FakeLinuxFrameButton("Close", new DummyIcon("close"), new DummyIcon("close-h"), new DummyIcon("close-p"));
            minBtn = new FakeLinuxFrameButton("Minimize", new DummyIcon("min"), new DummyIcon("min-h"), new DummyIcon("min-p"));
            maxBtn = new FakeLinuxFrameButton("Maximize", new DummyIcon("max"), new DummyIcon("max-h"), new DummyIcon("max-p"));
            restoreBtn = new FakeLinuxFrameButton("Restore", new DummyIcon("res"), new DummyIcon("res-h"), new DummyIcon("res-p"));

            maxBtn.setVisible(false);
            restoreBtn.setVisible(true);

            titleButtons.add(closeBtn);
            titleButtons.add(minBtn);
            titleButtons.add(maxBtn);
            if (includeRestoreInitially) {
                titleButtons.add(restoreBtn);
            }

            adjacentToolbar = new JPanel();
            adjacentToolbar.setPreferredSize(new Dimension(200, 40));

            header.add(titleButtons, BorderLayout.WEST);
            header.add(adjacentToolbar, BorderLayout.CENTER);
            frame.setContentPane(header);
            frame.setSize(400, 100);
            frame.doLayout();
            header.doLayout();
            titleButtons.doLayout();
        }

        Map<ControlRole, AbstractButton> scanAndAssertRoles(int expectedRoles, int expectedSlots) {
            ButtonScanResult scan = VenturaInPlaceStyler.INSTANCE.scanWindowButtons(titleButtons);
            assertEq(expectedRoles, scan.getMatched().size(), "Unexpected matched role count");
            assertEq(0, scan.getDuplicates().size(), "RESTORE must not be discarded as a duplicate of MAXIMIZE");
            assertTrue(scan.hasRequiredButtons(), "Scan must satisfy required buttons");
            assertEq(expectedSlots, scan.distinctSlotCount(), "Unexpected logical slot count");
            Map<ControlRole, AbstractButton> map = new LinkedHashMap<>();
            scan.getMatched().forEach((role, match) -> map.put(role, match.getButton()));
            return map;
        }
    }

    private static void assertTrue(boolean cond, String msg) {
        if (!cond) throw new AssertionError("FAIL: " + msg);
    }

    private static void assertEq(Object expected, Object actual, String msg) {
        if (expected == null ? actual != null : !expected.equals(actual)) {
            throw new AssertionError("FAIL: " + msg + " (expected=" + expected + ", actual=" + actual + ")");
        }
    }

    private static void assertClose(double expected, double actual, double eps, String msg) {
        if (Math.abs(expected - actual) > eps) {
            throw new AssertionError("FAIL: " + msg + " (expected=" + expected + ", actual=" + actual + ")");
        }
    }

    private static void dispatchMouse(Component target, int id, int x, int y) {
        MouseEvent ev = new MouseEvent(
            target, id, System.currentTimeMillis(),
            id == MouseEvent.MOUSE_PRESSED || id == MouseEvent.MOUSE_RELEASED ? MouseEvent.BUTTON1_DOWN_MASK : 0,
            x, y, id == MouseEvent.MOUSE_PRESSED || id == MouseEvent.MOUSE_RELEASED ? 1 : 0,
            false, id == MouseEvent.MOUSE_PRESSED || id == MouseEvent.MOUSE_RELEASED ? MouseEvent.BUTTON1 : MouseEvent.NOBUTTON
        );
        target.dispatchEvent(ev);
    }

    private static void runTest(String name, ThrowingRunnable r) {
        try {
            r.run();
            passed++;
            System.out.println("PASS: " + name);
        } catch (Throwable t) {
            System.err.println("FAIL: " + name);
            t.printStackTrace(System.err);
            System.exit(1);
        }
    }

    private static double centerXInFrame(Fixture f, InstallHandle handle, AbstractButton btn) {
        Point p = SwingUtilities.convertPoint(btn, new Point(0, 0), f.frame.getRootPane());
        int leftPad = handle.getSpecs().get(btn).getLeftPad();
        return p.x + leftPad + VenturaConfig.HITBOX_WIDTH / 2.0 + handle.getState().getSubPixelOffsetX();
    }

    private static BufferedImage paintIcon(AbstractButton btn) {
        BufferedImage img = new BufferedImage(20, 20, BufferedImage.TYPE_INT_ARGB);
        Graphics2D g = img.createGraphics();
        btn.getIcon().paintIcon(btn, g, 0, 0);
        g.dispose();
        return img;
    }

    private static void testSeparateMaxAndRestoreAndGeometry() {
        Fixture f = new Fixture(true);
        assertEq(120, f.titleButtons.getPreferredSize().width, "Pre-style TitleButtonsPanel width should be 120");
        assertEq(40, f.titleButtons.getPreferredSize().height, "Pre-style TitleButtonsPanel height should be 40");

        Map<ControlRole, AbstractButton> map = f.scanAndAssertRoles(4, 3);
        InstallHandle handle = VenturaInPlaceStyler.INSTANCE.install(
            f.frame, map, true, new FrameTiming(), t -> kotlin.Unit.INSTANCE, () -> kotlin.Unit.INSTANCE
        );
        try {
            Icon maxIcon = f.maxBtn.getIcon();
            Icon resIcon = f.restoreBtn.getIcon();
            assertTrue(maxIcon != f.maxBtn.defaultIcon, "Hidden MAXIMIZE must receive Ventura icon");
            assertTrue(resIcon != f.restoreBtn.defaultIcon, "Visible RESTORE must receive Ventura icon");
            assertTrue(maxIcon != resIcon, "MAXIMIZE and RESTORE must have distinct icon instances");

            assertTrue(!f.maxBtn.isVisible(), "MAXIMIZE must stay hidden");
            assertTrue(f.restoreBtn.isVisible(), "RESTORE must stay visible");

            f.header.doLayout();
            f.titleButtons.doLayout();

            assertEq(80, f.titleButtons.getPreferredSize().width, "Post-style width must exclude hidden 4th button");
            assertEq(40, f.titleButtons.getPreferredSize().height, "Post-style height must match header height 40");
            assertEq(80, f.adjacentToolbar.getX(), "Adjacent toolbar must start right after 80px TitleButtonsPanel");

            assertClose(20.5, centerXInFrame(f, handle, f.closeBtn), 0.001, "CLOSE center X");
            assertClose(45.5, centerXInFrame(f, handle, f.minBtn), 0.001, "MINIMIZE center X");
            assertClose(70.5, centerXInFrame(f, handle, f.restoreBtn), 0.001, "RESTORE center X");

            // Inactive color when frame is unfocused.
            BufferedImage imgInactive = paintIcon(f.minBtn);
            assertEq(VenturaConfig.INSTANCE.getCOLOR_INACTIVE().getRGB(), new Color(imgInactive.getRGB(10, 10), true).getRGB(), "Inactive circle color");

            // Active color & exact +0.5 sub-pixel edge alignment.
            handle.getState().setActive(true);
            BufferedImage imgActive = paintIcon(f.minBtn);
            assertEq(VenturaConfig.INSTANCE.getCOLOR_MINIMIZE().getRGB(), new Color(imgActive.getRGB(10, 10), true).getRGB(), "Active minimize circle color");
            assertEq(0, (imgActive.getRGB(3, 10) >>> 24) & 0xff, "Sub-pixel left edge x=3 must be clear");
            assertTrue(((imgActive.getRGB(16, 10) >>> 24) & 0xff) > 0, "Sub-pixel right edge x=16 must be painted");

            // Pressed state reduces alpha according to PRESSED_OPACITY.
            handle.getState().setPressedButton(f.minBtn);
            BufferedImage imgPressed = paintIcon(f.minBtn);
            int pressedAlpha = (imgPressed.getRGB(10, 10) >>> 24) & 0xff;
            assertTrue(pressedAlpha > 0 && pressedAlpha < 230, "Pressed state must reduce opacity, got alpha=" + pressedAlpha);
        } finally {
            handle.dispose();
        }
    }

    private static void testIconOverwriteAndReentrancyAndUpdateUI() {
        Fixture f = new Fixture(true);
        Map<ControlRole, AbstractButton> map = f.scanAndAssertRoles(4, 3);
        InstallHandle handle = VenturaInPlaceStyler.INSTANCE.install(
            f.frame, map, true, new FrameTiming(), t -> kotlin.Unit.INSTANCE, () -> kotlin.Unit.INSTANCE
        );
        try {
            Icon closeVentura = f.closeBtn.getIcon();
            Icon minVentura = f.minBtn.getIcon();
            Icon maxVentura = f.maxBtn.getIcon();
            Icon resVentura = f.restoreBtn.getIcon();

            int beforeCount = f.closeBtn.iconChangeNotifications.get();
            dispatchMouse(f.closeBtn, MouseEvent.MOUSE_ENTERED, 5, 5);
            dispatchMouse(f.closeBtn, MouseEvent.MOUSE_PRESSED, 5, 5);
            dispatchMouse(f.closeBtn, MouseEvent.MOUSE_RELEASED, 5, 5);
            dispatchMouse(f.closeBtn, MouseEvent.MOUSE_EXITED, -5, -5);

            assertEq(4, f.closeBtn.nativeMouseEvents.get(), "Native mouse listener must remain intact and fire");
            assertEq(closeVentura, f.closeBtn.getIcon(), "CLOSE Ventura icon must survive hover/press/release");
            int delta = f.closeBtn.iconChangeNotifications.get() - beforeCount;
            assertTrue(delta > 0 && delta <= 20, "Property-change notifications must be bounded (no loop), delta=" + delta);

            f.minBtn.setIcon(new DummyIcon("overwrite-min"));
            f.minBtn.setRolloverIcon(new DummyIcon("overwrite-roll"));
            f.minBtn.setPressedIcon(new DummyIcon("overwrite-press"));
            f.minBtn.setDisabledIcon(new DummyIcon("overwrite-dis"));
            f.minBtn.setOpaque(true);
            f.minBtn.setBorder(BorderFactory.createLineBorder(Color.RED));
            f.minBtn.setPreferredSize(new Dimension(40, 40));
            f.minBtn.updateUI();

            assertEq(minVentura, f.minBtn.getIcon(), "MINIMIZE icon must survive updateUI and direct overwrites");
            assertEq(minVentura, f.minBtn.getRolloverIcon(), "MINIMIZE rolloverIcon must stay protected");
            assertEq(minVentura, f.minBtn.getPressedIcon(), "MINIMIZE pressedIcon must stay protected");
            assertEq(minVentura, f.minBtn.getDisabledIcon(), "MINIMIZE disabledIcon must stay protected");
            assertTrue(!f.minBtn.isOpaque(), "MINIMIZE opaque must stay false");
            assertEq(new Dimension(25, 40), f.minBtn.getPreferredSize(), "MINIMIZE preferredSize must stay protected");

            f.restoreBtn.updateUI();
            f.maxBtn.updateUI();
            assertEq(resVentura, f.restoreBtn.getIcon(), "RESTORE icon must survive updateUI");
            assertEq(maxVentura, f.maxBtn.getIcon(), "Hidden MAXIMIZE icon must survive updateUI");
        } finally {
            handle.dispose();
        }
    }

    private static void testGroupHoverBehavior() {
        Fixture f = new Fixture(true);
        Map<ControlRole, AbstractButton> map = f.scanAndAssertRoles(4, 3);
        InstallHandle handle = VenturaInPlaceStyler.INSTANCE.install(
            f.frame, map, true, new FrameTiming(), t -> kotlin.Unit.INSTANCE, () -> kotlin.Unit.INSTANCE
        );
        try {
            f.header.doLayout();
            f.titleButtons.doLayout();

            assertTrue(!handle.getState().getHovered(), "Initially not hovered");
            dispatchMouse(f.closeBtn, MouseEvent.MOUSE_ENTERED, 5, 5);
            assertTrue(handle.getState().getHovered(), "Entering CLOSE sets group hovered");

            dispatchMouse(f.closeBtn, MouseEvent.MOUSE_EXITED, 25, 10);
            assertTrue(handle.getState().getHovered(), "Moving CLOSE -> MINIMIZE keeps group hovered");

            dispatchMouse(f.restoreBtn, MouseEvent.MOUSE_EXITED, -5, 10);
            assertTrue(handle.getState().getHovered(), "Moving RESTORE -> MINIMIZE keeps group hovered");

            dispatchMouse(f.restoreBtn, MouseEvent.MOUSE_EXITED, 200, 10);
            assertTrue(!handle.getState().getHovered(), "Leaving button group clears hovered");
        } finally {
            handle.dispose();
        }
    }

    private static void testVisibilityTransition() {
        Fixture f = new Fixture(true);
        Map<ControlRole, AbstractButton> map = f.scanAndAssertRoles(4, 3);
        InstallHandle handle = VenturaInPlaceStyler.INSTANCE.install(
            f.frame, map, true, new FrameTiming(), t -> kotlin.Unit.INSTANCE, () -> kotlin.Unit.INSTANCE
        );
        try {
            f.header.doLayout();
            f.titleButtons.doLayout();
            assertClose(70.5, centerXInFrame(f, handle, f.restoreBtn), 0.001, "Initial RESTORE center X");

            dispatchMouse(f.restoreBtn, MouseEvent.MOUSE_PRESSED, 5, 5);
            assertEq(f.restoreBtn, handle.getState().getPressedButton(), "Pressed button tracked");

            f.restoreBtn.setVisible(false);
            f.maxBtn.setVisible(true);
            f.restoreBtn.dispatchEvent(new ComponentEvent(f.restoreBtn, ComponentEvent.COMPONENT_HIDDEN));
            f.maxBtn.dispatchEvent(new ComponentEvent(f.maxBtn, ComponentEvent.COMPONENT_SHOWN));
            f.header.doLayout();
            f.titleButtons.doLayout();

            assertEq(null, handle.getState().getPressedButton(), "Hiding pressed button must clear pressedButton");
            assertEq(80, f.titleButtons.getPreferredSize().width, "Width remains 80 after RESTORE->MAXIMIZE transition");
            assertClose(20.5, centerXInFrame(f, handle, f.closeBtn), 0.001, "CLOSE center X after transition");
            assertClose(45.5, centerXInFrame(f, handle, f.minBtn), 0.001, "MINIMIZE center X after transition");
            assertClose(70.5, centerXInFrame(f, handle, f.maxBtn), 0.001, "MAXIMIZE center X after transition");

            f.maxBtn.setVisible(false);
            f.restoreBtn.setVisible(true);
            f.header.doLayout();
            f.titleButtons.doLayout();
            assertEq(80, f.titleButtons.getPreferredSize().width, "Width remains 80 after MAXIMIZE->RESTORE transition");
            assertClose(70.5, centerXInFrame(f, handle, f.restoreBtn), 0.001, "RESTORE center X after toggle back");
        } finally {
            handle.dispose();
        }
    }

    private static void testCleanupAndDisposal() {
        Fixture f = new Fixture(true);
        int closePropBefore = f.closeBtn.getPropertyChangeListeners().length;
        int minPropBefore = f.minBtn.getPropertyChangeListeners().length;
        int maxPropBefore = f.maxBtn.getPropertyChangeListeners().length;
        int resPropBefore = f.restoreBtn.getPropertyChangeListeners().length;
        int closeMouseBefore = f.closeBtn.getMouseListeners().length;
        int closeCompBefore = f.closeBtn.getComponentListeners().length;
        int parentMouseBefore = f.titleButtons.getMouseListeners().length;
        int parentPropBefore = f.titleButtons.getPropertyChangeListeners().length;
        int parentContBefore = f.titleButtons.getContainerListeners().length;
        int parentHierBefore = f.titleButtons.getHierarchyListeners().length;
        int focusBefore = f.frame.getWindowFocusListeners().length;
        int stateBefore = f.frame.getWindowStateListeners().length;

        Border closeBorderBefore = f.closeBtn.getBorder();
        Border maxBorderBefore = f.maxBtn.getBorder();
        Border resBorderBefore = f.restoreBtn.getBorder();
        AtomicBoolean cleanupRan = new AtomicBoolean(false);

        Map<ControlRole, AbstractButton> map = f.scanAndAssertRoles(4, 3);
        InstallHandle handle = VenturaInPlaceStyler.INSTANCE.install(
            f.frame, map, true, new FrameTiming(), t -> kotlin.Unit.INSTANCE, () -> { cleanupRan.set(true); return kotlin.Unit.INSTANCE; }
        );

        handle.dispose();
        handle.dispose();

        assertTrue(cleanupRan.get(), "onCleanup callback must run");
        assertEq(closePropBefore, f.closeBtn.getPropertyChangeListeners().length, "CLOSE property listeners removed");
        assertEq(minPropBefore, f.minBtn.getPropertyChangeListeners().length, "MINIMIZE property listeners removed");
        assertEq(maxPropBefore, f.maxBtn.getPropertyChangeListeners().length, "MAXIMIZE property listeners removed");
        assertEq(resPropBefore, f.restoreBtn.getPropertyChangeListeners().length, "RESTORE property listeners removed");
        assertEq(closeMouseBefore, f.closeBtn.getMouseListeners().length, "CLOSE mouse listeners removed");
        assertEq(closeCompBefore, f.closeBtn.getComponentListeners().length, "CLOSE component listeners removed");
        assertEq(parentMouseBefore, f.titleButtons.getMouseListeners().length, "Parent mouse listeners removed");
        assertEq(parentPropBefore, f.titleButtons.getPropertyChangeListeners().length, "Parent property listeners removed");
        assertEq(parentContBefore, f.titleButtons.getContainerListeners().length, "Parent container listeners removed");
        assertEq(parentHierBefore, f.titleButtons.getHierarchyListeners().length, "Parent hierarchy listeners removed");
        assertEq(focusBefore, f.frame.getWindowFocusListeners().length, "Frame focus listeners removed");
        assertEq(stateBefore, f.frame.getWindowStateListeners().length, "Frame state listeners removed");

        assertEq(f.closeBtn.defaultIcon, f.closeBtn.getIcon(), "CLOSE icon restored");
        assertEq(f.minBtn.defaultIcon, f.minBtn.getIcon(), "MINIMIZE icon restored");
        assertEq(f.maxBtn.defaultIcon, f.maxBtn.getIcon(), "MAXIMIZE icon restored");
        assertEq(f.restoreBtn.defaultIcon, f.restoreBtn.getIcon(), "RESTORE icon restored");
        assertEq(closeBorderBefore, f.closeBtn.getBorder(), "CLOSE border restored");
        assertEq(maxBorderBefore, f.maxBtn.getBorder(), "MAXIMIZE border restored");
        assertEq(resBorderBefore, f.restoreBtn.getBorder(), "RESTORE border restored");
        assertEq(f.initialParentBorder, f.titleButtons.getBorder(), "Parent border restored");
        assertEq(120, f.titleButtons.getPreferredSize().width, "Parent preferred width restored to 120");

        Icon postUnloadIcon = new DummyIcon("post-unload");
        f.closeBtn.setIcon(postUnloadIcon);
        assertEq(postUnloadIcon, f.closeBtn.getIcon(), "After disposal icon must not be overwritten");
    }

    private static void testEarlyInitPrePaintLateSiblingAndTiming() {
        // Start without RESTORE added yet, and allowUnshownAlignment=false to simulate pre-show install.
        Fixture f = new Fixture(false);
        Map<ControlRole, AbstractButton> map = f.scanAndAssertRoles(3, 3);
        FrameTiming timing = new FrameTiming();
        AtomicReference<FrameTiming> paintedTiming = new AtomicReference<>();

        InstallHandle handle = VenturaInPlaceStyler.INSTANCE.install(
            f.frame, map, false, timing,
            t -> { paintedTiming.set(t); return kotlin.Unit.INSTANCE; },
            () -> kotlin.Unit.INSTANCE
        );
        try {
            // Pre-paint default border applied even before frame is showing.
            assertEq(10, f.titleButtons.getInsets().left, "Pre-paint left border should be 10px");
            assertClose(0.5, handle.getState().getSubPixelOffsetX(), 0.001, "Pre-paint sub-pixel offset should be 0.5");
            assertTrue(timing.getStyledNs() >= timing.getDiscoveryNs(), "styledNs must be recorded");

            // Late-added RESTORE sibling button is automatically adopted via ContainerListener/tryAdoptButton.
            f.titleButtons.add(f.restoreBtn);
            assertTrue(handle.tryAdoptButton(f.restoreBtn) == false, "Duplicate adoption must be a no-op");
            assertTrue(handle.getSpecs().containsKey(f.restoreBtn), "Late-added RESTORE must be styled");
            assertTrue(f.restoreBtn.getIcon() != f.restoreBtn.defaultIcon, "Late-added RESTORE must receive Ventura icon");

            // First paint occurs after styledNs -> styledBeforeFirstPaint == true.
            paintIcon(f.closeBtn);
            assertTrue(paintedTiming.get() != null, "First paint callback must fire");
            assertTrue(paintedTiming.get().getStyledNs() <= paintedTiming.get().getFirstPaintNs(),
                "Styling must complete before first paint");
        } finally {
            handle.dispose();
        }
    }

    private static void testMultipleWindowsAndNoDuplicateListeners() {
        Fixture f1 = new Fixture(true);
        Fixture f2 = new Fixture(true);
        InstallHandle h1 = VenturaInPlaceStyler.INSTANCE.install(
            f1.frame, f1.scanAndAssertRoles(4, 3), true, new FrameTiming(), t -> kotlin.Unit.INSTANCE, () -> kotlin.Unit.INSTANCE
        );
        InstallHandle h2 = VenturaInPlaceStyler.INSTANCE.install(
            f2.frame, f2.scanAndAssertRoles(4, 3), true, new FrameTiming(), t -> kotlin.Unit.INSTANCE, () -> kotlin.Unit.INSTANCE
        );
        try {
            // Hovering window 1 must NOT affect window 2.
            dispatchMouse(f1.closeBtn, MouseEvent.MOUSE_ENTERED, 5, 5);
            assertTrue(h1.getState().getHovered(), "Window 1 must be hovered");
            assertTrue(!h2.getState().getHovered(), "Window 2 must remain unhovered");

            // Repeated adoption calls must NOT duplicate listeners.
            int propBefore = f1.closeBtn.getPropertyChangeListeners().length;
            int mouseBefore = f1.closeBtn.getMouseListeners().length;
            assertTrue(!h1.tryAdoptButton(f1.closeBtn), "Re-adopting CLOSE must return false");
            assertTrue(!h1.tryAdoptButton(f1.restoreBtn), "Re-adopting RESTORE must return false");
            assertEq(propBefore, f1.closeBtn.getPropertyChangeListeners().length, "No duplicate property listeners");
            assertEq(mouseBefore, f1.closeBtn.getMouseListeners().length, "No duplicate mouse listeners");

            // Closing/disposing window 1 must leave window 2 fully styled and active.
            Icon f2CloseIcon = f2.closeBtn.getIcon();
            h1.dispose();
            assertEq(f1.closeBtn.defaultIcon, f1.closeBtn.getIcon(), "Window 1 restored on close");
            f2.closeBtn.updateUI();
            assertEq(f2CloseIcon, f2.closeBtn.getIcon(), "Window 2 stays styled after window 1 closes");
        } finally {
            h1.dispose();
            h2.dispose();
        }
    }

    public static void main(String[] args) throws Exception {
        if (GraphicsEnvironment.isHeadless()) {
            System.err.println("Headless environment detected; run with a display or Xvfb.");
            System.exit(2);
        }
        SwingUtilities.invokeAndWait(() -> {
            runTest("separate MAXIMIZE/RESTORE, inactive/pressed states, and 20.5/45.5/70.5 geometry",
                VenturaRegressionTest::testSeparateMaxAndRestoreAndGeometry);
            runTest("native icon overwrite, reentrancy, and updateUI()",
                VenturaRegressionTest::testIconOverwriteAndReentrancyAndUpdateUI);
            runTest("group hover behavior across visible buttons",
                VenturaRegressionTest::testGroupHoverBehavior);
            runTest("MAXIMIZE <-> RESTORE visibility transitions",
                VenturaRegressionTest::testVisibilityTransition);
            runTest("listener cleanup and full property restoration on disposal",
                VenturaRegressionTest::testCleanupAndDisposal);
            runTest("early pre-paint initialization, late sibling adoption, and timing",
                VenturaRegressionTest::testEarlyInitPrePaintLateSiblingAndTiming);
            runTest("multiple project windows and duplicate-listener prevention",
                VenturaRegressionTest::testMultipleWindowsAndNoDuplicateListeners);
        });
        System.out.println("ALL " + passed + " REGRESSION TESTS PASSED.");
    }
}
