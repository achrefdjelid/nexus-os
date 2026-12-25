// The side of the installer, after the template Haven: every step with its state, and the arch with its lamp at the foot.
import QtQuick
import io.calamares.ui 1.0
import io.calamares.core 1.0

Rectangle {
    id: side
    implicitWidth: 244
    width: 244
    color: "#e6e7eb"
    readonly property int step: Math.max(30, Math.min(38, (height - 92 - 150) / Math.max(1, steps.count)))

    Image {                                             // stands on the lower edge, fades out upwards
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        source: "side.png"
        fillMode: Image.PreserveAspectFit
        verticalAlignment: Image.AlignBottom
        smooth: true
        mipmap: true
    }
    Image {
        id: logo
        x: 20; y: 20
        width: 46; height: 46
        source: "logo.png"
        smooth: true
        mipmap: true
    }
    Text { x: 78; y: 23; text: "Ashref OS"; color: "#15171c"; font { family: "Quicksand"; pixelSize: 18; weight: Font.Bold } }
    Text { x: 78; y: 45; text: Branding.string(Branding.Version); color: "#50545e"; font { family: "Quicksand"; pixelSize: 13; weight: Font.Medium } }

    Column {
        y: 84
        x: 12
        width: parent.width - 24
        Repeater {
            id: steps
            model: ViewManager
            Item {
                id: row
                width: parent.width
                height: side.step
                readonly property bool now: index === ViewManager.currentStepIndex
                readonly property bool done: index < ViewManager.currentStepIndex
                Rectangle {                             // the shadow of the card, two soft steps
                    anchors { fill: card; topMargin: 3; bottomMargin: -4; leftMargin: 2; rightMargin: -2 }
                    radius: card.radius + 1; color: "#174e5468"; visible: row.now
                }
                Rectangle {
                    anchors { fill: card; topMargin: 1; bottomMargin: -2; leftMargin: 1; rightMargin: -1 }
                    radius: card.radius; color: "#1f4e5468"; visible: row.now
                }
                Rectangle {
                    id: card
                    anchors { fill: parent; topMargin: 1; bottomMargin: 1 }
                    radius: 13
                    color: row.now ? "#ffffff" : "transparent"
                }
                Rectangle {
                    id: dot
                    x: 9
                    anchors.verticalCenter: parent.verticalCenter
                    width: 22; height: 22; radius: 11
                    color: row.now ? "#f0a024" : row.done ? "#15171c" : "#d5d7dd"
                    Text {
                        anchors.centerIn: parent
                        visible: !row.done
                        text: index + 1
                        color: row.now ? "#15171c" : "#50545e"
                        font { family: "Quicksand"; pixelSize: 12; weight: Font.Bold }
                    }
                    Image { anchors.centerIn: parent; visible: row.done; source: "check.svg"; sourceSize { width: 14; height: 14 } }
                }
                Text {
                    anchors { left: dot.right; leftMargin: 11; right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                    text: display
                    elide: Text.ElideRight
                    color: row.now ? "#15171c" : row.done ? "#33363d" : "#5a5e69"
                    font { family: "Quicksand"; pixelSize: 14; weight: row.now ? Font.Bold : Font.Medium }
                }
            }
        }
    }
    Rectangle { anchors { right: parent.right; top: parent.top; bottom: parent.bottom } width: 1; color: "#d3d5db" }
}
