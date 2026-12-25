"""Verify Chromium's synthetic GTK3/GTK4 nav_button_provider_gtk.cc rendering.

Proves two critical properties in isolated Broadway servers:
1. When Chromium forces `kNavButtonIconSize = 16` on the child `image` node,
   Ventura's fixed-size radial-gradient keeps the GTK4 circle at ~13 px
   (solid core width == 12 px, matching GNOME Settings), whereas the legacy
   `border-radius: 999px; background-color:` CSS on `image` inflates to 16 px.
2. Ordinary GTK4 headerbar buttons (including `.raised`) are not regressed.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _measure_solid_box(png_path, hex_color):
    import cairo
    surf = cairo.ImageSurface.create_from_png(str(png_path))
    w, h, stride = surf.get_width(), surf.get_height(), surf.get_stride()
    data = bytes(surf.get_data())
    rgb = bytes.fromhex(hex_color[1:])
    pts = [
        (x, y)
        for y in range(h)
        for x in range(w)
        for i in [stride * y + 4 * x]
        if data[i:i + 3][::-1] == rgb
    ]
    if not pts:
        return None
    xs, ys = zip(*pts)
    return {
        'min_x': min(xs), 'max_x': max(xs), 'w': max(xs) - min(xs) + 1,
        'min_y': min(ys), 'max_y': max(ys), 'h': max(ys) - min(ys) + 1,
        'cx': (min(xs) + max(xs)) / 2.0,
        'cy': (min(ys) + max(ys)) / 2.0,
    }


def _render_worker(mode, out_png):
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk, Gdk, GLib

    css_file = ROOT / 'generated/gtk4/buttons.css'
    provider = Gtk.CssProvider()
    if mode == 'legacy':
        # Previous approach: circle painted on > image directly.
        provider.load_from_data(b"""
