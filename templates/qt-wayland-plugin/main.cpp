#include "venturadecoration.h"

#include <QtWaylandClient/private/qwaylanddecorationplugin_p.h>

class VenturaDecorationPlugin : public QtWaylandClient::QWaylandDecorationPlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QWaylandDecorationFactoryInterface_iid FILE "metadata.json")
public:
    QtWaylandClient::QWaylandAbstractDecoration *create(const QString &system,
                                                        const QStringList &paramList) override
    {
        Q_UNUSED(paramList);
        if (system == QStringLiteral("ventura-tokyo-night"))
            return new VenturaDecoration();
        return nullptr;
    }
};

#include "main.moc"
