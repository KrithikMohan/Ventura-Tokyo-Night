"""Manual demo. Use argument 3 for GTK3."""
import sys
import gi

version = sys.argv[1] if len(sys.argv)>1 else '4'
gi.require_version('Gtk',version+'.0')
from gi.repository import Gtk


def activate(app):
    win=Gtk.ApplicationWindow(application=app,title='Ventura Tokyo Night')
    header=Gtk.HeaderBar()
    if version=='3':
        header.set_show_close_button(True)
        win.add(Gtk.Label(label='Compare active and inactive windows'))
    else:
        win.set_child(Gtk.Label(label='Compare active and inactive windows'))
    win.set_titlebar(header)
    win.set_default_size(480,260)
    if version=='3':
        win.show_all()
    win.present()


if __name__=='__main__':
    app=Gtk.Application()
    app.connect('activate',activate)
    app.run([])
