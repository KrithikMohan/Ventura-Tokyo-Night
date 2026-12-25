import java.awt.*;
import java.awt.event.*;
import javax.swing.*;

public final class Ventura extends JPanel {
    private final JFrame frame;
    private final JButton[] buttons = new JButton[3];
    private final java.util.Map<String, ImageIcon> icons = new java.util.HashMap<>();

    public Ventura(JFrame owner) {
        frame = owner;
        setOpaque(false);
        setLayout(new BoxLayout(this, BoxLayout.X_AXIS));
        setBorder(BorderFactory.createEmptyBorder(0,@group_offset@,0,0));
        MouseAdapter mouse = new MouseAdapter() {
            public void mouseEntered(MouseEvent e) { refresh(); }
            public void mouseExited(MouseEvent e) { refresh(); }
        };
        addMouseListener(mouse);
        for (int i=0; i<3; i++) {
            if (i>0) add(Box.createHorizontalStrut(@gap@));
            JButton b = buttons[i] = new JButton();
            b.setBorder(BorderFactory.createEmptyBorder());
            b.setContentAreaFilled(false);
            b.setMargin(new Insets(0,0,0,0));
            b.addMouseListener(mouse);
            add(b);
        }
        buttons[0].addActionListener(e -> frame.dispatchEvent(new WindowEvent(frame,WindowEvent.WINDOW_CLOSING)));
        buttons[1].addActionListener(e -> frame.setExtendedState(frame.getExtendedState() | Frame.ICONIFIED));
        buttons[2].addActionListener(e -> frame.setExtendedState(maximized() ? Frame.NORMAL : Frame.MAXIMIZED_BOTH));
        frame.addWindowStateListener(e -> refresh());
        frame.addWindowListener(new WindowAdapter() {
            public void windowActivated(WindowEvent e) { refresh(); }
            public void windowDeactivated(WindowEvent e) { refresh(); }
        });
        refresh();
    }

    private boolean maximized() {
        return (frame.getExtendedState() & Frame.MAXIMIZED_BOTH)==Frame.MAXIMIZED_BOTH;
    }

    private ImageIcon icon(String key) {
        return icons.computeIfAbsent(key,k -> new ImageIcon(Ventura.class.getResource("assets/"+k+".png")));
    }

    private void refresh() {
        String[] names={"close","minimize",maximized()?"restore":"maximize"};
        buttons[2].setEnabled(frame.isResizable());
        for (int i=0; i<3; i++) {
            String key=names[i]+(frame.isActive()?"":"-inactive");
            buttons[i].setToolTipText(names[i]);
            buttons[i].getAccessibleContext().setAccessibleName(names[i]);
            buttons[i].setIcon(icon(key+(getMousePosition(true)!=null?"-hover":"")));
            buttons[i].setPressedIcon(icon(key+"-pressed"));
        }
    }
}
