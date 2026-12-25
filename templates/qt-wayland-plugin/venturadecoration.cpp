#include "venturadecoration.h"
#include "ventura_config.h"

#include <QtCore/QDateTime>
#include <QtGui/QColor>
#include <QtGui/QFont>
#include <QtGui/QFontMetricsF>
#include <QtGui/QGuiApplication>
#include <QtGui/QPainter>
#include <QtGui/QPainterPath>
#include <QtGui/QPalette>
#include <QtGui/QPen>
#include <QtGui/QWindow>
#include <QtWaylandClient/private/qwaylandwindow_p.h>

namespace {
constexpr int kResizeBorder = 5;
constexpr qint64 kDoubleClickMs = 400;

QColor blendColor(const QColor &base, const QColor &overlay, qreal alpha)
{
    return QColor::fromRgbF(
        base.redF() * (1.0 - alpha) + overlay.redF() * alpha,
        base.greenF() * (1.0 - alpha) + overlay.greenF() * alpha,
        base.blueF() * (1.0 - alpha) + overlay.blueF() * alpha,
        1.0);
}
}

VenturaDecoration::VenturaDecoration()
    : QtWaylandClient::QWaylandAbstractDecoration()
{
}

bool VenturaDecoration::isMaximized() const
{
    return window() && (window()->windowStates() & Qt::WindowMaximized);
}

bool VenturaDecoration::isFullscreen() const
{
    return window() && (window()->windowStates() & Qt::WindowFullScreen);
}

bool VenturaDecoration::hasMaximize() const
{
    if (!window())
        return false;
    return (window()->flags() & Qt::WindowMaximizeButtonHint) != 0;
}

bool VenturaDecoration::hasMinimize() const
{
    if (!window())
        return false;
    return (window()->flags() & Qt::WindowMinimizeButtonHint) != 0;
}

bool VenturaDecoration::hasClose() const
{
    if (!window())
        return false;
    return (window()->flags() & Qt::WindowCloseButtonHint) != 0;
}

QMargins VenturaDecoration::margins(MarginsType marginsType) const
{
    if (isFullscreen())
        return QMargins();
    if (isMaximized()) {
        if (marginsType == ShadowsOnly)
            return QMargins();
        return QMargins(0, VenturaConfig::kTitlebarHeight, 0, 0);
    }
    if (marginsType == ShadowsOnly)
        return QMargins();
    const int b = VenturaConfig::kBorderWidth;
    return QMargins(b, VenturaConfig::kTitlebarHeight, b, b);
}

QRectF VenturaDecoration::buttonRect(int index) const
{
    const int w = VenturaConfig::kHitboxWidth;
    const int h = VenturaConfig::kHitboxHeight;
    const int gap = VenturaConfig::kCenterSpacing - w;
    // Match Adwaita/Settings left-edge visual inset (~20.5 px first circle center).
    const qreal leftInset = VenturaConfig::kGroupOffset + 5.0;
    const qreal x = leftInset + index * (w + gap);
    const qreal y = (VenturaConfig::kTitlebarHeight - h) / 2.0;
    return QRectF(x, y, w, h);
}

QRectF VenturaDecoration::groupRect() const
{
    const QRectF first = buttonRect(0);
    const QRectF last = buttonRect(2);
    return first.united(last);
}

VenturaDecoration::Button VenturaDecoration::buttonAt(const QPointF &pos) const
{
    if (hasClose() && buttonRect(0).contains(pos))
        return Button::Close;
    if (hasMinimize() && buttonRect(1).contains(pos))
        return Button::Minimize;
    if (hasMaximize() && buttonRect(2).contains(pos))
        return Button::Maximize;
    return Button::None;
}

