import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Window 2.15

Row {
    id: group
    property Window host: Window.window
    property bool canMaximize: true
    leftPadding: @group_offset@
    spacing: @gap@
    HoverHandler { id: hover }
    Repeater {
        model: ["close","minimize","maximize"]
        delegate: ToolButton {
            id: control
            readonly property string actionName: index === 2 && group.host.visibility === Window.Maximized ? "restore" : modelData
            enabled: index !== 2 || group.canMaximize
            width: @hitbox_width@
            height: @hitbox_height@
            Accessible.name: actionName
            ToolTip.visible: hovered
            ToolTip.text: actionName
            focusPolicy: Qt.StrongFocus
            background: Rectangle {
                color: "transparent"
                border.width: control.visualFocus ? 1 : 0
                border.color: control.palette.highlight
            }
            padding: 0
            contentItem: Image {
                source: "assets/" + control.actionName + (group.host.active ? "" : "-inactive")
                        + (control.down ? "-pressed" : hover.hovered ? "-hover" : "") + ".png"
            }
            onClicked: {
                if (index === 0) group.host.close()
                else if (index === 1) group.host.showMinimized()
                else if (actionName === "restore") group.host.showNormal()
                else group.host.showMaximized()
            }
        }
    }
}