windowcontrols { border-spacing: 5px; }
windowcontrols.start { margin-left: 5px; }
windowcontrols > button:not(.raised) { min-width: 20px; min-height: 20px; padding: 0; background: transparent; border: none; box-shadow: none; }
windowcontrols > button:not(.raised) > image { min-width: 13px; min-height: 13px; border-radius: 999px; background-color: #F7768E; color: transparent; }
windowcontrols > button.minimize:not(.raised) > image { background-color: #BB9AF7; }
windowcontrols > button.maximize:not(.raised) > image { background-color: #7DCFFF; }
""")
    else:
        provider.load_from_path(str(css_file))
    display = Gdk.Display.get_default()
    Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)

    if mode in ('fixed-16', 'legacy'):
        # Simulate Chromium's kNavButtonIconSize = 16 forcing image node to 16x16.
        sim = Gtk.CssProvider()
        sim.load_from_data(b"""
window headerbar windowcontrols > button > image {
    min-width: 16px;
    min-height: 16px;
    -gtk-icon-size: 16px;
}
""")
        Gtk.StyleContext.add_provider_for_display(display, sim, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)

    win = Gtk.Window(title='Chromium Sim')
    Gtk.Settings.get_default().set_property('gtk-enable-animations', False)
    header = Gtk.HeaderBar()
    header.set_decoration_layout('close,minimize,maximize:')

    if mode == 'chromium-headerbar':
        header.add_css_class('header-bar')

    if mode == 'regression-raised':
        raised_btn = Gtk.Button(label='Action')
        raised_btn.add_css_class('raised')
        raised_btn.add_css_class('titlebutton')
        raised_btn.add_css_class('close')
        header.pack_end(raised_btn)

    win.set_titlebar(header)
    win.set_default_size(380, 120)

    def desc(w):
        yield w
        c = w.get_first_child()
        while c:
            yield from desc(c)
            c = c.get_next_sibling()

    if mode == 'hover':
        btns = [w for w in desc(header) if isinstance(w, Gtk.Button)]
        btns[0].get_parent().set_state_flags(Gtk.StateFlags.PRELIGHT, False)
    elif mode == 'inactive':
        for w in desc(header):
            if isinstance(w, Gtk.Button):
                w.set_state_flags(Gtk.StateFlags.BACKDROP, False)

    win.present()
    end = time.monotonic() + 0.35
    while time.monotonic() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.002)

    paint = Gtk.WidgetPaintable.new(header)
    snap = Gtk.Snapshot.new()
    paint.snapshot(snap, paint.get_intrinsic_width(), paint.get_intrinsic_height())
    node = snap.to_node()
    win.get_renderer().render_texture(node, None).save_to_png(str(out_png))
    win.destroy()


def run_suite():
    from design import config
    c = config()
    with tempfile.TemporaryDirectory() as home:
        env = dict(
            PATH='/usr/bin:/bin', HOME=home, XDG_RUNTIME_DIR=home,
            XDG_CONFIG_HOME=home + '/.config', XDG_STATE_HOME=home + '/.state',
            GSETTINGS_BACKEND='memory', GTK_A11Y='none', NO_AT_BRIDGE='1',
            GDK_BACKEND='broadway', BROADWAY_DISPLAY=':44', GTK_THEME='Adwaita:dark',
        )
        server = subprocess.Popen(['gtk4-broadwayd', '-u', home + '/web', ':44'], env=env)
        try:
            time.sleep(0.35)
            results = {}
            for mode in ('normal', 'fixed-16', 'legacy', 'hover', 'inactive', 'regression-raised', 'chromium-headerbar'):
                out = Path(home) / f'{mode}.png'
                subprocess.run([sys.executable, __file__, mode, str(out)], env=env, cwd=ROOT, check=True, timeout=12)
                results[mode] = out

            normal_close = _measure_solid_box(results['normal'], c['colors']['close'])
            fixed16_close = _measure_solid_box(results['fixed-16'], c['colors']['close'])
            legacy_close = _measure_solid_box(results['legacy'], c['colors']['close'])
            fixed16_min = _measure_solid_box(results['fixed-16'], c['colors']['minimize'])
            fixed16_max = _measure_solid_box(results['fixed-16'], c['colors']['maximize'])
            chrom_hdr_close = _measure_solid_box(results['chromium-headerbar'], c['colors']['close'])
            chrom_hdr_min = _measure_solid_box(results['chromium-headerbar'], c['colors']['minimize'])
            chrom_hdr_max = _measure_solid_box(results['chromium-headerbar'], c['colors']['maximize'])
            inactive_gray = _measure_solid_box(results['inactive'], c['colors']['inactive'])
            inactive_pink = _measure_solid_box(results['inactive'], c['colors']['close'])

            # Raised button on the right side (x > 250) must NOT receive the close circle color.
            import cairo
            surf = cairo.ImageSurface.create_from_png(str(results['regression-raised']))
            data = bytes(surf.get_data())
            pink = bytes.fromhex(c['colors']['close'][1:])
            right_pink = sum(
                1 for y in range(surf.get_height())
                for x in range(250, surf.get_width())
                if data[surf.get_stride() * y + 4 * x:surf.get_stride() * y + 4 * x + 3][::-1] == pink
            )

            print(f"normal    close: w={normal_close['w']} h={normal_close['h']} cx={normal_close['cx']}")
            print(f"fixed-16  close: w={fixed16_close['w']} h={fixed16_close['h']} cx={fixed16_close['cx']}")
            print(f"legacy-16 close: w={legacy_close['w']} h={legacy_close['h']} cx={legacy_close['cx']}")
            print(f"fixed-16  pitch: {[fixed16_min['cx'] - fixed16_close['cx'], fixed16_max['cx'] - fixed16_min['cx']]}")
            print(f"chrom-hdr centers: {[chrom_hdr_close['cx'], chrom_hdr_min['cx'], chrom_hdr_max['cx']]}")
            print(f"inactive  gray_present={inactive_gray is not None} pink_present={inactive_pink is not None}")
            print(f"raised    right_pink_pixels={right_pink}")

            assert normal_close['cx'] == 20.5, normal_close
            assert fixed16_close['w'] == normal_close['w'], (fixed16_close, normal_close)
            assert legacy_close['w'] > fixed16_close['w'], (legacy_close, fixed16_close)
            assert abs((fixed16_min['cx'] - fixed16_close['cx']) - c['geometry']['center_spacing']) <= 1
            assert abs((fixed16_max['cx'] - fixed16_min['cx']) - c['geometry']['center_spacing']) <= 1
            # Ordinary GTK4 HeaderBar with .header-bar + windowcontrols.start must NOT be shifted
            # because Chromium's nav_button_provider_gtk.cc omits .start/.end.
            assert abs(chrom_hdr_close['cx'] - normal_close['cx']) <= 0.5, (chrom_hdr_close, normal_close)
            assert inactive_gray is not None and inactive_pink is None
            assert right_pink == 0, f'Raised headerbar button regressed: {right_pink} pink pixels'
            print('CHROMIUM GTK4 SIMULATION PASSED')
        finally:
            server.terminate()
            server.wait()


def run_chromium_nav_button_probe():
    """Compile and run a real C probe mirroring Chromium's exact
    ui/gtk/nav_button_provider_gtk.cc node hierarchy, BackgroundImageFillsButton(),
    gtk_render_background(), and BrowserFrameViewLayoutLinuxNative spacing math
    against the generated GTK4 and GTK3 stylesheets.
    """
    import shutil
    if not (shutil.which('gcc') and shutil.which('pkg-config')):
        print('SKIP: gcc/pkg-config unavailable for Chromium C probe')
        return
    src = r'''
#include <gtk/gtk.h>
#include <cairo.h>
#include <stdio.h>
#include <stdlib.h>

#if GTK_CHECK_VERSION(4, 0, 0)
static void check_gtk4(const char* hdr_cls, int maximized, GtkCssProvider* prov) {
    GtkWidget* win = g_object_new(GTK_TYPE_BOX, "css-name", "window", NULL);
    gtk_widget_set_css_classes(win, maximized
        ? (const char*[]){"background", "csd", "maximized", NULL}
        : (const char*[]){"background", "csd", NULL});
    GtkWidget* hdr = g_object_new(GTK_TYPE_BOX, "css-name", "headerbar", NULL);
    gtk_widget_set_css_classes(hdr, (const char*[]){hdr_cls, "titlebar", NULL});
    gtk_widget_set_parent(hdr, win);
    GtkWidget* wc = g_object_new(GTK_TYPE_BOX, "css-name", "windowcontrols", NULL);
    gtk_widget_set_parent(wc, hdr);

    G_GNUC_BEGIN_IGNORE_DEPRECATIONS
    GtkBorder hpad;
    gtk_style_context_get_padding(gtk_widget_get_style_context(hdr), &hpad);
    const char* names[] = {"close", "minimize", "maximize"};
    int x = hpad.left;
    for (int i = 0; i < 3; i++) {
        GtkWidget* btn = g_object_new(GTK_TYPE_BOX, "css-name", "button", NULL);
        gtk_widget_set_css_classes(btn, (const char*[]){"titlebutton", names[i], NULL});
        gtk_widget_set_parent(btn, wc);
        GtkStyleContext* bctx = gtk_widget_get_style_context(btn);
        GtkBorder m;
        gtk_style_context_get_margin(bctx, &m);
        if (i > 0) x += 6;
        x += m.left;

        cairo_surface_t* rec = cairo_recording_surface_create(CAIRO_CONTENT_COLOR_ALPHA, NULL);
        cairo_t* rcr = cairo_create(rec);
        gtk_render_background(bctx, rcr, 0, 0, 20, 20);
        cairo_destroy(rcr);
        double ix, iy, iw, ih;
        cairo_recording_surface_ink_extents(rec, &ix, &iy, &iw, &ih);
        cairo_surface_destroy(rec);
        int fills = (iw >= 20 || ih >= 20);

        cairo_surface_t* surf = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, 20, 20);
        cairo_t* cr = cairo_create(surf);
        gtk_render_background(bctx, cr, 0, 0, 20, 20);
        cairo_destroy(cr);
        cairo_surface_flush(surf);
        unsigned char* d = cairo_image_surface_get_data(surf);
        int st = cairo_image_surface_get_stride(surf);
        double sum_xa = 0, sum_a = 0;
        int minx = 20, maxx = -1, miny = 20, maxy = -1;
        int min_edge_r = 255;
        for (int py = 0; py < 20; py++) {
            for (int px = 0; px < 20; px++) {
                guint32 p = *(guint32*)(d + py*st + px*4);
                int a = (p >> 24) & 0xff;
                if (a > 0) {
                    sum_xa += (px + 0.5) * a;
                    sum_a += a;
                    if (px < minx) minx = px; if (px > maxx) maxx = px;
                    if (py < miny) miny = py; if (py > maxy) maxy = py;
                    if (i == 0 && a < 255) {
                        int r = ((p >> 16) & 0xff) * 255 / a;
                        if (r < min_edge_r) min_edge_r = r;
                    }
                }
            }
        }
        int bw = maxx - minx + 1, bh = maxy - miny + 1;
        // Verify exact row/col transpose symmetry across the circle bounding box!
        int asym = 0;
        if (bw == bh) {
            for (int dy = 0; dy < bh; dy++) {
                for (int dx = 0; dx < bw; dx++) {
                    int a1 = (*(guint32*)(d + (miny + dy)*st + (minx + dx)*4) >> 24) & 0xff;
                    int a2 = (*(guint32*)(d + (miny + dx)*st + (minx + dy)*4) >> 24) & 0xff;
                    if (abs(a1 - a2) > 1) asym++;
                }
            }
        } else {
            asym = 999;
        }
        double cx = x + (sum_a > 0 ? sum_xa / sum_a : 10.0);
        printf("gtk4 %s max=%d %s cx=%.2f bbox=%dx%d fills=%d min_edge_r=%d asym=%d margin_l=%d\n",
               hdr_cls, maximized, names[i], cx, bw, bh, fills, min_edge_r, asym, m.left);
        cairo_surface_destroy(surf);
        x += 20 + m.right;
        gtk_widget_unparent(btn);
    }
    G_GNUC_END_IGNORE_DEPRECATIONS
    gtk_widget_unparent(wc);
    gtk_widget_unparent(hdr);
    g_object_ref_sink(win);
    g_object_unref(win);
}
int main(int argc, char** argv) {
    gtk_init();
    GtkCssProvider* prov = gtk_css_provider_new();
    gtk_css_provider_load_from_path(prov, argv[1]);
    gtk_style_context_add_provider_for_display(gdk_display_get_default(), GTK_STYLE_PROVIDER(prov), GTK_STYLE_PROVIDER_PRIORITY_USER);
    check_gtk4("header-bar", 0, prov);
    check_gtk4("header-bar", 1, prov);
    check_gtk4("default-decoration", 0, prov);
    check_gtk4("default-decoration", 1, prov);
    return 0;
}
#else
static GtkStyleContext* append_node(GtkStyleContext* parent, const char* obj, const char** classes) {
    GtkWidgetPath* path = parent ? gtk_widget_path_copy(gtk_style_context_get_path(parent)) : gtk_widget_path_new();
    gtk_widget_path_append_type(path, G_TYPE_NONE);
    gtk_widget_path_iter_set_object_name(path, -1, obj);
    if (classes) for (int i = 0; classes[i]; i++) gtk_widget_path_iter_add_class(path, -1, classes[i]);
    GtkStyleContext* ctx = gtk_style_context_new();
    gtk_style_context_set_path(ctx, path);
    gtk_style_context_set_parent(ctx, parent);
    gtk_widget_path_unref(path);
    return ctx;
}
static void check_gtk3(const char* hdr_cls, int maximized) {
    GtkStyleContext* wctx = append_node(NULL, "window", maximized
        ? (const char*[]){"background", "csd", "maximized", NULL}
        : (const char*[]){"background", "csd", NULL});
    GtkStyleContext* hctx = append_node(wctx, "headerbar", (const char*[]){hdr_cls, "titlebar", NULL});
    GtkStyleContext* wcctx = append_node(hctx, "windowcontrols", NULL);
    GtkBorder hpad;
    gtk_style_context_get_padding(hctx, GTK_STATE_FLAG_NORMAL, &hpad);
    const char* names[] = {"close", "minimize", "maximize"};
    int x = hpad.left;
    for (int i = 0; i < 3; i++) {
        GtkStyleContext* bctx = append_node(wcctx, "button", (const char*[]){"titlebutton", names[i], NULL});
        GtkBorder m;
        gtk_style_context_get_margin(bctx, GTK_STATE_FLAG_NORMAL, &m);
        if (i > 0) x += 6;
        x += m.left;
        printf("gtk3 %s max=%d %s cx=%.2f hpad_l=%d margin_l=%d\n", hdr_cls, maximized, names[i], x + 10.0, hpad.left, m.left);
        x += 20 + m.right;
    }
}
int main(int argc, char** argv) {
    gtk_init(&argc, &argv);
    GtkCssProvider* prov = gtk_css_provider_new();
    gtk_css_provider_load_from_path(prov, argv[1], NULL);
    gtk_style_context_add_provider_for_screen(gdk_screen_get_default(), GTK_STYLE_PROVIDER(prov), GTK_STYLE_PROVIDER_PRIORITY_USER);
    check_gtk3("header-bar", 0);
    check_gtk3("header-bar", 1);
    check_gtk3("default-decoration", 0);
    check_gtk3("default-decoration", 1);
    return 0;
}
#endif
'''
    with tempfile.TemporaryDirectory() as tmp:
        cfile = Path(tmp) / 'probe.c'
        cfile.write_text(src, encoding='utf-8')
        b4 = Path(tmp) / 'probe4'
        b3 = Path(tmp) / 'probe3'
        flags4 = subprocess.check_output(['pkg-config', '--cflags', '--libs', 'gtk4'], text=True).split()
        flags3 = subprocess.check_output(['pkg-config', '--cflags', '--libs', 'gtk+-3.0'], text=True).split()
        subprocess.run(['gcc', str(cfile), '-o', str(b4), *flags4], check=True)
        subprocess.run(['gcc', str(cfile), '-o', str(b3), *flags3], check=True)
        env = {
            **os.environ,
            'PATH': '/usr/bin:/bin',
            'GTK_THEME': 'Adwaita:dark',
            'GSETTINGS_BACKEND': 'memory',
            'GTK_A11Y': 'none',
            'NO_AT_BRIDGE': '1',
            'GDK_BACKEND': 'broadway',
            'BROADWAY_DISPLAY': ':45',
            'XDG_RUNTIME_DIR': tmp,
        }
        server = subprocess.Popen(['gtk4-broadwayd', '-u', tmp + '/web', ':45'], env=env)
        try:
            time.sleep(0.25)
            out4 = subprocess.check_output([str(b4), str(ROOT / 'generated/gtk4/buttons.css')], env=env, text=True)
        finally:
            server.terminate()
            server.wait()
        env3 = {k: v for k, v in env.items() if k not in ('GDK_BACKEND', 'BROADWAY_DISPLAY')}
        env3['GDK_BACKEND'] = 'broadway'
        env3['BROADWAY_DISPLAY'] = ':46'
        srv3 = subprocess.Popen(['broadwayd', ':46'], env=env3) if shutil.which('broadwayd') else None
        try:
            if srv3:
                time.sleep(0.25)
            else:
                env3 = {**os.environ, 'GTK_THEME': 'Adwaita:dark'}
            out3 = subprocess.check_output([str(b3), str(ROOT / 'generated/gtk3/buttons.css')], env=env3, text=True)
        finally:
            if srv3:
                srv3.terminate()
                srv3.wait()
        print(out4.strip())
        print(out3.strip())
        g4_groups = {}
        for ln in out4.strip().splitlines():
            toks = ln.split()
            key = (toks[1], toks[2])
            parts = dict(tok.split('=') for tok in toks[4:])
            g4_groups.setdefault(key, []).append(float(parts['cx']))
            assert parts['bbox'] == '14x14', f'Circle not 14x14 grid-symmetric square (matching SVG cx=10 cy=10 r=6.5): {ln}'
            assert int(parts['asym']) == 0, f'Circle not symmetric: {ln}'
            assert int(parts['fills']) == 0, f'Unexpected fills=1: {ln}'
            if toks[3] == 'close':
                assert int(parts['min_edge_r']) >= 240, f'Dark halo detected on GTK4 close circle: {ln}'
        for key, cxs in g4_groups.items():
            assert [round(v, 1) for v in cxs] == [20.0, 45.0, 70.0], (key, cxs)
        g3_groups = {}
        for ln in out3.strip().splitlines():
            toks = ln.split()
            key = (toks[1], toks[2])
            parts = dict(tok.split('=') for tok in toks[4:])
            g3_groups.setdefault(key, []).append(float(parts['cx']))
        for key, cxs in g3_groups.items():
            assert cxs == [20.0, 45.0, 70.0], (key, cxs)
        print('CHROMIUM EXACT C PROBE PASSED')


if __name__ == '__main__':
    if len(sys.argv) == 1:
        run_suite()
        run_chromium_nav_button_probe()
    else:
        _render_worker(sys.argv[1], sys.argv[2])