Qt::Edges VenturaDecoration::edgesAt(const QPointF &pos) const
{
    if (isMaximized() || isFullscreen() || !window())
        return Qt::Edges();
    const QMargins m = margins();
    const qreal totalW = window()->width() + m.left() + m.right();
    const qreal totalH = window()->height() + m.top() + m.bottom();

    Qt::Edges edges;
    if (pos.x() < kResizeBorder)
        edges |= Qt::LeftEdge;
    else if (pos.x() > totalW - kResizeBorder)
        edges |= Qt::RightEdge;
    if (pos.y() < kResizeBorder)
        edges |= Qt::TopEdge;
    else if (pos.y() > totalH - kResizeBorder)
        edges |= Qt::BottomEdge;
    return edges;
}

void VenturaDecoration::drawSymbol(QPainter &painter, Button button, const QRectF &rect, const QColor &ink) const
{
    const qreal s = VenturaConfig::kSymbolSize;
    const qreal ox = rect.center().x() - s / 2.0;
    const qreal oy = rect.center().y() - s / 2.0;
    auto pt = [&](qreal u, qreal v) {
        return QPointF(ox + u * (s / 8.0), oy + v * (s / 8.0));
    };

    QPen pen(ink, 1.3 * (s / 8.0), Qt::SolidLine, Qt::RoundCap, Qt::RoundJoin);
    painter.save();
    painter.setPen(pen);
    painter.setBrush(Qt::NoBrush);

    switch (button) {
    case Button::Close:
        painter.drawLine(pt(1, 1), pt(7, 7));
        painter.drawLine(pt(1, 7), pt(7, 1));
        break;
    case Button::Minimize:
        painter.drawLine(pt(1, 4), pt(7, 4));
        break;
    case Button::Maximize:
        if (isMaximized()) {
            // Restore glyph: two inward-facing corner chevrons matching design.py.
            painter.drawLine(pt(1, 3), pt(3, 3));
            painter.drawLine(pt(3, 3), pt(3, 1));
            painter.drawLine(pt(5, 7), pt(5, 5));
            painter.drawLine(pt(5, 5), pt(7, 5));
        } else {
            // Maximize glyph: two outward-facing corner chevrons matching design.py.
            painter.drawLine(pt(1, 4), pt(1, 1));
            painter.drawLine(pt(1, 1), pt(4, 1));
            painter.drawLine(pt(4, 7), pt(7, 7));
            painter.drawLine(pt(7, 7), pt(7, 4));
        }
        break;
    case Button::None:
        break;
    }
    painter.restore();
}

