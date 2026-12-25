#pragma once

#include <QtCore/QRectF>
#include <QtWaylandClient/private/qwaylandabstractdecoration_p.h>

class VenturaDecoration : public QtWaylandClient::QWaylandAbstractDecoration
{
    Q_OBJECT
public:
    VenturaDecoration();
    ~VenturaDecoration() override = default;

protected:
    QMargins margins(MarginsType marginsType = Full) const override;
    void paint(QPaintDevice *device) override;
    bool handleMouse(QtWaylandClient::QWaylandInputDevice *inputDevice,
                     const QPointF &local,
                     const QPointF &global,
                     Qt::MouseButtons b,
                     Qt::KeyboardModifiers mods) override;
    bool handleTouch(QtWaylandClient::QWaylandInputDevice *inputDevice,
                     const QPointF &local,
                     const QPointF &global,
                     QEventPoint::State state,
                     Qt::KeyboardModifiers mods) override;

private:
    enum class Button {
        None,
        Close,
        Minimize,
        Maximize
    };

    bool isMaximized() const;
    bool isFullscreen() const;
    bool hasMaximize() const;
    bool hasMinimize() const;
    bool hasClose() const;

    QRectF buttonRect(int index) const;
    QRectF groupRect() const;
    Button buttonAt(const QPointF &pos) const;
    Qt::Edges edgesAt(const QPointF &pos) const;
    void drawSymbol(QPainter &painter, Button button, const QRectF &rect, const QColor &ink) const;
    bool activateButton(Button button);
    void toggleMaximize();

    bool m_groupHovered = false;
    Button m_pressed = Button::None;
    qint64 m_lastClickMs = 0;
    QPointF m_lastClickPos;
};
