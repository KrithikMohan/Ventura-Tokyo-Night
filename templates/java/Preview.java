import javax.swing.*;

public class Preview {
    public static void main(String[] args) {
        SwingUtilities.invokeLater(() -> {
            JFrame frame = new JFrame("Ventura Tokyo Night preview");
            frame.setDefaultCloseOperation(JFrame.DISPOSE_ON_CLOSE);
            JPanel panel = new JPanel();
            panel.add(new Ventura(frame));
            frame.add(panel);
            frame.setSize(440,180);
            frame.setVisible(true);
        });
    }
}
