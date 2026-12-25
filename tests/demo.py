"""Render native header bars with private Broadway servers and a disposable HOME."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def run():
    with tempfile.TemporaryDirectory() as home:
        env = dict(PATH='/usr/bin:/bin', HOME=home, XDG_RUNTIME_DIR=home,
                   XDG_CONFIG_HOME=home+'/.config', XDG_STATE_HOME=home+'/.state',
                   GSETTINGS_BACKEND='memory', GTK_A11Y='none', NO_AT_BRIDGE='1',
                   GDK_BACKEND='broadway', BROADWAY_DISPLAY=':42', GTK_THEME='Adwaita:dark')
        def cli(*args):
            return subprocess.check_output([sys.executable,'main.py',*args],env=env,cwd=ROOT)
        cli('apply','--all-compatible')
        try:
            for version,daemon in [('3','broadwayd'),('4','gtk4-broadwayd')]:
                server=subprocess.Popen([daemon,'-u',home+'/web'+version,':42'],env=env)
                try:
                    time.sleep(.35)
                    if server.poll() is not None:
                        raise RuntimeError(daemon)
                    for state in ("normal","hover","pressed","inactive"):
                        subprocess.run([sys.executable,__file__,version,state],env=env,cwd=ROOT,check=True,timeout=12)
                    verify(version)
                finally:
                    server.terminate()
                    server.wait()
        finally:
            cli('restore')
            assert not list(Path(home,'.config').rglob('gtk.css'))


def render(version):
    import gi
    gi.require_version('Gtk', version+'.0')
    from gi.repository import Gtk, GLib
    import cairo
    four=version=='4'
    if not four:
        Gtk.init([])
    win=Gtk.Window(title='Ventura Tokyo Night  ·  GTK '+version)
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    header=Gtk.HeaderBar()
    header.set_decoration_layout('close,minimize,maximize:')
    win.set_titlebar(header)
    win.set_default_size(380,120)
    if not four:
        header.set_title(win.get_title())
        header.set_show_close_button(True)
        win.show_all()
    def pump():
        end=time.monotonic()+.4
        while time.monotonic()<end:
            GLib.MainContext.default().iteration(False)
            time.sleep(.002)
    out=ROOT/'generated/demo'
    out.mkdir(exist_ok=True)
    def descendants(widget):
        yield widget
        if four:
            child=widget.get_first_child()
            while child:
                yield from descendants(child)
                child=child.get_next_sibling()
        elif isinstance(widget,Gtk.Container):
            children=[]
            widget.forall(children.append)
            for child in children:
                yield from descendants(child)

    buttons=[w for w in descendants(header) if isinstance(w,Gtk.Button)]
    assert len(buttons)==3, len(buttons)
    group=buttons[0].get_parent()
    state=sys.argv[2]
    if state in ('hover','pressed'):
        group.set_state_flags(Gtk.StateFlags.PRELIGHT,False)
    if state=='pressed':
        buttons[0].set_state_flags(Gtk.StateFlags.ACTIVE,False)
    if state=='inactive':
        for button in buttons:
            button.set_state_flags(Gtk.StateFlags.BACKDROP,False)
    win.present()
    pump()
    path=str(out/f'gtk{version}-{state}.png')
    if four:
        paint=Gtk.WidgetPaintable.new(header)
        snap=Gtk.Snapshot.new()
        paint.snapshot(snap,paint.get_intrinsic_width(),paint.get_intrinsic_height())
        node=snap.to_node()
        win.get_renderer().render_texture(node,None).save_to_png(path)
    else:
        width,height=header.get_allocated_width(),header.get_allocated_height()
        surface=cairo.ImageSurface(cairo.FORMAT_ARGB32,width,height)
        header.draw(cairo.Context(surface))
        surface.write_to_png(path)
    win.destroy()


def verify(version):
    import cairo
    from design import config
    c=config()
    def pixels(state):
        surface=cairo.ImageSurface.create_from_png(str(ROOT/f'generated/demo/gtk{version}-{state}.png'))
        data=bytes(surface.get_data())
        return {(x,y):data[i:i+3][::-1] for y in range(surface.get_height())
                for x in range(surface.get_width()) for i in [surface.get_stride()*y+4*x]}
    normal,hover,pressed,inactive=map(pixels,('normal','hover','pressed','inactive'))
    centers=[]
    for role in ('close','minimize','maximize'):
        rgb=bytes.fromhex(c['colors'][role][1:])
        points=[p for p,value in normal.items() if value==rgb]
        assert points,role
        xs,ys=zip(*points)
        center=(min(xs)+max(xs))/2
        centers.append(center)
        if c['behavior']['symbols_on_hover']:
            assert any(hover[p]!=rgb for p in points),role
        if c['behavior']['inactive_muted']:
            assert inactive[round(center),round(sum(ys)/len(ys))]==bytes.fromhex(c['colors']['inactive'][1:])
    if c['behavior']['pressed_opacity']<1:
        assert hover!=pressed
    assert centers[0]<50
    pitch=c['geometry']['center_spacing']
    assert all(abs(b-a-pitch)<=1 for a,b in zip(centers,centers[1:])),centers
    print(f'GTK {version} passed, centers {centers}')


if __name__=='__main__':
    if len(sys.argv)==1:
        run()
    else:
        render(sys.argv[1])
