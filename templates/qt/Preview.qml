import QtQuick 2.15
import QtQuick.Window 2.15

Window {
    id: preview
    visible: true
    width: 440
    height: 180
    title: "Ventura Tokyo Night preview"
    Ventura { host: preview; anchors.centerIn: parent }
}