void VenturaDecoration::paint(QPaintDevice *device)
{
    if (isFullscreen() || !window())
        return;

    const bool active = window()->isActive();
    const QMargins m = margins();
    // Convert physical backing-store dimensions to logical coordinates for HiDPI displays.
    const qreal dpr = qMax<qreal>(1.0, device->devicePixelRatioF());
    const qreal totalW = device->width() / dpr;
    const qreal totalH = device->height() / dpr;

    QPainter p(device);
    p.setRenderHint(QPainter::Antialiasing, true);

    // Inherit titlebar background, text, and subtle border from the active
    // application palette so both light and dark Qt6 apps match their own chrome,
    // falling back to Tokyo Night defaults if the palette color is unset/transparent.
    const QPalette pal = QGuiApplication::palette();
    const QPalette::ColorGroup cg = active ? QPalette::Active : QPalette::Inactive;
    const QColor palBg = pal.color(cg, QPalette::Window);
    const QColor palFg = pal.color(cg, QPalette::WindowText);
    const bool usePalette = palBg.isValid() && palBg.alpha() > 0 && palFg.isValid() && palFg.alpha() > 0;

    const QColor bg = usePalette
        ? palBg
        : QColor(active ? VenturaConfig::kTitlebarActiveBg : VenturaConfig::kTitlebarInactiveBg);
    const QColor fg = usePalette
        ? palFg
        : QColor(active ? VenturaConfig::kTitlebarActiveFg : VenturaConfig::kTitlebarInactiveFg);
    const QColor borderColor = usePalette
        ? blendColor(bg, pal.color(QPalette::Active, QPalette::WindowText), 0.14)
        : QColor(VenturaConfig::kTitlebarBorder);
    const QColor inactiveCircle(VenturaConfig::kColorInactive);
    const QColor symbolInk(VenturaConfig::kColorSymbol);

    // Fill titlebar background (top rounded corners when unmaximized,
    // clearing outer corner pixels to transparent for clean alpha edges).
    p.save();
    p.setCompositionMode(QPainter::CompositionMode_Source);
    p.fillRect(0, 0, totalW, VenturaConfig::kTitlebarHeight, Qt::transparent);
    p.restore();

    QPainterPath titlePath;
    if (!isMaximized()) {
        const qreal r = VenturaConfig::kCornerRadius;
        titlePath.moveTo(0, VenturaConfig::kTitlebarHeight);
        titlePath.lineTo(0, r);
        titlePath.quadTo(0, 0, r, 0);
        titlePath.lineTo(totalW - r, 0);
        titlePath.quadTo(totalW, 0, totalW, r);
        titlePath.lineTo(totalW, VenturaConfig::kTitlebarHeight);
        titlePath.closeSubpath();
    } else {
        titlePath.addRect(0, 0, totalW, VenturaConfig::kTitlebarHeight);
    }
    p.fillPath(titlePath, bg);

    // Subtle outer border for unmaximized windows.
    if (!isMaximized() && VenturaConfig::kBorderWidth > 0) {
        p.setPen(QPen(borderColor, VenturaConfig::kBorderWidth));
        p.setBrush(Qt::NoBrush);
        p.drawLine(QPointF(0.5, VenturaConfig::kTitlebarHeight), QPointF(0.5, totalH - 0.5));
        p.drawLine(QPointF(totalW - 0.5, VenturaConfig::kTitlebarHeight), QPointF(totalW - 0.5, totalH - 0.5));
        p.drawLine(QPointF(0.5, totalH - 0.5), QPointF(totalW - 0.5, totalH - 0.5));
    }

    // Divider line beneath titlebar.
    p.setPen(QPen(borderColor, 1));
    p.drawLine(QPointF(0, VenturaConfig::kTitlebarHeight - 0.5),
               QPointF(totalW, VenturaConfig::kTitlebarHeight - 0.5));

    // Centered window title (kept clear of left controls).
    const QString title = window()->title();
    if (!title.isEmpty()) {
        QFont font = QGuiApplication::font();
        font.setBold(true);
        p.setFont(font);
        p.setPen(fg);
        const qreal leftReserve = groupRect().right() + 12;
        const qreal availW = totalW - leftReserve * 2;
        QRectF titleRect;
        if (availW > 60) {
            titleRect = QRectF(leftReserve, 0, availW, VenturaConfig::kTitlebarHeight);
        } else {
            titleRect = QRectF(leftReserve, 0, qMax<qreal>(0, totalW - leftReserve - 8), VenturaConfig::kTitlebarHeight);
        }
        const QString elided = QFontMetricsF(font).elidedText(title, Qt::ElideRight, titleRect.width());
        p.drawText(titleRect, Qt::AlignCenter | Qt::TextSingleLine, elided);
    }

    // Draw Tokyo Night circular window controls on the left.
    struct Spec {
        Button button;
        int index;
        const char *hex;
        bool enabled;
    };
    const Spec specs[] = {
        { Button::Close, 0, VenturaConfig::kColorClose, hasClose() },
        { Button::Minimize, 1, VenturaConfig::kColorMinimize, hasMinimize() },
        { Button::Maximize, 2, VenturaConfig::kColorMaximize, hasMaximize() },
    };

    const qreal radius = VenturaConfig::kDiameter / 2.0;
    const bool showSymbols = !VenturaConfig::kSymbolsOnHover || m_groupHovered;

    for (const auto &spec : specs) {
        if (!spec.enabled)
            continue;
        const QRectF rect = buttonRect(spec.index);
        QColor fill = (!active && VenturaConfig::kInactiveMuted) ? inactiveCircle : QColor(spec.hex);

        p.save();
        if (m_pressed == spec.button)
            p.setOpacity(VenturaConfig::kPressedOpacity);
        p.setPen(Qt::NoPen);
        p.setBrush(fill);
        p.drawEllipse(rect.center(), radius, radius);
        if (showSymbols)
            drawSymbol(p, spec.button, rect, symbolInk);
        p.restore();
    }

    Q_UNUSED(m);
}

