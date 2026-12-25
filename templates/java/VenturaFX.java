import javafx.geometry.Insets;
import javafx.scene.control.Button;
import javafx.scene.control.Tooltip;
import javafx.scene.image.ImageView;
import javafx.scene.layout.HBox;
import javafx.stage.Stage;
import javafx.stage.WindowEvent;

public final class VenturaFX extends HBox {
    public VenturaFX(Stage stage) {
        super(@gap@);
        setPadding(new Insets(0,0,0,@group_offset@));
        for (String role : new String[]{"close","minimize","maximize"}) {
            Button button=new Button();
            ImageView image=new ImageView();
            button.setGraphic(image);
            button.setPadding(Insets.EMPTY);
            button.setTooltip(new Tooltip());
            if (role.equals("maximize")) button.disableProperty().bind(stage.resizableProperty().not());
            Runnable update=()->{
                String action=role.equals("maximize") && stage.isMaximized()?"restore":role;
                String key=action+(stage.isFocused()?"":"-inactive")+(button.isPressed()?"-pressed":isHover()?"-hover":"");
                image.setImage(new javafx.scene.image.Image(getClass().getResource("assets/"+key+".png").toString()));
                button.setAccessibleText(action);
                button.getTooltip().setText(action);
                button.setStyle("-fx-background-color: transparent; -fx-border-width: 1; -fx-border-insets: -1; -fx-border-color: "+(button.isFocused()?"-fx-focus-color":"transparent")+";");
            };
            hoverProperty().addListener(o->update.run());
            button.pressedProperty().addListener(o->update.run());
            button.focusedProperty().addListener(o->update.run());
            stage.focusedProperty().addListener(o->update.run());
            stage.maximizedProperty().addListener(o->update.run());
            button.setOnAction(e->{
                if (role.equals("close")) stage.fireEvent(new WindowEvent(stage,WindowEvent.WINDOW_CLOSE_REQUEST));
                else if (role.equals("minimize")) stage.setIconified(true);
                else stage.setMaximized(!stage.isMaximized());
            });
            update.run();
            getChildren().add(button);
        }
    }
}
