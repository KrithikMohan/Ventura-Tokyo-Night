#pragma once
#include <QtWidgets/QHBoxLayout>
#include <QtWidgets/QToolButton>
#include <QtCore/QEvent>
#include <QtCore/QDir>

// Embed in an existing titlebar's left slot. The caller owns the asset directory.
class VenturaControls final : public QWidget {
    QWidget *host;
    QDir assets;
    QToolButton *buttons[3];
    bool hovering = false;

    void refresh() {
        const QString names[] = {QStringLiteral("close"), QStringLiteral("minimize"),
            host->isMaximized() ? QStringLiteral("restore") : QStringLiteral("maximize")};
        for (int i=0; i<3; ++i) {
            auto button = buttons[i];
            QString key = names[i];
            button->setAccessibleName(key);
            button->setToolTip(key);
            if (!host->isActiveWindow()) key += QStringLiteral("-inactive");
            if (button->isDown()) key += QStringLiteral("-pressed");
            else if (hovering) key += QStringLiteral("-hover");
            button->setIcon(QIcon(assets.filePath(key + QStringLiteral(".png"))));
        }
    }

    bool eventFilter(QObject *obj, QEvent *ev) override {
        if (obj == host && (ev->type()==QEvent::ActivationChange ||
                            ev->type()==QEvent::WindowStateChange)) refresh();
        return QWidget::eventFilter(obj,ev);
    }

    bool event(QEvent *ev) override {
        if (ev->type()==QEvent::Enter || ev->type()==QEvent::Leave) {
            hovering = ev->type()==QEvent::Enter;
            refresh();
        }
        return QWidget::event(ev);
    }

public:
    VenturaControls(QWidget *window, const QDir &assetDirectory)
        : QWidget(window), host(window), assets(assetDirectory) {
        auto row = new QHBoxLayout(this);
        row->setContentsMargins(@group_offset@,0,0,0);
        row->setSpacing(@gap@);
        for (auto &b : buttons) {
            b = new QToolButton(this);
            b->setFixedSize(@hitbox_width@,@hitbox_height@);
            b->setIconSize(b->size());
            b->setFocusPolicy(Qt::StrongFocus);
            b->setStyleSheet(QStringLiteral("QToolButton {background:transparent;border:none;padding:0;} QToolButton:focus {border:1px solid palette(highlight);}"));
            connect(b,&QToolButton::pressed,this,[this]{refresh();});
            connect(b,&QToolButton::released,this,[this]{refresh();});
            row->addWidget(b);
        }
        connect(buttons[0],&QToolButton::clicked,host,&QWidget::close);
        connect(buttons[1],&QToolButton::clicked,host,&QWidget::showMinimized);
        connect(buttons[2],&QToolButton::clicked,this,[this]{
            if (host->isMaximized()) host->showNormal();
            else host->showMaximized();
        });
        host->installEventFilter(this);
        refresh();
    }
};