void VenturaDecoration::toggleMaximize()
{
    if (!window() || !hasMaximize())
        return;
    if (isMaximized())
        window()->showNormal();
    else
        window()->showMaximized();
}

bool VenturaDecoration::activateButton(Button button)
{
    if (!window())
        return false;
    switch (button) {
    case Button::Close:
        window()->close();
        return true;
    case Button::Minimize:
        window()->showMinimized();
        return true;
    case Button::Maximize:
        toggleMaximize();
        return true;
    case Button::None:
        return false;
    }
    return false;
}

bool VenturaDecoration::handleMouse(QtWaylandClient::QWaylandInputDevice *inputDevice,
                                    const QPointF &local,
                                    const QPointF &global,
                                    Qt::MouseButtons b,
                                    Qt::KeyboardModifiers mods)
{
    Q_UNUSED(global);
    Q_UNUSED(mods);

    if (isFullscreen())
        return false;

    const bool hovered = groupRect().contains(local);
    if (hovered != m_groupHovered) {
        m_groupHovered = hovered;
        update();
    }

    const Button hit = buttonAt(local);
    const bool leftDown = isLeftClicked(b);
    const bool rightDown = isRightClicked(b);
    const bool leftUp = isLeftReleased(b);
    setMouseButtons(b);

    if (leftDown) {
        if (hit != Button::None) {
            m_pressed = hit;
            update();
            return true;
        }
        const Qt::Edges edges = edgesAt(local);
        if (edges) {
            startResize(inputDevice, edges, b);
            return true;
        }
        if (local.y() < VenturaConfig::kTitlebarHeight) {
            const qint64 now = QDateTime::currentMSecsSinceEpoch();
            if (now - m_lastClickMs <= kDoubleClickMs &&
                (local - m_lastClickPos).manhattanLength() < 8) {
                m_lastClickMs = 0;
                toggleMaximize();
            } else {
                m_lastClickMs = now;
                m_lastClickPos = local;
                startMove(inputDevice, b);
            }
            return true;
        }
    }

    if (rightDown && local.y() < VenturaConfig::kTitlebarHeight && hit == Button::None) {
        showWindowMenu(inputDevice);
        return true;
    }

    if (leftUp && m_pressed != Button::None) {
        const Button target = m_pressed;
        m_pressed = Button::None;
        update();
        if (hit == target)
            activateButton(target);
        return true;
    }

    return local.y() < VenturaConfig::kTitlebarHeight || edgesAt(local) != Qt::Edges();
}

bool VenturaDecoration::handleTouch(QtWaylandClient::QWaylandInputDevice *inputDevice,
                                    const QPointF &local,
                                    const QPointF &global,
                                    QEventPoint::State state,
                                    Qt::KeyboardModifiers mods)
{
    Q_UNUSED(global);
    Q_UNUSED(mods);

    if (isFullscreen())
        return false;

    if (state == QEventPoint::Pressed) {
        const Button hit = buttonAt(local);
        if (hit != Button::None)
            return activateButton(hit);
        const Qt::Edges edges = edgesAt(local);
        if (edges) {
            startResize(inputDevice, edges, Qt::LeftButton);
            return true;
        }
        if (local.y() < VenturaConfig::kTitlebarHeight) {
            startMove(inputDevice, Qt::LeftButton);
            return true;
        }
    }
    return false;
}
